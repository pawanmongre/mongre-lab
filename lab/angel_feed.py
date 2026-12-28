#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MONGRE LIVE FEED — Angel WebSocket 2.0 se NIFTY / SENSEX options ka tick LTP, aur usi se 5 minute candle.

Kyun: REST candle API (getCandleData) Angel ki "access rate" rok me fas raha tha. WebSocket me request ki seema
nahi — ek baar jud kar har tick aata hai. Do feed saath chalte hain (A = ANGEL_RO_1, B = ANGEL_RO_2):
ek ruke ya toote to trader dusre ka data leta hai (hot backup).

Har token ki pehchaan "exchangeType:token" (2 = NSE F&O, 4 = BSE F&O, 1 = NSE index, 3 = BSE index).

Likhta hai: live/feed_<NAME>/state.json (har 0.5 sec)
  at     : kab likha (epoch sec)        ok   : jud hua aur 20 sec ke andar koi tick aaya
  ltp    : {key: [bhaav, exchange_time, receive_time]}   (aakhri aaya tick)
  sub    : {key: kab se is jod me lagataar dekh rahe}     (jod toote to khaali)
  rx_ext : {exchangeType: aakhri tick kab aaya}           ex_hi: {exchangeType: sabse aage ka exchange_time}
  c      : {key: [[candle_start_epoch, open, high, low, close], ... aakhri 8]}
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
FAM = {1: "N", 2: "N", 3: "B", 4: "B"}                  # samay-farq NSE/BSE alag naapo
MARKETS = ("NIFTY", "SENSEX")
N_STRIKES = int(os.getenv("FEED_STRIKES", "12"))       # ATM +-12 strike, CE + PE
OPEN_T, CLOSE_T = (9, 14, 30), (15, 31, 0)
STALE_TS = 120          # tick ka exchange-time receive se itna purana = jodte waqt ka snapshot (candle me nahi)


def now():
    return datetime.now(IST)


def hms(d):
    return (d.hour, d.minute, d.second)


def key(ext, tok):
    return f"{int(ext)}:{str(tok).strip()}"


