#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MONGRE LEVEL LIVE (GitHub)  —  PAPER: seedha | LIVE: ANGEL_PROXY (fixed-IP proxy) zaroori
(PC par: registered static IP wale network se LIVE asli order; .env isi folder me)

NIYAM (aapka chuna hua):
  Level (5m CLOSE trigger ke upar cross)  85->95, 95->103, 110->120, 130->145, 145->165
  Lot     : har level par pehle 2 lot; fund kam ho to turant 1 lot; LIVE me Angel reject kare to 1 lot dobara
  SL      : entry fill price se 18% neeche  (exchange par SL-LIMIT order)
  Target  : chhoone ke baad 1 point ka trailing SL
  Fund    : roz max Rs 50,000; din me ghate hue paise se trade, munafe ka extra paisa use nahi
  Charges : Angel One pricing page ke hisaab se har order (brokerage 20 + exchange + STT 0.15% sell + stamp + SEBI + GST)
  Samay   : entry 09:20 - 15:10, sab band 15:20
  Order   : sirf LIMIT / SL-LIMIT (SEBI: algo me MARKET aur IOC mana)
  Market  : NIFTY (NFO) + SENSEX (BFO), nazdeeki expiry, ATM +-10 strike, CE + PE

MODE:
  .env me  MONGRE_LEVEL_MODE=PAPER   (default — koi asli order nahi, sirf hisaab + Telegram)
           MONGRE_LEVEL_MODE=LIVE  aur  MONGRE_LEVEL_CONFIRM=I_UNDERSTAND_REAL_ORDERS   -> asli order
  Aapki ULTRON .env ki koi purani key nahi badli jaati; sirf ye nayi (optional) keys:
     MONGRE_LEVEL_MODE, MONGRE_LEVEL_CONFIRM, MONGRE_LEVEL_CAP (default 50000)

Chalana:   python mongre_level_live.py            (.env isi folder me ho)
           python mongre_level_live.py --env "C:\\path\\to\\.env"
