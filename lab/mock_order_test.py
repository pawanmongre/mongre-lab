"""Ek nakli (PAPER) din chala kar Telegram par poora order flow dikhata hai.
Angel ko koi order nahi jata — candles/LTP nakli hain. Sirf Telegram ke liye."""
import sys, os, json, tempfile
from datetime import timedelta
HERE = os.path.dirname(os.path.abspath(__file__)); sys.path.insert(0, HERE)
import live_trader as M
TMP = tempfile.mkdtemp()
M.HERE = TMP; M.STATE_FILE = os.path.join(TMP, "st.json"); M.LOG_FILE = os.path.join(TMP, "lg.txt")
real = M.now()
clock = {"t": real.replace(hour=10, minute=5, second=45, microsecond=0)}
M.now = lambda: clock["t"]
c_t = clock["t"].replace(second=0) - timedelta(minutes=5)
exp = (clock["t"] + timedelta(days=5)).strftime("%d%b%Y").upper()
def opt(tok, name, k, cp, lot, seg):
    return {"token": tok, "symbol": f"{name}{exp[:5]}{exp[-2:]}{k}{cp}", "name": name, "expiry": exp,
            "strike": f"{k*100}.000000", "lotsize": str(lot), "instrumenttype": "OPTIDX", "exch_seg": seg}
scrip = [opt("111", "NIFTY", 25600, "CE", 65, "NFO"), opt("222", "NIFTY", 25500, "PE", 65, "NFO"),
         opt("333", "SENSEX", 84000, "PE", 20, "BFO"), opt("444", "NIFTY", 25450, "PE", 65, "NFO")]
json.dump(scrip, open(os.path.join(TMP, f"scrip_{clock['t']:%Y-%m-%d}.json"), "w"))
LTP = {"111": 86.0, "222": 147.0, "333": 150.0, "444": 151.0, "99926000": 25620, "99919000": 84010}
ROWS = {"111": (84.5, 86.0), "222": (144.0, 147.0), "333": (144.0, 150.0), "444": (143.0, 151.0)}
class SC:
    def getMarketData(self, mode, d):
        return {"data": {"fetched": [{"symbolToken": t, "ltp": LTP[t]} for v in d.values() for t in v if t in LTP]}}
    def getCandleData(self, p):
        a, b = ROWS[p["symboltoken"]]; pv = c_t - timedelta(minutes=5)
        return {"status": True, "data": [[pv.strftime("%Y-%m-%dT%H:%M:00+05:30"), a - 2, a + 1, a - 3, a, 0],
                                         [c_t.strftime("%Y-%m-%dT%H:%M:00+05:30"), a, b + 1, a - 1, b, 0]]}
    def rmsLimit(self): return {"data": {"availablecash": "0"}}
b = M.Bot.__new__(M.Bot)
b.mode = "PAPER"; b.proxy = ""; b.cap_limit = 50000.0; b.sc = SC()
b.tg_tok, b.tg_chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
_tg = b.tg
b.tg = lambda t: _tg("🧪 TEST (nakli data, koi asli order nahi)\n" + t)
b.day = clock["t"].strftime("%Y-%m-%d"); b.st = b.load_state(); b.st["cap"] = 50000.0
b.chain = {}; b.chain_at = 0; b.last_candle_check = None
M.time.sleep = lambda s: None
b.tg(f"▶ MONGRE LEVEL [PAPER] shuru | aaj ka fund Rs 50,000.00\nNiyam: har level pehle 2 lot, fund kam to 1 lot | SL 18% | target ke baad 1pt trail | 15:20 sab band")
b.check_signals()
def walk(tok, pxs):
    for px in pxs:
        clock["t"] += timedelta(minutes=1); LTP[tok] = px; b.manage()
walk("111", [90, 95.2, 97.5, 96.4])          # target ke baad trail exit
walk("222", [125, 110.0])                     # SL hit
walk("333", [160, 166, 171.5, 170.4])        # target + trail
clock["t"] = clock["t"].replace(hour=15, minute=20, second=5); LTP["444"] = 156.0
b.square_off()
c = b.st["closed"]
b.tg(f"🏁 [PAPER] DIN KHATAM | trade {len(c)} | jeet {sum(1 for x in c if x['net'] > 0)} | haar {sum(1 for x in c if x['net'] <= 0)} | NET Rs {b.st['realized']:,.2f} (charges shamil)")
import level_tracker as L
os.makedirs(L.OUT if hasattr(L, "OUT") else os.path.join(os.path.dirname(HERE), "lvl"), exist_ok=True)
L.ROOT = TMP; os.makedirs(os.path.join(TMP, "live"), exist_ok=True)
json.dump(b.st, open(os.path.join(TMP, "live", "mongre_level_state.json"), "w"))
L.trade_report()
print("ok", len(c), round(b.st["realized"], 2))