class Feed:
    def __init__(self, profile, name):
        self.profile, self.name = profile, name
        self.dir = os.path.join(ROOT, "live", f"feed_{name}")
        os.makedirs(self.dir, exist_ok=True)
        self.lock = threading.Lock()
        self.ltp = {}            # key -> [px, ts, rx]
        self.cand = {}           # key -> {bucket: [o, h, l, c, last_ts]}
        self.cand1 = {}          # key -> {1m bucket: [o, h, l, c, last_ts]} (subah ke 1-minute niyam ke liye, aakhri 6)
        self.sub = {}            # key -> since (is jod me kab se)
        self.known = {}          # key -> (ext, tok) — jo kabhi bhi jode (jod toote to sab dobara)
        self.rx_ext = {}         # ext -> aakhri receive time
        self.ex_hi = {}          # ext -> sabse aage ka (sudhara hua) exchange time
        self.spot, self.spot_t = {}, {}
        self.imin = {m: {} for m in MARKETS}   # market -> {minute_epoch: aakhri bhaav} (din ka ausat = direction filter)
        self.idx = {}            # index key -> market
        self.offs = {"N": [], "B": []}
        self.off = {"N": 0.0, "B": 0.0}
        self.bad_ts = 0
        self.last_tick = 0.0
        self.conn_at = 0.0
        self.ticks = 0
        self.connected = False
        self.sws = None
        self.sess = None
        self.reconnects = 0
        self.load_day()

    # ───────── log ─────────
    def log(self, msg):
        line = f"{now():%Y-%m-%d %H:%M:%S} [{self.name}] {msg}"
        print(line, flush=True)
        try:
            with open(os.path.join(self.dir, "log.txt"), "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    def load_day(self):
        """Aaj ki pichhli candles (restart se pehle ki) — record mit na jaaye."""
        try:
            d = json.load(open(os.path.join(self.dir, "day.json")))
            if d.get("day") == now().strftime("%Y-%m-%d"):
                for k, rows in (d.get("c") or {}).items():
                    self.cand[k] = {int(r[0]): [r[1], r[2], r[3], r[4], 0.0] for r in rows}
                self.log(f"aaj ki pichhli candles li: {len(self.cand)} token")
        except Exception:
            pass

    # ───────── login ─────────
    def login(self):
        import pyotp
        from SmartApi import SmartConnect
        k = {f: os.getenv(f"{self.profile}_{f}") for f in ("API_KEY", "CLIENT_CODE", "PASSWORD", "TOTP_SECRET")}
        if not all(k.values()):
            raise RuntimeError(f"{self.profile}: secrets nahi")
        logging.disable(logging.CRITICAL)
        sc = SmartConnect(api_key=k["API_KEY"])
        r = sc.generateSession(k["CLIENT_CODE"], k["PASSWORD"], pyotp.TOTP(k["TOTP_SECRET"]).now())
        if not r or not r.get("status"):
            raise RuntimeError(f"{self.profile}: login fail {str((r or {}).get('message', ''))[:60]}")
        self.sess = {"jwt": r["data"]["jwtToken"], "feed": sc.getfeedToken(), "key": k["API_KEY"],
                     "client": k["CLIENT_CODE"], "sc": sc}
        self.log(f"login ok ({self.profile})")

    # ───────── tokens ─────────
    def want_tokens(self):
        """{key: (ext, tok)}: index + har market ke ATM +-N CE/PE."""
        out = {}
        for m in MARKETS:
            ex, tok = instruments.index_token(m)
            k = key(EXT[ex], tok)
            out[k] = (EXT[ex], str(tok))
            self.idx[k] = m
            sp = self.spot.get(m)
            if not sp:
                continue
            _, ch = instruments.nearest_chain(m, sp, N_STRIKES)
            for o in ch:
                e = EXT.get(o["x"], 2)
                out[key(e, o["t"])] = (e, str(o["t"]))
        return out

    def subscribe(self, items):
        """items: {key: (ext, tok)}. 50-50 ke tukdon me, LTP mode."""
        sws = self.sws
        if not items or sws is None or not self.connected:
            return
        by = {}
        for k, (e, t) in items.items():
            by.setdefault(e, []).append(t)
        t0 = time.time()
        for e, lst in by.items():
            for i in range(0, len(lst), 50):
                sws.subscribe(f"mg{self.name[:1]}{int(t0 * 10) % 10 ** 7:07d}", 1, [{"exchangeType": e, "tokens": lst[i:i + 50]}])
                time.sleep(0.2)
        with self.lock:
            if self.sws is not sws or not self.connected:   # beech me jod badal gaya — ye purane jod ka tha
                return
            for k, v in items.items():
                self.sub[k] = t0
                self.known[k] = v
        self.log(f"subscribe {len(items)} token (kul {len(self.sub)})")

    # ───────── ticks ─────────
    def on_tick(self, wsapp, d):
        try:
            ext = int(d.get("exchange_type") or 0)
            k = key(ext, d.get("token", ""))
            px = float(d.get("last_traded_price") or 0) / 100.0
            ts = float(d.get("exchange_timestamp") or 0) / 1000.0
            if ext not in FAM or px <= 0 or ts <= 0:
                return
            rx = time.time()
            fam = FAM[ext]
            with self.lock:
                self.last_tick = rx
                self.ticks += 1
                self.rx_ext[ext] = rx
                if k in self.idx:                         # index ke tick lagataar — inse samay ka farq naapo
                    o = self.offs[fam]
                    o.append(ts - rx)
                    del o[:-25]
                    md = sorted(o)[len(o) // 2]
                    self.off[fam] = md if abs(md) > 600 else 0.0   # exchange time kisi aur timezone me ho to sudhaar
                ts -= self.off[fam]
                if ts > rx + STALE_TS:                    # bhavishya ka samay?! -> receive time
                    ts = rx; self.bad_ts += 1
                self.ltp[k] = [px, ts, rx]                # aakhri aaya tick hi LTP
                if k in self.idx:
                    m = self.idx[k]
                    self.spot[m] = px; self.spot_t[m] = rx
                    if ts >= rx - STALE_TS and (9, 15, 0) <= hms(datetime.fromtimestamp(ts, IST)) < (15, 30, 0):
                        self.imin[m][int(ts // 60 * 60)] = px
                    return
                if ts < rx - STALE_TS:                    # jodte waqt ka purana bhaav (snapshot) — candle me nahi
                    return
                if ts > self.ex_hi.get(ext, 0):
                    self.ex_hi[ext] = ts
                dt = datetime.fromtimestamp(ts, IST)
                if not ((9, 15, 0) <= hms(dt) < (15, 30, 0)):
                    return
                b = int(ts // 300 * 300)                  # IST +5:30 bhi 5 min ka gunak — epoch par hi 5m khana
                cc = self.cand.setdefault(k, {})
                c = cc.get(b)
                if c is None:
                    cc[b] = [px, px, px, px, ts]
                else:
                    if px > c[1]:
                        c[1] = px
                    if px < c[2]:
                        c[2] = px
                    if ts >= c[4]:
                        c[3], c[4] = px, ts
                b1 = int(ts // 60 * 60)                   # 1-minute candle
                c1 = self.cand1.setdefault(k, {})
                x = c1.get(b1)
                if x is None:
                    c1[b1] = [px, px, px, px, ts]
                    if len(c1) > 8:
                        for old in sorted(c1)[:-6]:
                            c1.pop(old, None)
                else:
                    if px > x[1]:
                        x[1] = px
                    if px < x[2]:
                        x[2] = px
                    if ts >= x[4]:
                        x[3], x[4] = px, ts
        except Exception:
            self.log("tick err " + traceback.format_exc()[-200:])

    def day_avg(self, m):
        """[aaj 09:15 se ab tak ke 1-minute close ka ausat, kitne minute, pehla minute 09:15 se mila?]"""
        mm = self.imin.get(m) or {}
        if not mm:
            return None
        ks = sorted(mm)
        d0 = datetime.fromtimestamp(ks[0], IST)
        return [sum(mm[k] for k in ks) / len(ks), len(ks), (d0.hour, d0.minute) <= (9, 16)]

    def seed_index(self):
        """Restart ke baad: aaj subah se index ke 1-minute close REST se (2 call, 3 koshish) — ausat poora rahe."""
        sc = (self.sess or {}).get("sc")
        if sc is None:
            return
        for m in MARKETS:
            if any((datetime.fromtimestamp(k, IST).hour, datetime.fromtimestamp(k, IST).minute) <= (9, 16) for k in self.imin[m]):
                continue
            ex, tok = instruments.index_token(m)
            n = now()
            for a in range(3):
                try:
                    r = sc.getCandleData({"exchange": ex, "symboltoken": str(tok), "interval": "ONE_MINUTE",
                                          "fromdate": n.strftime("%Y-%m-%d 09:15"), "todate": n.strftime("%Y-%m-%d %H:%M")})
                    rows = (r or {}).get("data") or []
                    if rows:
                        with self.lock:
                            for x in rows:
                                t = datetime.strptime(str(x[0])[:16].replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=IST)
                                if t + timedelta(minutes=1) <= n:
                                    self.imin[m].setdefault(int(t.timestamp()), float(x[4]))
                        self.log(f"{m} index 1m REST se: {len(rows)} minute")
                        break
                except Exception as e:
                    self.log(f"{m} index seed fail {str(e)[:80]}")
                time.sleep(4 * (a + 1))

    # ───────── write ─────────
    def snapshot(self, full=False):
        with self.lock:
            ok = self.connected and (time.time() - self.last_tick) < 20
            s = {"at": time.time(), "ok": ok, "name": self.name, "ticks": self.ticks, "reconnects": self.reconnects,
                 "off": dict(self.off), "bad_ts": self.bad_ts, "rx_ext": dict(self.rx_ext), "ex_hi": dict(self.ex_hi),
                 "ltp": dict(self.ltp), "sub": dict(self.sub) if self.connected else {},
                 "spot_avg": {m: self.day_avg(m) for m in MARKETS},
                 "c": {k: [[b] + v[:4] for b, v in sorted(cc.items())[-8:]] for k, cc in self.cand.items()},
                 "c1": {k: [[b] + v[:4] for b, v in sorted(cc.items())[-6:]] for k, cc in self.cand1.items()}}
            day = {k: [[b] + v[:4] for b, v in sorted(cc.items())] for k, cc in self.cand.items()} if full else None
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
        with self.lock:
            self.connected = True
            self.conn_at = time.time()
            sws = self.sws
        self.log("WebSocket juda")
        threading.Thread(target=self.after_open, args=(sws,), daemon=True).start()

    def after_open(self, sws):
        try:
            idx = {k: v for k, v in self.want_tokens().items() if k in self.idx}
            self.subscribe(idx)
            for _ in range(30):            # index ka bhaav aaye to option chain bane
                if all(self.spot.get(m) for m in MARKETS) or self.sws is not sws:
                    break
                time.sleep(0.5)
            if self.sws is not sws:
                return
            if not all(self.spot.get(m) for m in MARKETS):
                self.rest_spot()
            threading.Thread(target=self.seed_index, daemon=True).start()
            with self.lock:
                cur = set(self.sub)
                allk = dict(self.known)
            allk.update(self.want_tokens())                # pehle jude sab (khule trade ke) + abhi ke ATM
            self.subscribe({k: v for k, v in allk.items() if k not in cur})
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
        import websocket
        from SmartApi.smartWebSocketV2 import SmartWebSocketV2
        logging.disable(logging.CRITICAL)
        websocket.setdefaulttimeout(15)                    # atka handshake hamesha ke liye na roke
        SmartWebSocketV2.input_request_dict = {}          # library ka class-level dict — purane jod ka bacha saaf
        s = self.sess
        sws = SmartWebSocketV2(s["jwt"], s["key"], s["client"], s["feed"], max_retry_attempt=0)
        logging.disable(logging.CRITICAL)                  # library har tick logs/app.log me likhti — band
        sws.on_open = self.on_open
        sws.on_data = self.on_tick
        sws.on_error = self.on_error
        sws.on_close = self.on_close
        with self.lock:                                    # naya jod: purane jod ka 'since' aur ok mita do
            self.connected = False
            self.sub = {}
            self.last_tick = 0.0
            self.conn_at = time.time()
            self.sws = sws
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
                quiet = time.time() - max(self.last_tick, self.conn_at)
                if self.connected and live and quiet > 20:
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
                    new = {k: v for k, v in self.want_tokens().items() if k not in cur}
                    if new:
                        self.subscribe(new)
                if int(time.time()) % 60 < 2:
                    self.log(f"tick {self.ticks} | token {len(self.sub)} | jod {'haan' if self.connected else 'nahi'} | "
                             f"spot {self.spot} | samay-farq {self.off} | galat-samay {self.bad_ts}")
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
            with self.lock:
                self.connected = False
                self.sub = {}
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
