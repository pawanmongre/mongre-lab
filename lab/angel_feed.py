#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MONGRE LIVE FEED — Angel WebSocket 2.0 se NIFTY / SENSEX options ka tick LTP, aur usi se 5 minute candle.

Kyun: REST candle API (getCandleData) Angel ki "access rate" rok me fas raha tha. WebSocket me request ki seema
nahi — ek baar jud kar har tick aata hai. Do feed saath chalte hain (A = ANGEL_RO_1, B = ANGEL_RO_2):
ek ruke ya toote to trader dusre ka data leta hai (hot backup).

Likhta hai: live/feed_<NAME>/state.json (har 0.5 sec)
  at    : kab likha (epoch sec)        ok    : jud hua aur 20 sec ke andar tick aaya
  ltp   : {token: [bhaav, tick_time]}   sub   : {token: kab se lagataar jud kar dekh rahe (epoch)}
  c     : {token: [[candle_start_epoch, open, high, low, close], ... aakhri 8]}
Aur live/feed_<NAME>/day.json (har 60 sec) — din bhar ki candles (record ke liye).
Koi order nahi. Telegram nahi.
"""
import argparse, json, logging, os, sys, threading, time, traceback
from datetime import datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import instruments

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(HERE)
EXT = {"NSE": 1, "NFO": 2, "BSE": 3, "BFO": 4}        # Angel WebSocket exchangeType
MARKETS = ("NIFTY", "SENSEX")
N_STRIKES = int(os.getenv("FEED_STRIKES", "12"))       # ATM +-12 strike, CE + PE
OPEN_T, CLOSE_T = (9, 14, 30), (15, 31, 0)
STALE_TS = 120          # tick ka exchange-time receive se itna purana = jodte waqt ka snapshot (candle me nahi)


def now():
    return datetime.now(IST)


def hms(d):
    return (d.hour, d.minute, d.second)


class Feed:
    def __init__(self, profile, name):
        self.profile, self.name = profile, name
        self.dir = os.path.join(ROOT, "live", f"feed_{name}")
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.ltp = {}            # tok -> [px, ts]
        self.cand = {}           # tok -> {bucket: [o, h, l, c, last_ts]}
        self.sub = {}            # tok -> since (is jode me kab se)
        self.ext = {}            # tok -> exchangeType
        self.spot = {}           # market -> index LTP
        self.spot_t = {}         # market -> kab aaya
        self.idx = {}            # index token -> market
        self.last_tick = 0.0
        self.ticks = 0
        self.connected = False
        self.sws = None
        self.sess = None
        self.reconnects = 0
        self.offs, self.off, self.bad_ts = [], 0.0, 0

    # ───────── log ─────────
    def log(self, msg):
        line = f"{now():%Y-%m-%d %H:%M:%S} [{self.name}] {msg}"
        print(line, flush=True)
        try:
            with open(os.path.join(self.dir, "log.txt"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    # ───────── login ─────────
    def login(self):
        import pyotp
        from SmartApi import SmartConnect
        k = {f: os.getenv(f"{self.profile}_{f}") for f in ("API_KEY", "CLIENT_CODE", "PASSWORD", "TOTP_SECRET")}
        if not all(k.values()):
            raise RuntimeError(f"{self.profile}: secrets nahi")
        sc = SmartConnect(api_key=k["API_KEY"])
        logging.disable(logging.CRITICAL)
        r = sc.generateSession(k["CLIENT_CODE"], k["PASSWORD"], pyotp.TOTP(k["TOTP_SECRET"]).now())
        if not r or not r.get("status"):
            raise RuntimeError(f"{self.profile}: login fail {str((r or {}).get('message', ''))[:60]}")
        self.sess = {"jwt": r["data"]["jwtToken"], "feed": sc.getfeedToken(), "key": k["API_KEY"],
                     "client": k["CLIENT_CODE"], "sc": sc}
        self.log(f"login ok ({self.profile})")

    # ───────── tokens ─────────
    def want_tokens(self):
        """Index + har market ke ATM +-N CE/PE. Naye token jodte jaao, hatao mat (khule trade ka token bana rahe)."""
        out = {}
        for m in MARKETS:
            ex, tok = instruments.index_token(m)
            out[str(tok)] = EXT[ex]
            self.idx[str(tok)] = m
            sp = self.spot.get(m)
            if not sp:
                continue
            _, ch = instruments.nearest_chain(m, sp, N_STRIKES)
            for o in ch:
                out[str(o["t"])] = EXT.get(o["x"], 2)
        return out

    def subscribe(self, toks):
        """toks: {token: exchangeType}. 50-50 ke tukdon me, LTP mode."""
        if not toks or self.sws is None:
            return
        by = {}
        for t, e in toks.items():
            by.setdefault(e, []).append(t)
        t0 = time.time()
        for e, lst in by.items():
            for i in range(0, len(lst), 50):
                self.sws.subscribe(f"mg{self.name[:1]}{int(t0 * 10) % 10 ** 7:07d}", 1, [{"exchangeType": e, "tokens": lst[i:i + 50]}])
                time.sleep(0.2)
        with self.lock:
            for t, e in toks.items():
                self.ext[t] = e
                self.sub[t] = t0
        self.log(f"subscribe {len(toks)} token (kul {len(self.sub)})")

    # ───────── ticks ─────────
    def on_tick(self, wsapp, d):
        try:
            tok = str(d.get("token", "")).strip()
            px = float(d.get("last_traded_price") or 0) / 100.0
            ts = float(d.get("exchange_timestamp") or 0) / 1000.0
            if not tok or px <= 0 or ts <= 0:
                return
            rx = time.time()
            with self.lock:
                self.last_tick = rx
                self.ticks += 1
                if tok in self.idx:                       # index ke tick lagataar aate — inse samay ka farq naapo
                    self.offs.append(ts - rx)
                    self.offs = self.offs[-25:]
                    md = sorted(self.offs)[len(self.offs) // 2]
                    self.off = md if abs(md) > 600 else 0.0   # exchange time kisi aur timezone me ho to sudhaar
                ts -= self.off
                if ts > rx + STALE_TS:                    # bhavishya ka samay?! -> receive time
                    ts = rx; self.bad_ts += 1
                old = self.ltp.get(tok)
                if old is None or ts >= old[1]:
                    self.ltp[tok] = [px, ts, rx]
                if tok in self.idx:
                    self.spot[self.idx[tok]] = px
                    self.spot_t[self.idx[tok]] = rx
                    return
                if ts < rx - STALE_TS:                    # jodte waqt ka purana bhaav (snapshot) — candle me nahi
                    return
                dt = datetime.fromtimestamp(ts, IST)
                if not ((9, 15, 0) <= hms(dt) < (15, 30, 0)):
                    return
                b = int(ts // 300 * 300)          # IST +5:30 bhi 5 min ka gunak — epoch par hi 5m khana
                cc = self.cand.setdefault(tok, {})
                k = cc.get(b)
                if k is None:
                    cc[b] = [px, px, px, px, ts]
                else:
                    if px > k[1]:
                        k[1] = px
                    if px < k[2]:
                        k[2] = px
                    if ts >= k[4]:
                        k[3], k[4] = px, ts
        except Exception:
            self.log("tick err " + traceback.format_exc()[-200:])

    # ───────── write ─────────
    def snapshot(self, full=False):
        with self.lock:
            ok = self.connected and (time.time() - self.last_tick) < 20
            s = {"at": time.time(), "ok": ok, "name": self.name, "ticks": self.ticks, "reconnects": self.reconnects,
                 "off": self.off, "bad_ts": self.bad_ts,
                 "ltp": dict(self.ltp), "sub": dict(self.sub) if self.connected else {},
                 "c": {t: [[b] + v[:4] for b, v in sorted(cc.items())[-8:]] for t, cc in self.cand.items()}}
            day = {t: [[b] + v[:4] for b, v in sorted(cc.items())] for t, cc in self.cand.items()} if full else None
        tmp = os.path.join(self.dir, "state.json.tmp")
        json.dump(s, open(tmp, "w")); os.replace(tmp, os.path.join(self.dir, "state.json"))
        if day is not None:
            tmp = os.path.join(self.dir, "day.json.tmp")
            json.dump({"at": time.time(), "day": now().strftime("%Y-%m-%d"), "c": day}, open(tmp, "w"))
            os.replace(tmp, os.path.join(self.dir, "day.json"))

    def writer(self):
        last_full = 0
        while True:
            try:
                full = time.time() - last_full > 60
                self.snapshot(full=full)
                if full:
                    last_full = time.time()
            except Exception:
                self.log("write err " + traceback.format_exc()[-200:])
            time.sleep(0.5)

    # ───────── connection ─────────
    def on_open(self, wsapp):
        self.connected = True
        self.log("WebSocket juda")
        threading.Thread(target=self.after_open, daemon=True).start()

    def after_open(self):
        try:
            with self.lock:
                self.sub = {}               # naya jod — pehle ka lagataar-dekhna toot gaya
            idx = {t: e for t, e in self.want_tokens().items() if t in self.idx}
            self.subscribe(idx)
            for _ in range(30):            # index ka bhaav aaye to option chain bane
                if all(self.spot.get(m) for m in MARKETS):
                    break
                time.sleep(0.5)
            if not all(self.spot.get(m) for m in MARKETS):
                self.rest_spot()
            with self.lock:
                cur = set(self.sub)
            self.subscribe({t: e for t, e in self.want_tokens().items() if t not in cur})
        except Exception:
            self.log("subscribe err " + traceback.format_exc()[-300:])

    def rest_spot(self):
        """WebSocket se index ka bhaav na aaye (jaise 09:15 se pehle) — ek baar REST se."""
        try:
            sc = self.sess["sc"]
            for m in MARKETS:
                if self.spot.get(m):
                    continue
                ex, tok = instruments.index_token(m)
                q = sc.getMarketData("LTP", {ex: [str(tok)]})
                self.spot[m] = float(q["data"]["fetched"][0]["ltp"])
                time.sleep(0.5)
            self.log(f"spot REST se: {self.spot}")
        except Exception as e:
            self.log(f"spot REST fail {str(e)[:100]}")

    def on_close(self, *a):
        self.connected = False

    def on_error(self, *a):
        self.connected = False
        self.log(f"WebSocket error {str(a)[:150]}")

    def run_once(self):
        from SmartApi.smartWebSocketV2 import SmartWebSocketV2
        logging.disable(logging.CRITICAL)
        SmartWebSocketV2.input_request_dict = {}          # library ka class-level dict — purane jod ka bacha saaf
        s = self.sess
        sws = SmartWebSocketV2(s["jwt"], s["key"], s["client"], s["feed"], max_retry_attempt=0)
        logging.disable(logging.CRITICAL)                  # library har tick logs/app.log me likhti — band
        sws.on_open = self.on_open
        sws.on_data = self.on_tick
        sws.on_error = self.on_error
        sws.on_close = self.on_close
        self.sws = sws
        self.last_tick = time.time()
        sws.connect()                                      # band hone tak yahin

    def watchdog(self):
        """Market me 20 sec tak koi tick nahi = jod mara hua -> band karo, main loop dobara jodega.
        Har minute naye ATM strike jodo."""
        last_chain = time.time()
        while True:
            time.sleep(2)
            try:
                n = now()
                live = (9, 15, 30) <= hms(n) < (15, 30, 0)
                if self.connected and live and time.time() - self.last_tick > 20:
                    self.log("20 sec se koi tick nahi — jod dobara")
                    self.connected = False
                    try:
                        self.sws.close_connection()
                    except Exception:
                        pass
                if hms(n) >= CLOSE_T and self.sws is not None:
                    try:
                        self.sws.close_connection()           # market khatam — jod band, main loop ruk jaayega
                    except Exception:
                        pass
                if self.connected and time.time() - last_chain > 60:
                    last_chain = time.time()
                    stale = [m for m in MARKETS if time.time() - self.spot_t.get(m, 0) > 120]
                    if stale and live:
                        for m in stale:
                            self.spot.pop(m, None)
                        self.rest_spot()                       # stream me index nahi aa raha — REST se (2 min me 1 call)
                        for m in stale:
                            self.spot_t[m] = time.time()
                    with self.lock:
                        cur = set(self.sub)
                    new = {t: e for t, e in self.want_tokens().items() if t not in cur}
                    if new:
                        self.subscribe(new)
                if int(time.time()) % 60 < 2:
                    self.log(f"tick {self.ticks} | token {len(self.sub)} | jod {'haan' if self.connected else 'nahi'} | spot {self.spot} | samay-farq {self.off:.0f}s, galat-samay {self.bad_ts}")
            except Exception:
                self.log("watchdog err " + traceback.format_exc()[-200:])

    def run(self, budget):
        t0 = time.time()
        while hms(now()) < OPEN_T:                          # 09:14:30 se pehle judna bekaar
            time.sleep(5)
            if time.time() - t0 > budget:
                return
        threading.Thread(target=self.writer, daemon=True).start()
        threading.Thread(target=self.watchdog, daemon=True).start()
        fails, quick, logins = 0, 0, 0
        while hms(now()) < CLOSE_T and time.time() - t0 < budget:
            c0, tk0 = time.time(), self.ticks
            try:
                if self.sess is None or fails >= 3:
                    if logins >= 6:                              # bahut login = Angel block ka khatra — ruk jao
                        self.log("6 baar login ho chuka — feed band (dusra feed / REST chalega)"); break
                    self.login(); fails = 0; logins += 1
                self.run_once()
                fails = 0 if self.ticks > tk0 else fails + 1
            except Exception as e:
                fails += 1
                self.log(f"jod fail ({fails}) {str(e)[:150]}")
            self.connected = False
            self.reconnects += 1
            quick = quick + 1 if time.time() - c0 < 90 else 0   # 90 sec se kam chala jod = jaldi toota
            wait = min(120, 5 * 2 ** min(quick, 5)) if quick else 5
            self.log(f"jod toota (chala {time.time() - c0:.0f}s) — {wait:.0f}s baad dobara")
            time.sleep(wait)
        self.snapshot(full=True)
        self.log("feed band (market khatam / budget)")


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--profile", default="ANGEL_RO_1")
    ap.add_argument("--name", default="A")
    ap.add_argument("--budget", type=int, default=int(os.getenv("JOB_BUDGET_S", "20200")))
    a = ap.parse_args()
    logging.disable(logging.CRITICAL)
    os.makedirs(os.path.join(ROOT, "live"), exist_ok=True)
    os.chdir(os.path.join(ROOT, "live"))                    # library ka logs/ folder yahin bane (repo me nahi)
    Feed(a.profile, a.name).run(a.budget)