Zaroori:   pip install smartapi-python pyotp python-dotenv requests pandas logzero websocket-client
"""
import argparse, json, math, os, sys, time, traceback
from datetime import datetime, timedelta, timezone

import requests

IST = timezone(timedelta(hours=5, minutes=30))
HERE = (os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "live") if os.getenv("GITHUB_ACTIONS") == "true"
        else os.path.join(os.path.dirname(os.path.abspath(__file__)), "mongre_live"))     # PC: script ke folder me
os.makedirs(HERE, exist_ok=True)
STATE_FILE = os.path.join(HERE, "mongre_level_state.json")
BAL_FILE = os.path.join(HERE, "mongre_balance.json")      # 50k se shuru — din-ba-din chalta khata
LOG_FILE = os.path.join(HERE, "mongre_level_log.txt")
ON_GITHUB = os.getenv("GITHUB_ACTIONS") == "true"
JOB_BUDGET_S = int(os.getenv("JOB_BUDGET_S", str(5 * 3600 + 40 * 60 if ON_GITHUB else 23 * 3600)))
T0 = time.time()

LEVELS = [(85, 95), (95, 103), (110, 120), (130, 145), (145, 165)]
LOTS = {85: 2, 95: 2, 110: 2, 130: 2, 145: 2}   # pehle 2 lot; fund kam ho to turant 1 lot
MIN_LOTS = 1
SL_PCT = float(os.getenv("MONGRE_SL_PCT", "0.18"))   # entry se 18% neeche
TRAIL = 1.0
ENTRY_BUF = 0.50        # LIMIT BUY = LTP + 0.50 (bharne ke liye)
SHARE_WAIT = int(os.getenv("MONGRE_SHARE_WAIT", "30"))  # candle band hone ke baad tracker (data hub) ka max intezaar (sec), phir khud fetch
DATA_FNS = ("getCandleData", "getMarketData", "ltpData")
FEED_ON = os.getenv("MONGRE_FEED", "1") == "1"            # Angel WebSocket feed (angel_feed.py) se LTP + 5m candle
FEED_SETTLE = 2.0       # candle band hone ke baad scan kab (+3s); candle tabhi pakki jab stream us segment me close ke aage nikal chuka ho
FEXT = {"NSE": 1, "NFO": 2, "BSE": 3, "BFO": 4}         # feed ka exchangeType
REST_AFTER = 20         # feed na ho to REST candle candle-band ke itne sec baad (Angel ki candle tab taiyar)
PRE_MARGIN = float(os.getenv("MONGRE_PRE_MARGIN", "4.0"))   # namoone aur asli close me farq ki gunjaish (point)
DATA_GAP = {"getCandleData": 0.75, "getMarketData": 0.35, "ltpData": 0.35}   # har account par faasla (Angel: candle 3/sec, LTP 10/sec)
# Der se pakda signal: LTP agle level ke andar (trigger se MAX_CHASE tak) ho to us level par entry. PAPER me chalu; LIVE sirf MONGRE_LEVEL_JUMP_LIVE=1 par
# DIRECTION FILTER: CE sirf jab index din ke ausat (09:15 se 1-min close ka ausat) ke UPAR, PE sirf jab NEECHE.
# 11 din, 997 signal: disha ke saath target 86.1% (671), ulti disha 77.0% (326). Data na ho to entry nahi.
DIR_FILTER = os.getenv("MONGRE_DIR_FILTER", "1") == "1"
JUMP_PAPER = os.getenv("MONGRE_LEVEL_JUMP", "1") == "1"
JUMP_LIVE = os.getenv("MONGRE_LEVEL_JUMP_LIVE", "0") == "1"
MAX_CHASE = float(os.getenv("MONGRE_MAX_CHASE", "5.0"))   # candle close se itne point se zyada upar ho to entry nahi
SL_LIMIT_GAP = 2.00     # SL-LIMIT: price = trigger - 2.00
LEVEL_FAIL_15M = os.getenv("MONGRE_LEVEL_FAIL", "1") == "1"   # 15m close trigger ke neeche -> exit
# "after" (naya, 28-Dec): sirf wahi 15m candle gini jaati hai jo entry ke BAAD shuru hui (pehli adhoori 15m candle nahi).
# 12 din ke tracker data me pehli adhoori 15m candle ne 110 trade kaate: 60 baad me target tak jaate, 50 haarte.
# "first" = purana niyam (entry ke baad band hone wali pehli 15m candle se hi).
LF_MODE = os.getenv("MONGRE_LF_MODE", "after").lower()
EXIT_BUF = 1.00         # 15:20 exit LIMIT SELL = LTP - 1.00

# ── Angel One charges (angelone.in/pricing, Options; STT Budget-2026 ke baad 0.15%) ──
BROKERAGE = 20.0                                   # Rs per executed order
TXN = {"NFO": 0.000355299, "BFO": 0.000325}        # NSE 0.0355299% | BSE Sensex options 0.0325% (premium par, buy+sell)
STT_SELL = 0.0015                                  # 0.15% sirf sell side (premium)
STAMP_BUY = 0.00003                                # 0.003% sirf buy side
SEBI = 10 / 1e7                                    # Rs 10 per crore
IPFT = {"NFO": 0.000000001, "BFO": 0.0}            # NSE 0.0000001%
GST = 0.18                                         # brokerage + txn + SEBI + IPFT par


def charges(seg, side, value):
    """Ek order ke charges (Rs). value = premium x qty."""
    b = BROKERAGE
    t = value * TXN.get(seg, TXN["NFO"])
    se = value * SEBI
    ip = value * IPFT.get(seg, 0.0)
    g = GST * (b + t + se + ip)
    stt = value * STT_SELL if side == "SELL" else 0.0
    st = value * STAMP_BUY if side == "BUY" else 0.0
    tot = b + t + se + ip + g + stt + st
    return {"brok": round(b, 2), "txn": round(t, 2), "sebi": round(se + ip, 2), "gst": round(g, 2),
            "stt": round(stt, 2), "stamp": round(st, 2), "total": round(tot, 2)}


def chg_line(c, side):
    x = f"brokerage {c['brok']:.2f} + exchange {c['txn']:.2f} + GST {c['gst']:.2f} + SEBI {c['sebi']:.2f}"
    x += f" + stamp {c['stamp']:.2f}" if side == "BUY" else f" + STT {c['stt']:.2f}"
    return x
ENTRY_FROM, ENTRY_TILL, SQUARE_OFF = (9, 20), (15, 10), (15, 20)
BAND = (60.0, 200.0)    # in premium wale strike hi dekhe jaate hain
SCRIP_URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"
INDEX = {"NIFTY": ("NSE", "99926000", "NFO"), "SENSEX": ("BSE", "99919000", "BFO")}


def now():
    return datetime.now(IST)


def tick(x, up=False):
    f = math.ceil if up else math.floor
    return round(f(round(x / 0.05, 6)) * 0.05, 2)


def log(msg):
    line = f"{now():%Y-%m-%d %H:%M:%S} {msg}"
    print(line, flush=True)
    with open(LOG_FILE, "a", encoding="utf-8") as f:
        f.write(line + "\n")


class Bot:
    def __init__(self, env_path):
        self.mode = os.getenv("MONGRE_LEVEL_MODE", "PAPER").upper()
        self.proxy = os.getenv("ANGEL_PROXY", "").strip()
        if self.mode == "LIVE" and os.getenv("MONGRE_LEVEL_CONFIRM") != "I_UNDERSTAND_REAL_ORDERS":
            self.mode = "PAPER"
        if self.mode == "LIVE" and not self.proxy and ON_GITHUB:
            # GitHub ka IP registered nahi — bina static-IP proxy ke asli order reject honge
            self.mode = "PAPER"
            self.no_proxy_note = True
        if self.proxy:
            # Angel ki saari calls fixed-IP proxy se; Telegram seedha
            os.environ["HTTPS_PROXY"] = self.proxy
            os.environ["HTTP_PROXY"] = self.proxy
            os.environ["NO_PROXY"] = "api.telegram.org,margincalculator.angelbroking.com"
        global STATE_FILE, BAL_FILE, LOG_FILE
        if self.mode == "LIVE":     # LIVE ka khata PAPER se bilkul alag — paper ki position kabhi asli order se na chhedi jaaye
            STATE_FILE = os.path.join(HERE, "mongre_level_state_live.json")
            BAL_FILE = os.path.join(HERE, "mongre_balance_live.json")
            LOG_FILE = os.path.join(HERE, "mongre_level_log_live.txt")
        self.cap_limit = float(os.getenv("MONGRE_LEVEL_CAP", "50000"))
        self.bal = {"start": self.cap_limit, "balance": self.cap_limit, "days": []}
        self.tg_tok, self.tg_chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
        self.sc = None
        self.dsc = None
        self.day = now().strftime("%Y-%m-%d")
        self.st = self.load_state()
        self.chain = {}            # market -> list of option dicts
        self.chain_at = 0
        self.last_candle_check = None
        self.pre_hist = {}         # candle band hone se pehle ke LTP namoone {boundary_ts: {token: ltp}}
        self._pre_for = None

    # ───────── basics ─────────
    def tg(self, text):
        log("TG: " + text.replace("\n", " | ")[:300])
        if not self.tg_tok or not self.tg_chat:
            return
        try:
            ss = requests.Session(); ss.trust_env = False
            ss.post(f"https://api.telegram.org/bot{self.tg_tok}/sendMessage",
                    data={"chat_id": self.tg_chat, "text": text[:4000]}, timeout=15)
        except Exception as e:
            log(f"telegram error {type(e).__name__}")

    def tg_photo(self, path, caption=""):
        if not self.tg_tok or not self.tg_chat:
            log(f"PHOTO {path} | {caption[:200]}"); return True
        try:
            ss = requests.Session(); ss.trust_env = False
            with open(path, "rb") as f:
                r = ss.post(f"https://api.telegram.org/bot{self.tg_tok}/sendPhoto",
                            data={"chat_id": self.tg_chat, "caption": caption[:1000], "parse_mode": "HTML"}, files={"photo": f}, timeout=60)
            return r.ok
        except Exception as e:
            log(f"telegram photo error {type(e).__name__}"); return False

    def load_state(self):
        if os.path.exists(STATE_FILE):
            s = json.load(open(STATE_FILE, encoding="utf-8"))
            if s.get("day") == self.day:
                return s
        return {"day": self.day, "cap": None, "realized": 0.0, "gross": 0.0, "charges": 0.0, "positions": [], "closed": [], "seen": []}

    def save(self):
        json.dump(self.st, open(STATE_FILE, "w", encoding="utf-8"), indent=1)

    def login(self):
        import pyotp
        from SmartApi import SmartConnect
        try:                                   # Angel library error me password/key print karti hai — band
            import logging, logzero
            logzero.loglevel(logging.CRITICAL)
            logging.getLogger().setLevel(logging.CRITICAL)
            logging.disable(logging.CRITICAL)      # smartapi 1.5.x ki logs/app.log me bhi password na jaaye
        except Exception:
            pass
        # LIVE: orders hamesha MAIN account (ANGEL_*) se. PAPER: data wale account (MONGRE_TRADER_PROFILES), failover ke saath.
        if self.mode == "LIVE":
            plist = ["ANGEL"]
        else:
            plist = [x.strip() for x in (os.getenv("MONGRE_TRADER_PROFILES") or "ANGEL").split(",") if x.strip()]
        err = []
        for pf in plist:
            k = {f: os.getenv(f"{pf}_{f}") for f in ("API_KEY", "CLIENT_CODE", "PASSWORD", "TOTP_SECRET")}
            if not all(k.values()):
                continue
            try:
                sc = SmartConnect(api_key=k["API_KEY"])
                r = sc.generateSession(k["CLIENT_CODE"], k["PASSWORD"], pyotp.TOTP(k["TOTP_SECRET"]).now())
                if r and r.get("status"):
                    self.sc = sc; self.profile = pf; sc._mname = pf
                    log(f"Angel login ok ({pf})")
                    self.login_data()            # data: mukhya account + backup (LIVE me MAIN data ke liye nahi)
                    return
                err.append(f"{pf}: {str((r or {}).get('message', ''))[:60]}")
            except Exception as e:
                err.append(f"{pf}: {str(e)[:60]}")
            time.sleep(2)
        raise RuntimeError("Angel login fail: " + " | ".join(err or ["koi account secrets nahi"]))

    def login_data(self):
        """Data (candle/LTP) ke account: pehla MUKHYA, baaki BACKUP. LIVE me MAIN sirf order ke liye.
        MONGRE_DATA_PROFILES (naya) > MONGRE_LIVE_DATA_PROFILES (purana). PAPER me khud ka login account bhi gina jaata hai."""
        import pyotp
        from SmartApi import SmartConnect
        self.dsc = None
        self.dscs = []
        names = os.getenv("MONGRE_DATA_PROFILES") or os.getenv("MONGRE_LIVE_DATA_PROFILES") or \
            ("ANGEL_RO_2,ANGEL_RO_4" if self.mode == "LIVE" else "")
        for pf in [x.strip() for x in names.split(",") if x.strip()]:
            if self.mode != "LIVE" and pf == getattr(self, "profile", None):
                self.dscs.append(self.sc); continue            # wahi session dobara login kiye bina
            k = {f: os.getenv(f"{pf}_{f}") for f in ("API_KEY", "CLIENT_CODE", "PASSWORD", "TOTP_SECRET")}
            if not all(k.values()):
                continue
            try:
                time.sleep(1.2)                                # Angel login limit 1/sec
                sc = SmartConnect(api_key=k["API_KEY"])
                r = sc.generateSession(k["CLIENT_CODE"], k["PASSWORD"], pyotp.TOTP(k["TOTP_SECRET"]).now())
                if r and r.get("status"):
                    sc._mname = pf
                    self.dscs.append(sc)
                    log(f"data login ok ({pf}) — {'MUKHYA' if len(self.dscs) == 1 else 'BACKUP'}")
            except Exception as e:
                log(f"data login {pf} fail {str(e)[:80]}")
        if self.mode != "LIVE" and self.sc is not None and self.sc not in self.dscs:
            self.dscs.insert(0, self.sc)
        self.dsc = self.dscs[0] if self.dscs else None
        if not self.dscs:
            log("data account nahi mila — data bhi login wale account se")

    def pick(self, fn):
        """Data call: MUKHYA account pehle; wo rate-limit par 'thanda' ho to BACKUP. Har account par har call-type ka faasla."""
        if fn not in DATA_FNS:
            return self.sc
        pool = getattr(self, "dscs", None) or [self.sc]
        t = time.time()
        free = [s for s in pool if getattr(s, "_cool", 0) <= t]
        sc = free[0] if free else min(pool, key=lambda s: getattr(s, "_cool", 0))
        last = getattr(sc, "_last", None)
        if last is None:
            last = sc._last = {}
        w = max(getattr(sc, "_cool", 0) - t, last.get(fn, 0) + DATA_GAP[fn] - t, 0)
        if w > 0:
            time.sleep(min(w, 60))
        last[fn] = time.time()
        sc._calls = getattr(sc, "_calls", 0) + 1
        return sc

    def api_stats(self):
        return " | ".join(f"{getattr(s, '_mname', '?')}: call {getattr(s, '_calls', 0)} rate {getattr(s, '_rate', 0)}"
                          for s in (getattr(self, "dscs", None) or [self.sc]) if s is not None)

    def call(self, fn, *a, **k):
        for i in range(4 if fn in DATA_FNS else 3):
            sc = None
            try:
                sc = self.pick(fn)
                r = getattr(sc, fn)(*a, **k)
                sc._strikes = 0
                return r
            except Exception as e:
                rate = "access rate" in str(e).lower()
                log(f"{fn} error [{getattr(sc, '_mname', '?')}] {str(e)[:160]} (retry {i + 1})")
                if rate and sc is not None and fn in DATA_FNS:
                    # is account ko thanda karo (6s, 12s, 24s.. max 60s) aur TURANT backup account par
                    sc._strikes = getattr(sc, "_strikes", 0) + 1
                    sc._rate = getattr(sc, "_rate", 0) + 1
                    sc._cool = time.time() + min(60.0, 6.0 * 2 ** (sc._strikes - 1))
                    continue
                time.sleep((4.0 if rate else 1.5) * (i + 1))
                if i == 1 and not rate:                  # rate-limit par login mat karo — usse rok aur badhta hai
                    try:
                        self.login()
                    except Exception:
                        pass
        return None

    def broker_cash(self):
        r = self.call("rmsLimit")
        try:
            return float((r or {}).get("data", {}).get("availablecash"))
        except Exception:
            return None

    # ───────── instruments ─────────
    def load_chain(self):
        if time.time() - self.chain_at < 900 and self.chain:
            return
        cache = os.path.join(HERE, f"scrip_{self.day}.json")
        if not os.path.exists(cache):
            rows = requests.get(SCRIP_URL, timeout=120).json()
            keep = [r for r in rows if r.get("instrumenttype") == "OPTIDX" and
                    ((r.get("exch_seg") == "NFO" and r.get("name") == "NIFTY") or (r.get("exch_seg") == "BFO" and r.get("name") == "SENSEX"))]
            json.dump(keep, open(cache, "w"))
        rows = json.load(open(cache))
        today = now().date()
        for m, (ex, tok, seg) in INDEX.items():
            q = self.call("getMarketData", "LTP", {ex: [tok]})
            spot = float(q["data"]["fetched"][0]["ltp"])
            opts = [r for r in rows if r["name"] == m]
            exps = sorted({datetime.strptime(r["expiry"], "%d%b%Y").date() for r in opts
                           if datetime.strptime(r["expiry"], "%d%b%Y").date() >= today})
            e = exps[0]
            ch = [r for r in opts if datetime.strptime(r["expiry"], "%d%b%Y").date() == e]
            ks = sorted({float(r["strike"]) / 100 for r in ch})
            atm = min(ks, key=lambda k: abs(k - spot)); i = ks.index(atm)
            keep = set(ks[max(0, i - 10): i + 11])
            self.chain[m] = [{"t": str(r["token"]), "s": r["symbol"], "k": float(r["strike"]) / 100, "seg": seg,
                              "lot": int(float(r["lotsize"])), "cp": "CE" if r["symbol"].endswith("CE") else "PE", "m": m}
                             for r in ch if float(r["strike"]) / 100 in keep]
            log(f"{m} spot {spot:.2f} expiry {e} strikes {len(self.chain[m])}")
        self.chain_at = time.time()

    def feed(self):
        """Taaza live feed (A ya B): 3 sec ke andar likha + jud hua. Dono ho to jo zyada der se lagataar juda hai."""
        if not FEED_ON:
            return None
        if time.time() - getattr(self, "_feed_t", 0) < 0.4:
            return self._feed
        best = None
        for nm in ("A", "B"):
            try:
                st = json.load(open(os.path.join(HERE, f"feed_{nm}", "state.json")))
            except Exception:
                continue
            if st.get("ok") and time.time() - st.get("at", 0) < 3:
                age = min((st.get("sub") or {}).values() or [9e18])
                if best is None or age < best[0]:
                    best = (age, st)
        self._feed, self._feed_t = (best[1] if best else None), time.time()
        return self._feed

    @staticmethod
    def fkey(o):
        return f"{FEXT.get(o['seg'], 2)}:{o['t']}"

    def seg_live(self, f, o, age=5.0):
        """Feed me is option ke segment (NSE F&O / BSE F&O) ka tick 'age' sec ke andar aaya?"""
        return time.time() - float((f.get("rx_ext") or {}).get(str(FEXT.get(o["seg"], 2)), 0)) < age

    def ltps(self, opts, fresh=None):
        """LTP: live feed se (koi API call nahi), shart: token isi jod me aaya, segment ka stream 5 sec ke andar chalu,
        aur fresh diya ho to us token ka tick 'fresh' sec ke andar. Warna us token ka bhaav REST se."""
        out = {}
        f = self.feed()
        if f:
            L, S, t = f.get("ltp") or {}, f.get("sub") or {}, time.time()
            for o in opts:
                k = self.fkey(o)
                v, since = L.get(k), S.get(k)
                if v and since is not None and len(v) >= 3 and v[2] >= since - 1 and self.seg_live(f, o) \
                        and (fresh is None or t - v[2] <= fresh):
                    out[o["t"]] = float(v[0])
            opts = [o for o in opts if o["t"] not in out]
            if not opts:
                return out
        by = {}
        for o in opts:
            by.setdefault(o["seg"], []).append(o["t"])
        for seg, toks in by.items():
            for i in range(0, len(toks), 50):
                r = self.call("getMarketData", "LTP", {seg: toks[i:i + 50]})
                for d in ((r or {}).get("data") or {}).get("fetched") or []:
                    out[str(d["symbolToken"])] = float(d["ltp"])
                time.sleep(1.05)
        return out

    def hub(self):
        """Level tracker (data hub) ki haalat: kab zinda tha, kis candle ka kaam poora kiya."""
        try:
            return json.load(open(os.path.join(HERE, "candle_cache", "_hub.json")))
        except Exception:
            return {}

    def cached(self, o, want, n):
        """Hub ki laayi candles (sirf band ho chuki). Taaza na ho to None."""
        try:
            d = json.load(open(os.path.join(HERE, "candle_cache", f"{o['t']}.json")))
            rows = d.get("c") or []
            close_ts = (want + timedelta(minutes=5)).timestamp()
            # cache candle band hone KE BAAD likhi gayi ho — warna adhuri candle (galat close) mil sakti hai
            if not rows or d.get("at", 0) < close_ts + 1 or time.time() - d.get("at", 0) > 400:
                return None
            last = datetime.strptime(rows[-1]["t"], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
            if last < want:
                return None
            out = []
            for x in rows:
                t = datetime.strptime(x["t"], "%Y-%m-%d %H:%M").replace(tzinfo=IST)
                if t <= want:
                    out.append({"t": t, "o": x["o"], "h": x["h"], "l": x["l"], "c": x["c"]})
            return out
        except Exception:
            return None

    def feed_ok_token(self, f, o, want):
        """Token pichhli candle shuru hone se pehle se isi jod me lagataar dekha ja raha, aur is jod me uska tick aaya."""
        k = self.fkey(o)
        since = (f.get("sub") or {}).get(k)
        v = (f.get("ltp") or {}).get(k)
        return since is not None and since <= want.timestamp() - 300 and v is not None and len(v) >= 3 and v[2] >= since - 1

    def feed_candles(self, o, want):
        """Feed ki 5m candle (sirf band ho chuki). Pakki tab: token lagataar dekha gaya (feed_ok_token) aur
        us segment ka stream candle-band ke samay se aage nikal chuka (aakhri tick aa chuke). Warna None."""
        f = self.feed()
        if not f or not self.feed_ok_token(f, o, want):
            return None
        close_ts = (want + timedelta(minutes=5)).timestamp()
        if float((f.get("ex_hi") or {}).get(str(FEXT.get(o["seg"], 2)), 0)) < close_ts:
            return None                                  # stream abhi close tak nahi pahuncha
        out = []
        for b, op, hi, lo, cl in (f.get("c") or {}).get(self.fkey(o)) or []:
            if b + 300 <= close_ts:
                out.append({"t": datetime.fromtimestamp(b, IST), "o": op, "h": hi, "l": lo, "c": cl})
        return out

    def candles(self, o, direct=False, want=None, wait=True):
        """GitHub par: data hub (level tracker) ki candles. Hub ne kaam poora kar diya aur ye option nahi laaya,
        ya hub band hai, ya SHARE_WAIT nikal gaya -> khud laao (apne MUKHYA/BACKUP data account se).
        wait=False: hub abhi la raha ho to None (dusre option dekho, baad me aana)."""
        n = now()
        if want is None:
            want = n.replace(second=0, microsecond=0, minute=n.minute - n.minute % 5) - timedelta(minutes=5)
        fc = self.feed_candles(o, want)
        if fc is not None:
            self._feedn = getattr(self, "_feedn", 0) + 1
            return fc
        if ON_GITHUB and not direct:
            close_ts = (want + timedelta(minutes=5)).timestamp()
            while True:
                got = self.cached(o, want, n)
                if got is not None:
                    return got
                h = self.hub()
                alive = time.time() - h.get("at", 0) < 420
                started = h.get("close", 0) >= close_ts          # hub ne is candle ka kaam shuru kiya?
                done = started and h.get("done")
                if not alive or not started or done or time.time() > close_ts + SHARE_WAIT:
                    break                                   # hub se nahi milegi — khud laao
                if not wait:
                    return None
                time.sleep(0.5)
            self._direct = getattr(self, "_direct", 0) + 1
        out = []
        for att in range(6):
            n = now()
            p = {"exchange": o["seg"], "symboltoken": o["t"], "interval": "FIVE_MINUTE",
                 "fromdate": n.strftime("%Y-%m-%d 09:15"), "todate": n.strftime("%Y-%m-%d %H:%M")}
            r = self.call("getCandleData", p)
            rows = (r or {}).get("data") or []
            out = []
            for x in rows:
                t = datetime.strptime(str(x[0])[:16].replace("T", " "), "%Y-%m-%d %H:%M").replace(tzinfo=IST)
                if t + timedelta(minutes=5) <= n - timedelta(seconds=3):
                    out.append({"t": t, "o": float(x[1]), "h": float(x[2]), "l": float(x[3]), "c": float(x[4])})
            if r is None or any(k["t"] == want for k in out):
                break
            time.sleep(3)                     # Angel ne abhi band hui candle nahi di — 3 sec baad dobara
        return out

    # ───────── fund ─────────
    def locked(self):
        return sum(p["cost"] for p in self.st["positions"])

    def broker_avail(self, fresh=False):
        """LIVE: Angel account me abhi sach me kitna paisa trade ke liye bacha hai (rmsLimit 'net'). 15 sec cache."""
        if self.mode != "LIVE":
            return None
        c = getattr(self, "_bavail", None)
        if c and not fresh and time.time() - c[0] < 15:
            return c[1]
        r = self.call("rmsLimit")
        try:
            d = (r or {}).get("data") or {}
            v = float(d.get("net") if d.get("net") not in (None, "") else d.get("availablecash"))
        except Exception:
            return c[1] if c else None
        self._bavail = (time.time(), v)
        return v

    def usable(self):
        """Khata: shuru ka fund + aaj ka realised NET - khule trade me laga paisa.
        LIVE me isse zyada kabhi nahi jo Angel account me sach me bacha hai."""
        base = max(0.0, self.st["cap"] + self.st["realized"] - self.locked())
        b = self.broker_avail()
        return base if b is None else max(0.0, min(base, b))

    def angel_note(self):
        b = self.broker_avail(fresh=True) if self.mode == "LIVE" else None
        return "" if b is None else f" | Angel me asli available Rs {b:,.2f}"

    def fund_line(self):
        cap, rz, lk = self.st["cap"], self.st["realized"], self.locked()
        tot = cap + rz
        pa = self.bal.get("pnl_account", 0.0)
        if self.mode == "LIVE":
            b = self.broker_avail(fresh=True)
            return (f"Angel account (asli): available Rs {b if b is not None else 0:,.2f} | trade me laga Rs {lk:,.2f} | aaj NET Rs {rz:+,.2f}\n"
                    f"LIVE profit account: Rs {pa:+,.2f} (kal tak) {rz:+,.2f} (aaj) = Rs {pa + rz:+,.2f}")
        return (f"Trading fund: Rs {cap:,.2f} {rz:+,.2f} = Rs {tot:,.2f} | trade me laga Rs {lk:,.2f} | "
                f"available Rs {self.usable():,.2f}\n"
                f"Profit account: Rs {pa:+,.2f} (kal tak) {rz:+,.2f} (aaj) = Rs {pa + rz:+,.2f}")

    def load_bal(self):
        try:
            b = json.load(open(BAL_FILE))
        except Exception:
            b = {"start": self.cap_limit, "days": []}
        if "pnl_account" not in b:                      # purana carry-forward khata -> profit account me badlo
            b["pnl_account"] = round(b.get("balance", b.get("start", self.cap_limit)) - b.get("start", self.cap_limit), 2)
        b["start"] = self.cap_limit
        return b

    # ───────── orders ─────────
    def place(self, o, side, qty, price, sl_trigger=None):
        if self.mode != "LIVE":
            return f"PAPER-{int(time.time() * 1000)}"
        prm = {"variety": "STOPLOSS" if sl_trigger else "NORMAL", "tradingsymbol": o["s"], "symboltoken": o["t"],
               "transactiontype": side, "exchange": o["seg"], "ordertype": "STOPLOSS_LIMIT" if sl_trigger else "LIMIT",
               "producttype": "INTRADAY", "duration": "DAY", "price": f"{price:.2f}", "squareoff": "0", "stoploss": "0",
               "quantity": str(qty)}
        if sl_trigger:
            prm["triggerprice"] = f"{sl_trigger:.2f}"
        r = self.call("placeOrderFullResponse", prm)
        oid = ((r or {}).get("data") or {}).get("orderid")
        if not oid:
            self.tg(f"⚠ ORDER FAIL {o['s']} {side} {qty} @ {price:.2f}: {json.dumps(r)[:300]}")
        return oid

    def net_qty(self, tok, max_age=20):
        """LIVE: Angel position book me is option ki netqty. API fail = None (tab kuch maan kar faisla nahi)."""
        c = getattr(self, "_posbook", None)
        if not c or time.time() - c[0] > max_age:
            r = self.call("position")
            if not r or r.get("status") is False:
                return None
            c = (time.time(), r.get("data") or [])
            self._posbook = c
        q = 0
        for x in c[1]:
            if str(x.get("symboltoken")) == str(tok) and str(x.get("producttype", "")).upper() in ("INTRADAY", "MIS"):
                q += int(float(x.get("netqty") or 0))
        return q

    def manual_px(self, p, book):
        """Aapke haath se kiye SELL ka bhaav (orderBook me SL order ke alawa complete SELL)."""
        best = None
        for x in (book or {}).get("data") or []:
            if (str(x.get("symboltoken")) == str(p["o"]["t"]) and str(x.get("transactiontype")).upper() == "SELL"
                    and str(x.get("status", "")).lower() == "complete" and str(x.get("orderid")) != str(p.get("sl_oid"))):
                best = float(x.get("averageprice") or 0) or best
        return best

    def manual_check(self, p, book, ltp, force=False):
        """Position Angel par khatam (aapne app se bech diya) to: bacha SL cancel, MANUAL exit ka card. True = band hua."""
        try:    # entry ke turant baad Angel ki position book der se update hoti hai — 90 sec tak jaanch nahi
            et = datetime.strptime(f"{self.day} {p.get('entry_t', '00:00:00')}", "%Y-%m-%d %H:%M:%S").replace(tzinfo=IST)
            if (now() - et).total_seconds() < 90:
                return False
        except Exception:
            pass
        nq = self.net_qty(p["o"]["t"], max_age=0 if force else 20)
        if nq is None or nq > 0:
            return False
        time.sleep(3)                                   # dobara taaza jaanch — galti se band na maan lein
        nq = self.net_qty(p["o"]["t"], max_age=0)
        if nq is None or nq > 0:
            return False
        x = self.order_status(p.get("sl_oid"), book) or {}
        if str(x.get("status", "")).lower() not in ("complete", "rejected", "cancelled"):
            self.cancel(p["sl_oid"], "STOPLOSS")      # warna bacha SL SELL khaali position par short bana deta
        px = self.manual_px(p, book) or ltp
        self.tg(f"✋ [LIVE] {p['o']['s']} aapne khud band kiya (Angel position 0) — bacha SL order cancel, hisaab @ {px:.2f}")
        self.close(p, px, "MANUAL")
        return True

    def order_status(self, oid, book=None):
        if self.mode != "LIVE":
            return None
        ob = book if book is not None else (self.call("orderBook") or {})
        for x in ob.get("data") or []:
            if str(x.get("orderid")) == str(oid):
                return x
        return None

    def modify_sl(self, p, trigger):
        trigger = tick(trigger)
        if trigger <= p["sl"] + 0.001:
            return
        price = tick(trigger - SL_LIMIT_GAP)
        if self.mode == "LIVE" and p.get("sl_oid"):
            o = p["o"]
            prm = {"variety": "STOPLOSS", "orderid": p["sl_oid"], "ordertype": "STOPLOSS_LIMIT", "producttype": "INTRADAY",
                   "duration": "DAY", "price": f"{price:.2f}", "triggerprice": f"{trigger:.2f}", "quantity": str(p["qty"]),
                   "tradingsymbol": o["s"], "symboltoken": o["t"], "exchange": o["seg"]}
            r = self.call("modifyOrder", prm)
            if r is None or (isinstance(r, dict) and r.get("status") is False):
                log(f"SL modify fail {r}")
                return
        p["sl"] = trigger

    def cancel(self, oid, variety):
        if self.mode == "LIVE" and oid:
            self.call("cancelOrder", oid, variety)

    # ───────── entry ─────────
    def jump_level(self, trig, ltp):
        """Der se pakda: taaza LTP kisi UPAR wale level ke andar, trigger se MAX_CHASE point tak? -> (trig2, tgt2)"""
        for t2, g2 in LEVELS:
            if t2 > trig and t2 <= ltp < g2 and ltp - t2 <= MAX_CHASE:
                return t2, g2
        return None

    def try_entry(self, o, trig, tgt, close_px, ltp, conf=None, ckey=None, fresh=None):
        fl = fresh if fresh is not None else self.ltps([o], fresh=5).get(o["t"])   # order se theek pehle taaza LTP (5 sec ke andar ka)
        ltp = fl if fl else ltp
        if ltp is not None and (ltp >= tgt or ltp > close_px + MAX_CHASE):
            why = f"LTP {ltp:.2f} target {tgt} ke upar nikal chuka" if ltp >= tgt else \
                  f"LTP {ltp:.2f} candle close {close_px:.2f} se {ltp - close_px:.2f} point upar (max {MAX_CHASE:.0f})"
            self.st["seen"].append(f"LATE|{o['t']}|{trig}")
            j = self.jump_level(trig, ltp) if fl else None
            if j and not any(p["o"]["t"] == o["t"] and p["trig"] == j[0] for p in self.st["positions"]) \
                    and f"{o['t']}|{j[0]}|{ckey}" not in self.st["seen"]:
                allow = JUMP_LIVE if self.mode == "LIVE" else JUMP_PAPER
                if allow:
                    self.tg(f"⤴ [{self.mode}] LEVEL BADLA (der se pakda): {o['m']} {int(o['k'])} {o['cp']} {trig}->{tgt} ka signal, "
                            f"par LTP {ltp:.2f} ab {j[0]}->{j[1]} level me ({ltp - j[0]:.2f} point upar, max {MAX_CHASE:.0f}) → is level par entry")
                    self.st["seen"].append(f"{o['t']}|{j[0]}|{ckey}")
                    c2 = dict(conf or {}); c2["jump_from"] = f"{trig}->{tgt}"; c2["sig_ltp"] = ltp
                    return self.try_entry(o, j[0], j[1], float(j[0]), ltp, c2, ckey=ckey, fresh=ltp)
                why += f" | LTP ab {j[0]}->{j[1]} level me — LIVE me level-badal entry band (sirf PAPER)"
            self.tg(f"⏭ [{self.mode}] SIGNAL CHHODA (der ho gayi): {o['m']} {int(o['k'])} {o['cp']} {trig}->{tgt} | {why}")
            return
        if DIR_FILTER:
            f = self.feed() or {}
            sa = (f.get("spot_avg") or {}).get(o["m"])
            sp = ((f.get("ltp") or {}).get(f"{FEXT['NSE' if o['m'] == 'NIFTY' else 'BSE']}:{'99926000' if o['m'] == 'NIFTY' else '99919000'}") or [None])[0]
            if not sa or not sa[2] or sp is None:
                self.tg(f"⏭ [{self.mode}] SIGNAL CHHODA (disha ka data nahi): {o['m']} {int(o['k'])} {o['cp']} {trig}->{tgt} | index ka din-ausat abhi pakka nahi")
                self.st["seen"].append(f"DIR|{o['t']}|{trig}")
                return
            up = sp > sa[0]
            if (o["cp"] == "CE") != up:
                self.tg(f"⏭ [{self.mode}] SIGNAL CHHODA (disha ulti): {o['m']} {int(o['k'])} {o['cp']} {trig}->{tgt} | "
                        f"{o['m']} {sp:.2f} din ke ausat {sa[0]:.2f} ke {'upar' if up else 'neeche'} — {'sirf CE' if up else 'sirf PE'}")
                self.st["seen"].append(f"DIR|{o['t']}|{trig}")
                return
        if ltp is not None and ltp < trig:
            self.tg(f"⏭ [{self.mode}] SIGNAL CHHODA (level toota): {o['m']} {int(o['k'])} {o['cp']} {trig}->{tgt} | "
                    f"candle close {close_px:.2f} tha, par LTP {ltp:.2f} ab trigger {trig} ke neeche")
            self.st["seen"].append(f"BELOW|{o['t']}|{trig}")
            return
        price = tick((ltp if ltp else close_px) + ENTRY_BUF, up=True)
        use = self.usable()

        def need(n):
            v = price * o["lot"] * n
            return v + charges(o["seg"], "BUY", v)["total"]
        want = LOTS[trig]
        lots = want
        while lots >= MIN_LOTS and need(lots) > use:
            lots -= 1
        if lots < MIN_LOTS:
            self.tg(f"⏭ [{self.mode}] SIGNAL CHHODA (fund kam): {o['m']} {int(o['k'])} {o['cp']} {trig}->{tgt} | 1 lot ({o['lot']}) "
                    f"@ {price:.2f} ke liye bhi Rs {need(MIN_LOTS):,.2f} chahiye (charge sahit), bacha Rs {use:,.2f}")
            self.st["seen"].append(f"SKIP|{o['t']}|{trig}")
            return
        if lots < want:
            self.tg(f"↘ [{self.mode}] {want} lot ke liye Rs {need(want):,.2f} chahiye, bacha Rs {use:,.2f} → {lots} lot par shift")
        fill = None
        while lots >= MIN_LOTS:
            qty = o["lot"] * lots
            oid = self.place(o, "BUY", qty, price)
            if not oid:
                return
            if self.mode != "LIVE":
                fill = price; break
            rej = None
            for _ in range(20):                      # 20 sec tak bharne ka intezaar
                time.sleep(1)
                x = self.order_status(oid) or {}
                stt = str(x.get("status", "")).lower()
                if stt == "complete":
                    fill = float(x.get("averageprice") or price); break
                if stt in ("rejected", "cancelled"):
                    rej = f"{stt.upper()}: {x.get('text')}"; break
            if fill is not None:
                break
            if rej:
                self.tg(f"❌ [LIVE] ENTRY {lots} lot ({qty}) {o['s']} @ {price:.2f} Angel ne {rej}")
                lots -= 1
                if lots >= MIN_LOTS:
                    self.tg(f"↘ [LIVE] ab {lots} lot try kar raha hoon")
                continue
            self.cancel(oid, "NORMAL")
            x = self.order_status(oid) or {}
            if int(float(x.get("filledshares") or 0)) == 0:
                self.tg(f"⏳ [LIVE] ENTRY nahi bhara (20 sec) — cancel: {o['s']} @ {price:.2f}"); return
            fill = float(x.get("averageprice") or price); qty = int(float(x.get("filledshares"))); break
        if fill is None:
            return
        val = fill * qty
        bc = charges(o["seg"], "BUY", val)
        sl = tick(fill * (1 - SL_PCT))
        sl_oid = self.place(o, "SELL", qty, tick(sl - SL_LIMIT_GAP), sl_trigger=sl)
        pos = {"o": o, "trig": trig, "tgt": tgt, "qty": qty, "lots": lots, "fill": fill, "val": round(val, 2),
               "buy_chg": bc["total"], "buy_bd": bc, "cost": round(val + bc["total"], 2), "sl": sl, "sl0": sl, **(conf or {}),
               "sl_oid": sl_oid, "peak": fill, "hit": False, "entry_t": now().strftime("%H:%M:%S")}
        self.st["positions"].append(pos)
        self.save()
        self.tg(f"🟢 [{self.mode}] ENTRY {o['m']} {int(o['k'])} {o['cp']} | level {trig}->{tgt} | {lots} lot ({qty}) @ {fill:.2f}\n"
                f"Fund laga: premium Rs {val:,.2f} + buy charge Rs {bc['total']:,.2f} = Rs {val + bc['total']:,.2f}\n"
                f"Charge: {chg_line(bc, 'BUY')}\n"
                f"SL {sl:.2f} ({SL_PCT * 100:.0f}%) | target {tgt} ke baad 1pt trail\n{self.fund_line()}")

    # ───────── position manage (har second) ─────────
    def manage(self):
        if not self.st["positions"]:
            return
        lt = self.ltps([p["o"] for p in self.st["positions"]], fresh=15)
        try:   # har poll ka LTP save — baad me paper vs backtest exact milaan ke liye
            n_ = now()
            with open(os.path.join(HERE, f"ltp_path_{n_:%Y-%m-%d}.csv"), "a") as f:
                for p in self.st["positions"]:
                    v = lt.get(p["o"]["t"])
                    if v is not None:
                        f.write(f"{n_:%H:%M:%S},{p['o']['s']},{p['trig']},{v}\n")
        except Exception:
            pass
        book = None
        if self.mode == "LIVE":                   # orderBook limit 1/sec — feed ke saath loop tez, isliye 2.5 sec me ek baar
            if getattr(self, "_book", None) is None or time.time() - getattr(self, "_book_t", 0) >= 2.5:
                self._book, self._book_t = (self.call("orderBook") or {}), time.time()
            book = self._book
        for p in list(self.st["positions"]):
            ltp = lt.get(p["o"]["t"])
            if ltp is None:
                continue
            if ltp > p["peak"]:
                p["peak"] = ltp; p["peak_t"] = now().strftime("%H:%M:%S")
            if not p["hit"] and ltp >= p["tgt"]:
                p["hit"] = True
                self.tg(f"🎯 [{self.mode}] TARGET {p['o']['m']} {int(p['o']['k'])} {p['o']['cp']} {p['trig']}->{p['tgt']} chhua — ab 1pt trail")
            if p["hit"]:
                self.modify_sl(p, max(p["tgt"] - TRAIL, p["peak"] - TRAIL))
            # exit check
            exit_px = None
            if self.mode == "LIVE":
                x = self.order_status(p["sl_oid"], book) or {}
                stt = str(x.get("status", "")).lower()
                if stt != "complete" and self.manual_check(p, book, ltp, force=stt in ("rejected", "cancelled")):
                    continue
                if stt == "complete":
                    exit_px = float(x.get("averageprice") or p["sl"])
                elif stt in ("rejected", "cancelled"):
                    self.tg(f"⚠ SL order {stt} {p['o']['s']} ({x.get('text')}) — naya SL laga raha hoon")
                    p["sl_oid"] = self.place(p["o"], "SELL", p["qty"], tick(p["sl"] - SL_LIMIT_GAP), sl_trigger=p["sl"])
                elif ltp < p["sl"] - SL_LIMIT_GAP:
                    # gap: bhaav SL-LIMIT ke neeche, order atka. 6 sec lagataar aisa rahe tabhi — aur taaza order book
                    # se pakka karke: SL bhar chuka ho to wahi; cancel hone ki pushti + position bachi ho tabhi naya SELL
                    p.setdefault("gap_t", time.time())
                    if time.time() - p["gap_t"] >= 6:
                        fb = self.call("orderBook") or {}
                        self._book, self._book_t = fb, time.time()
                        x2 = self.order_status(p["sl_oid"], fb) or {}
                        if str(x2.get("status", "")).lower() == "complete":
                            exit_px = float(x2.get("averageprice") or p["sl"])
                        else:
                            self.cancel(p["sl_oid"], "STOPLOSS")
                            time.sleep(1)
                            fb = self.call("orderBook") or {}
                            self._book, self._book_t = fb, time.time()
                            x3 = self.order_status(p["sl_oid"], fb) or {}
                            s3 = str(x3.get("status", "")).lower()
                            done = int(float(x3.get("filledshares") or 0))
                            nq = self.net_qty(p["o"]["t"], max_age=0)
                            left = p["qty"] - done if nq is None else min(p["qty"] - done, max(0, nq))
                            if s3 == "complete" or (s3 == "cancelled" and left <= 0):
                                exit_px = float(x3.get("averageprice") or p["sl"])
                            elif s3 == "cancelled":                 # cancel pakka (order book se) — bacha hua becho
                                oid = self.place(p["o"], "SELL", left, tick(max(0.05, ltp - EXIT_BUF)))
                                for _ in range(10):
                                    time.sleep(1)
                                    y = self.order_status(oid) or {}
                                    if str(y.get("status", "")).lower() == "complete":
                                        px2 = float(y.get("averageprice") or ltp)
                                        a1 = float(x3.get("averageprice") or 0)
                                        exit_px = (a1 * done + px2 * left) / (done + left) if done else px2
                                        break
                                if exit_px is None:
                                    self.tg(f"⚠⚠ GAP EXIT NAHI BHARA {p['o']['s']} — TURANT APP SE BECHIYE")
                                    p["sl_oid"] = oid
                            else:
                                self.tg(f"⚠ GAP: {p['o']['s']} SL order '{s3 or '?'}', position {nq} — pakka nahi, 6 sec baad dobara jaanch")
                                p["gap_t"] = time.time()
                else:
                    p.pop("gap_t", None)                 # bhaav wapas aaya — gap ki ginti shuru se
            elif ltp <= p["sl"]:
                exit_px = min(p["sl"], ltp)      # PAPER: trigger ya us waqt ka LTP, jo kam ho
            if exit_px is not None:
                self.close(p, exit_px, p.get("exit_why") or ("TRAIL" if p["hit"] else "SL"))
        self.save()

    def close(self, p, px, why):
        o = p["o"]
        gross = (px - p["fill"]) * p["qty"]
        buy_c = p.get("buy_chg") or charges(o["seg"], "BUY", p["fill"] * p["qty"])["total"]
        sc = charges(o["seg"], "SELL", px * p["qty"])
        chg = buy_c + sc["total"]
        net = gross - chg
        self.st["realized"] += net
        self.st["gross"] = self.st.get("gross", 0.0) + gross
        self.st["charges"] = self.st.get("charges", 0.0) + chg
        self.st["positions"].remove(p)
        self.st["closed"].append({"s": o["s"], "lv": f"{p['trig']}->{p['tgt']}", "qty": p["qty"], "in": p["fill"],
                                  "out": px, "gross": round(gross, 2), "chg": round(chg, 2), "net": round(net, 2),
                                  "why": why, "t": now().strftime("%H:%M:%S"), "e_t": p.get("entry_t", "")})
        self.save()
        c = self.st["closed"]
        fund_now = self.st["cap"] + self.st["realized"]
        lk = self.locked(); base = self.bal.get("start", self.cap_limit)
        pa_tot = self.bal.get("pnl_account", 0.0) + self.st["realized"]
        ok = net > 0
        head = (f"{'✅' if ok else '🔻'} <b>{o['m']} {int(o['k'])} {o['cp']}</b> · {p['trig']}→{p['tgt']} · {why}\n"
                f"<pre>"
                f"Gross      {'+' if gross >= 0 else '-'} ₹{abs(gross):,.2f}\n"
                f"Charges    - ₹{chg:,.2f}  (buy {buy_c:,.2f} + sell {sc['total']:,.2f})\n"
                f"NET        {'+' if net >= 0 else '-'} ₹{abs(net):,.2f}\n"
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Aaj        {len(c)} trade · NET {'+' if self.st['realized'] >= 0 else '-'} ₹{abs(self.st['realized']):,.2f}\n"
                + (f"Angel avl  ₹{self.broker_avail(fresh=True) or 0:,.2f}  (asli account)\n"
                   f"Open trade {len(self.st['positions'])} · laga ₹{lk:,.2f}\n" if self.mode == "LIVE" else
                   f"Fund       ₹{self.st['cap']:,.0f} {'+' if self.st['realized'] >= 0 else '-'} {abs(self.st['realized']):,.2f} = ₹{fund_now:,.2f}\n"
                   f"Open trade {len(self.st['positions'])} · laga ₹{lk:,.2f}\n"
                   f"Available  ₹{max(0.0, fund_now - lk):,.2f}\n") +
                f"━━━━━━━━━━━━━━━━━━━━━━\n"
                f"Profit A/c {'+' if pa_tot >= 0 else '-'} ₹{abs(pa_tot):,.2f}  (kal tak {self.bal.get('pnl_account', 0):+,.2f})"
                f"</pre>")
        if self.st["positions"]:
            head += "\n<b>Khule trade:</b>\n" + "\n".join(
                f"• {q['o']['m']} {int(q['o']['k'])} {q['o']['cp']} {q['trig']}→{q['tgt']} · {q['qty']} @ {q['fill']:.2f} · ₹{q['cost']:,.2f}"
                for q in self.st["positions"][:6])
        sent = False
        try:
            from trade_card import trade_card
            bb = p.get("buy_bd") or charges(o["seg"], "BUY", p["fill"] * p["qty"])
            base = self.bal.get("start", self.cap_limit)
            fund_now = self.st["cap"] + self.st["realized"]
            d = dict(mode=self.mode, date=self.day, index=o["m"], strike=int(o["k"]), cp=o["cp"], symbol=o["s"],
                     trig=p["trig"], tgt=p["tgt"], conf_t=p.get("conf_t"), conf_close=p.get("conf_close"),
                     prev_close=p.get("prev_close"), sig_ltp=p.get("sig_ltp"), jump_from=p.get("jump_from"),
                     entry_t=p.get("entry_t", ""), entry=p["fill"], lots=p.get("lots", p["qty"] // o["lot"]), lot=o["lot"],
                     qty=p["qty"], entry_val=p["fill"] * p["qty"], buy_chg=bb, sl=p.get("sl0", p.get("sl")), peak=p.get("peak"),
                     peak_t=p.get("peak_t"),
                     exit_t=now().strftime("%H:%M:%S"), exit=px, why=why, exit_val=px * p["qty"], sell_chg=sc,
                     gross=gross, chg=chg, net=net, start=base, day_trades=len(c), day_gross=self.st["gross"],
                     day_chg=self.st["charges"], total_pnl=fund_now - base, fund_now=fund_now,
                     locked=self.locked(), available=self.usable())
            img = os.path.join(HERE, f"card_{int(time.time() * 1000)}.jpg")
            trade_card(img, d)
            sent = self.tg_photo(img, head)
            try:
                os.remove(img)
            except Exception:
                pass
        except Exception:
            log(traceback.format_exc())
        if not sent:
            import re as _re
            self.tg(_re.sub(r"<[^>]+>", "", head) + f"\nGross Rs {gross:+,.2f} | charges Rs {chg:,.2f} (buy {buy_c:,.2f} + sell {sc['total']:,.2f}, STT {sc['stt']:.2f})"
                    f"\nAAJ: gross Rs {self.st['gross']:+,.2f} | charges Rs {self.st['charges']:,.2f}\n{self.fund_line()}")

    def level_fail(self):
        """15 minute candle trigger level ke neeche close (target se pehle) -> turant exit. 18% hard SL alag se laga rehta hai."""
        n = now()
        for p in list(self.st["positions"]):
            if p["hit"] or not LEVEL_FAIL_15M:
                continue
            o = p["o"]
            if "lf_from" not in p:                       # entry ke baad wali pehli 15m candle
                p["lf_from"] = (p.get("conf_t") or "")[6:11] or n.strftime("%H:%M")
            cs = self.candles(o, direct=True)
            time.sleep(0.4)
            for k in cs:                                 # 15m candle ka aakhri 5m hissa: :10 :25 :40 :55 par shuru
                end = k["t"] + timedelta(minutes=5)
                st15 = end - timedelta(minutes=15)
                early = (st15.strftime("%H:%M") < p["lf_from"]) if LF_MODE == "after" else (end.strftime("%H:%M") <= p["lf_from"])
                if k["t"].minute % 15 != 10 or early or end > n:
                    continue
                if f"{end:%H:%M}" in p.get("lf_seen", []):
                    continue
                p.setdefault("lf_seen", []).append(f"{end:%H:%M}")
                if k["c"] < p["trig"]:
                    st15 = end - timedelta(minutes=15)
                    log(f"LEVEL FAIL {o['s']} 15m {st15:%H:%M}-{end:%H:%M} close {k['c']:.2f} < {p['trig']}")
                    p["lf_info"] = f"15m {st15:%H:%M}-{end:%H:%M} close {k['c']:.2f} < {p['trig']}"
                    self.exit_now(p, "LEVEL FAIL")
                    break
        self.save()

    def exit_now(self, p, why):
        lt = self.ltps([p["o"]], fresh=5)
        ltp = lt.get(p["o"]["t"])
        if ltp is None:
            return
        if self.mode == "LIVE":
            if self.manual_check(p, self.call("orderBook") or {}, ltp, force=True):
                return
            self.cancel(p["sl_oid"], "STOPLOSS")
            oid = self.place(p["o"], "SELL", p["qty"], tick(max(0.05, ltp - EXIT_BUF)))
            for _ in range(15):
                time.sleep(1)
                x = self.order_status(oid) or {}
                if str(x.get("status", "")).lower() == "complete":
                    ltp = float(x.get("averageprice") or ltp); break
            else:
                self.tg(f"⚠⚠ {why} EXIT NAHI BHARA {p['o']['s']} — TURANT APP SE BECHIYE")
                p["sl_oid"] = oid
                p["exit_why"] = why            # baad me bhare to card par asli wajah (jaise LEVEL FAIL) aaye, "SL" nahi
                return
        self.close(p, ltp, why)

    def square_off(self):
        lt = self.ltps([p["o"] for p in self.st["positions"]], fresh=5) if self.st["positions"] else {}
        for p in list(self.st["positions"]):
            ltp = lt.get(p["o"]["t"], p["sl"])
            if self.mode == "LIVE":
                if self.manual_check(p, self.call("orderBook") or {}, ltp, force=True):
                    continue
                self.cancel(p["sl_oid"], "STOPLOSS")
                oid = self.place(p["o"], "SELL", p["qty"], tick(max(0.05, ltp - EXIT_BUF)))
                for _ in range(15):
                    time.sleep(1)
                    x = self.order_status(oid) or {}
                    if str(x.get("status", "")).lower() == "complete":
                        ltp = float(x.get("averageprice") or ltp); break
                else:
                    self.tg(f"⚠⚠ 15:20 EXIT NAHI BHARA {p['o']['s']} — TURANT APP SE BECHIYE")
                    continue
            self.close(p, ltp, "15:20")

    # ───────── signal check (har 5m candle close ke baad) ─────────
    def check_signals(self):
        self._direct = 0
        t0 = time.time()
        self.load_chain()
        allo = [o for m in self.chain for o in self.chain[m]]
        lt = self.ltps(allo)
        n = now()
        want = n.replace(second=0, microsecond=0, minute=n.minute - n.minute % 5) - timedelta(minutes=5)
        close_ts = int((want + timedelta(minutes=5)).timestamp())
        pre, prv = self.pre_hist.get(close_ts), self.pre_hist.get(close_ts - 300)
        M = PRE_MARGIN

        def maybe(o):
            t = o["t"]
            c = (pre or {}).get(t, lt.get(t))
            if c is None:
                return False
            if prv and t in prv:      # pichhli candle ka close (namoona) trigger ke paas/neeche, ab upar -> CROSS mumkin
                p0 = prv[t]
                return any(c > tr - M and p0 <= tr + M and c < tg + M for tr, tg in LEVELS)
            return BAND[0] <= c <= BAND[1] and any(tr - M <= c < tg + M for tr, tg in LEVELS)
        f = self.feed()
        if f:                                      # dono segment ka stream close ke aage nikle (max 8 sec)
            for _ in range(32):
                ff = self.feed() or {}
                hi = ff.get("ex_hi") or {}
                if all(float(hi.get(str(FEXT[sg]), 0)) >= close_ts for sg in {o["seg"] for o in allo}):
                    break
                time.sleep(0.25)
            f = self.feed() or f
        ffull = {self.fkey(o) for o in allo if f and self.feed_ok_token(f, o, want)}
        cand = [o for o in allo if self.fkey(o) in ffull or maybe(o)]
        self._feedn = 0
        self._pre_note = (f"feed {f.get('name')} {len(ffull)}/{len(allo)}" if f else "feed nahi") + \
            f", namoona {'haan' if pre else 'nahi'}/{'haan' if prv else 'nahi'}"
        pending = list(cand)
        last_m = time.time()

        def keep_managing():
            nonlocal last_m
            if self.st["positions"] and time.time() - last_m >= 2:
                try:
                    self.manage()                         # scan ke beech bhi khule trade sambhalo (SL / trail / gap)
                except Exception:
                    log(traceback.format_exc())
                last_m = time.time()
        while pending:
            for o in list(pending):
                if self.fkey(o) in ffull:
                    cs = self.feed_candles(o, want)      # feed wale token: sirf feed (REST nahi)
                    if cs is None:
                        if time.time() > close_ts + REST_AFTER:
                            pending.remove(o)            # feed close tak nahi pahuncha — is baar chhodo
                        continue
                    self._feedn += 1
                else:
                    if time.time() < close_ts + REST_AFTER:
                        continue                         # REST candle Angel par +20s ke baad taiyar
                    cs = self.candles(o, want=want, wait=False)
                    if cs is None:
                        continue
                pending.remove(o)
                self.eval_signal(o, cs, n, lt)
                keep_managing()
            if pending:
                keep_managing()
                time.sleep(0.25)
        self.save()
        log(f"SCAN {want + timedelta(minutes=5):%H:%M} cand {len(cand)}/{len(allo)} ({self._pre_note}) | {time.time() - t0:.1f}s | feed se {self._feedn} | API se {self._direct} | API {self.api_stats()}")

    def pre_sample(self, nb):
        """5m candle band hone se theek pehle sab option ka LTP (2 call) — candle close ka andaza.
        Isse sirf wahi option chune jaate hain jinme level cross mumkin hai (candle call 80-90% kam)."""
        try:
            self.load_chain()
            allo = [o for m in self.chain for o in self.chain[m]]
            got = self.ltps(allo)
            if got:
                self.pre_hist[int(nb.timestamp())] = got
                for k in sorted(self.pre_hist)[:-3]:
                    self.pre_hist.pop(k, None)
        except Exception:
            log(traceback.format_exc())

    def eval_signal(self, o, cs, n, lt):
        if len(cs) < 1:
            return
        k = cs[-1]
        if n - k["t"] > timedelta(minutes=9, seconds=30):   # sirf abhi band hui candle (rate-limit/proxy der ke liye 9.5 min)
            return
        prev = cs[-2]["c"] if len(cs) >= 2 else k["o"]
        for trig, tgt in LEVELS:
            key = f"{o['t']}|{trig}|{k['t']:%H:%M}"
            if key in self.st["seen"]:
                continue
            if k["c"] > trig and prev <= trig and k["c"] < tgt:
                self.st["seen"].append(key)
                if any(p["o"]["t"] == o["t"] and p["trig"] == trig for p in self.st["positions"]):
                    continue
                log(f"SIGNAL {o['s']} {trig}->{tgt} close {k['c']:.2f} @ {k['t']:%H:%M}")
                conf = {"conf_t": f"{k['t']:%H:%M}-{k['t'] + timedelta(minutes=5):%H:%M}", "conf_close": k["c"],
                        "prev_close": prev, "sig_ltp": lt.get(o["t"])}
                self.try_entry(o, trig, tgt, k["c"], lt.get(o["t"]), conf, ckey=f"{k['t']:%H:%M}")

    # ───────── main ─────────
    def normalize_state(self):
        """Purane (Rs 37/order wale) trade ko Angel charges ke hisaab se dobara ginna — ek hi baar."""
        if self.st.get("chg_v") == 2:
            return
        g = cg = rz = 0.0
        for x in self.st["closed"]:
            seg = "BFO" if x["s"].startswith("SENSEX") else "NFO"
            if "gross" not in x:
                x["gross"] = round((x["out"] - x["in"]) * x["qty"], 2)
                x["chg"] = round(charges(seg, "BUY", x["in"] * x["qty"])["total"] + charges(seg, "SELL", x["out"] * x["qty"])["total"], 2)
                x["net"] = round(x["gross"] - x["chg"], 2)
            g += x["gross"]; cg += x["chg"]; rz += x["net"]
        for p in self.st["positions"]:
            if "buy_chg" not in p:
                p["buy_chg"] = charges(p["o"]["seg"], "BUY", p["fill"] * p["qty"])["total"]
                p["cost"] = round(p["fill"] * p["qty"] + p["buy_chg"], 2)
        old = self.st["realized"]
        self.st.update({"gross": g, "charges": cg, "realized": rz, "chg_v": 2})
        self.save()
        if self.st["closed"] and abs(old - rz) > 0.005:
            self.tg(f"🧮 [{self.mode}] Aaj ke {len(self.st['closed'])} band trade Angel ke asli charges se dobara gine:\n"
                    f"gross Rs {g:+,.2f} | charges Rs {cg:,.2f} | realised NET Rs {rz:+,.2f} (pehle Rs 37/order se Rs {old:+,.2f} tha)")

    def migrate_sl(self):
        """Purane khule trade (25% SL) ko naye SL% par laao — sirf upar khiskta hai."""
        msg = []
        for p in self.st["positions"]:
            if p["hit"]:
                continue
            new = tick(p["fill"] * (1 - SL_PCT))
            if new > p["sl"] + 0.001:
                old = p["sl"]
                self.modify_sl(p, new)
                if p["sl"] > old:
                    msg.append(f"{p['o']['m']} {int(p['o']['k'])} {p['o']['cp']} {p['trig']}->{p['tgt']}: SL {old:.2f} → {p['sl']:.2f}")
        if msg:
            self.save()
            self.tg(f"🔧 [{self.mode}] SL {SL_PCT * 100:.0f}% par shift (khule trade):\n" + "\n".join(msg))

    def wait_for_market(self):
        """Market ke bahar: agle din 09:08 tak (ya job budget tak) ruko. True = ab market time hai."""
        while time.time() - T0 < JOB_BUDGET_S - 60:
            n = now()
            if n.weekday() < 5 and (9, 8) <= (n.hour, n.minute) < SQUARE_OFF:
                return True
            nxt = n.replace(hour=9, minute=8, second=0, microsecond=0)
            if n >= nxt:
                nxt += timedelta(days=1)
            while nxt.weekday() >= 5:
                nxt += timedelta(days=1)
            time.sleep(max(5, min((nxt - n).total_seconds(), JOB_BUDGET_S - 60 - (time.time() - T0))))
        return False

    def run(self):
        if not self.wait_for_market():
            return
        self.day = now().strftime("%Y-%m-%d")
        self.st = self.load_state()
        if self.st.get("done"):
            return
        self.login()
        if getattr(self, "no_proxy_note", False):
            self.tg("⚠ LIVE maanga gaya tha, lekin ANGEL_PROXY (fixed IP) secret nahi hai — GitHub se asli order reject honge, isliye PAPER chal raha hai.")
        self.bal = self.load_bal()
        if self.st["cap"] is None or abs(self.st["cap"] - self.cap_limit) > 0.005:
            old = self.st["cap"]
            self.st["cap"] = self.cap_limit                    # roz subah fix 50k; munafa/ghata profit account me
            self.save()
            if old is not None:
                self.tg(f"🔧 [{self.mode}] Trading fund ab roz Rs {self.cap_limit:,.0f} se shuru hoga (aaj ka shuru Rs {old:,.2f} tha → Rs {self.cap_limit:,.2f}).\n"
                        f"Kal tak ka kamaya Rs {self.bal['pnl_account']:+,.2f} ab alag PROFIT ACCOUNT me hai.")
        self.normalize_state()
        self.migrate_sl()
        if self.st.get("started") and self.st["positions"]:
            self.tg(f"🔄 [{self.mode}] naya GitHub job — khule trade {len(self.st['positions'])}, aaj ka net Rs {self.st['realized']:,.2f}")
        self.st["started"] = True; self.save()
        if not self.st.get("start_msg"):
            self.st["start_msg"] = True; self.save()
            self.tg(f"▶ MONGRE LEVEL [{self.mode}] shuru | " + (f"Angel account available Rs {self.broker_avail(fresh=True) or 0:,.2f} (asli, max seema Rs {self.st['cap']:,.0f})" if self.mode == "LIVE" else f"aaj ka trading fund Rs {self.st['cap']:,.2f}") + f" | Profit account Rs {self.bal['pnl_account']:+,.2f} ({len(self.bal['days'])} din"
                f"{', Angel free cash ' + format(self.broker_cash() or 0, ',.2f') if self.mode == 'LIVE' else ''})\n"
                f"Niyam: har level pehle 2 lot, fund kam to 1 lot | SL {SL_PCT * 100:.0f}% | {'entry ke baad shuru hui ' if LF_MODE == 'after' else ''}15m candle ka close level ke neeche = exit | target ke baad 1pt trail | 15:20 sab band")
        last5 = None
        while True:
            n = now()
            hm = (n.hour, n.minute)
            if time.time() - T0 > JOB_BUDGET_S:
                self.save(); log("job budget khatam — agla GitHub job yahin se aage chalayega"); return
            if hm >= SQUARE_OFF:
                self.square_off()
                c = self.st["closed"]
                self.tg(f"🏁 [{self.mode}] DIN KHATAM | trade {len(c)} | jeet {sum(1 for x in c if x['net'] > 0)} | "
                        f"haar {sum(1 for x in c if x['net'] <= 0)}\n"
                        f"Gross Rs {self.st.get('gross', 0):+,.2f} | charges Rs {self.st.get('charges', 0):,.2f} | "
                        f"realised NET Rs {self.st['realized']:+,.2f}\n"
                        f"Profit account: Rs {self.bal['pnl_account']:+,.2f} (kal tak) {self.st['realized']:+,.2f} (aaj) = "
                        f"Rs {self.bal['pnl_account'] + self.st['realized']:+,.2f} ({len(self.bal['days']) + 1} din)\n"
                        f"Kal subah trading fund phir Rs {self.cap_limit:,.2f} se shuru hoga")
                if not any(d.get("day") == self.day for d in self.bal["days"]):
                    self.bal["pnl_account"] = round(self.bal["pnl_account"] + self.st["realized"], 2)
                    self.bal["days"].append({"day": self.day, "net": round(self.st["realized"], 2),
                                             "gross": round(self.st.get("gross", 0), 2), "charges": round(self.st.get("charges", 0), 2),
                                             "trades": len(c), "pnl_account": self.bal["pnl_account"]})
                    json.dump(self.bal, open(BAL_FILE, "w"), indent=1)
                self.st["done"] = True; self.save()
                break
            slot = (n.hour * 60 + n.minute) // 5
            nb = n.replace(second=0, microsecond=0, minute=n.minute - n.minute % 5) + timedelta(minutes=5)
            if ENTRY_FROM <= hm < ENTRY_TILL and 0 < (nb - n).total_seconds() <= 6 and self._pre_for != nb:
                self._pre_for = nb
                self.pre_sample(nb)
            if ENTRY_FROM <= hm < ENTRY_TILL and n.second >= (FEED_SETTLE + 1 if self.feed() else REST_AFTER) and slot != last5:
                last5 = slot
                try:
                    self.check_signals()
                except Exception:
                    log(traceback.format_exc())
                try:
                    if self.st["positions"] and n.minute % 15 == 0:   # 15m candle abhi band hui
                        self.level_fail()
                except Exception:
                    log(traceback.format_exc())
            try:
                self.manage()
            except Exception:
                log(traceback.format_exc())
            time.sleep(1)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--env", default=None)
    ap.add_argument("--check", action="store_true", help="sirf login + IP + Telegram test, koi order nahi")
    ap.add_argument("--test-option", action="store_true", help="NIFTY ATM CE 1 lot LIMIT BUY (LTP se 20 pct neeche) phir cancel")
    ap.add_argument("--test-order", action="store_true", help="SBIN 1 share LIMIT BUY (LTP se 3 pct neeche) — Angel tak order pahunchta hai ya nahi")
    a = ap.parse_args()
    if not ON_GITHUB:
        try:
            from dotenv import load_dotenv
            load_dotenv(a.env or os.path.join(os.getcwd(), ".env"))
        except ImportError:
            pass
    if a.test_option:
        b = Bot(a.env); b.login(); b.load_chain()
        ch = sorted([x for x in b.chain["NIFTY"] if x["cp"] == "CE"], key=lambda x: x["k"])
        o = ch[len(ch) // 2]
        ltp = b.ltps([o]).get(o["t"]) or 0.0
        px = max(0.05, tick(ltp * 0.8)) if ltp else 1.0
        if b.mode != "LIVE":
            print("mode LIVE nahi hai — .env me MONGRE_LEVEL_MODE=LIVE aur CONFIRM chahiye"); sys.exit(1)
        oid = b.place(o, "BUY", o["lot"], px)
        time.sleep(3)
        st = ""
        if oid:
            x = b.order_status(oid) or {}
            st = f"{x.get('status')} | {x.get('text')}"
            if any(w in st.lower() for w in ("open", "pending", "trigger")):
                b.cancel(oid, "NORMAL"); st += " -> CANCEL kar diya"
        msg = (f"🧪 TEST OPTION ORDER {o['s']} 1 lot ({o['lot']}) LIMIT BUY @ {px:.2f} (LTP {ltp:.2f})\n"
               f"Order ID: {oid or 'NAHI MILA (upar ORDER FAIL dekho)'}\nAngel jawab: {st}")
        print(msg); b.tg(msg); sys.exit(0)
    if a.test_order:
        b = Bot(a.env); b.login()
        q = b.call("ltpData", "NSE", "SBIN-EQ", "3045") or {}
        ltp = float(((q.get("data") or {}).get("ltp")) or 0)
        px = tick(ltp * 0.97) if ltp else 100.0
        prm = {"variety": "NORMAL", "tradingsymbol": "SBIN-EQ", "symboltoken": "3045", "transactiontype": "BUY",
               "exchange": "NSE", "ordertype": "LIMIT", "producttype": "INTRADAY", "duration": "DAY",
               "price": f"{px:.2f}", "squareoff": "0", "stoploss": "0", "quantity": "1"}
        r = b.sc.placeOrderFullResponse(prm)
        oid = ((r or {}).get("data") or {}).get("orderid")
        time.sleep(3)
        st = ""
        if oid:
            for x in (b.call("orderBook") or {}).get("data") or []:
                if str(x.get("orderid")) == str(oid):
                    st = f"{x.get('status')} | {x.get('text')}"
            if "open" in st.lower() or "pending" in st.lower():
                b.call("cancelOrder", oid, "NORMAL"); st += " -> CANCEL kar diya"
        msg = (f"🧪 TEST ORDER SBIN 1 share LIMIT BUY @ {px:.2f} (LTP {ltp:.2f})\n"
               f"Order ID: {oid or 'NAHI MILA'}\nAngel jawab: {st or json.dumps(r)[:300]}")
        print(msg); b.tg(msg); sys.exit(0)
    if a.check:
        b = Bot(a.env)
        try:
            ip = requests.get("https://api.ipify.org", timeout=15).text.strip()
        except Exception as e:
            ip = f"? ({e})"
        try:
            b.login(); cash = b.broker_cash(); lg = "OK"
        except Exception as e:
            cash = None; lg = f"FAIL: {str(e)[:150]}"
        msg = (f"🔎 MONGRE CHECK | mode {b.mode} | Angel login {lg} | free cash Rs {cash if cash is not None else '?'}\n"
               f"Is phone/PC ka IP: {ip}  (Angel me registered IP yahi hona chahiye)\n"
               f"SL {SL_PCT * 100:.0f}% | entry close se max {MAX_CHASE:.0f} pt | fund cap Rs {b.cap_limit:,.0f}")
        print(msg); b.tg(msg)
        sys.exit(0)
    try:
        while True:
            b = Bot(a.env)
            b.run()
            if ON_GITHUB:
                break
            time.sleep(60)           # PC: agle din ke liye fir se
        # din khatam hone ke baad bhi budget bacha ho to agle din tak ruko
        pass   # din khatam: job band, agla GitHub job agle din ka intezaar karega
    except KeyboardInterrupt:
        log("Ctrl+C — band. Khule trade app se dekh lijiye.")
