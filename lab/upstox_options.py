# -*- coding: utf-8 -*-
"""Upstox Expired Instruments (Upstox Plus) se NIFTY + SENSEX ke EXPIRE ho chuke weekly option contracts ka
1-minute data — sirf wo din jab wo contract NEAREST expiry tha (jaise live trader kharidta hai).
Strike: har din subah ke spot se ATM +-12 (live trader +-10 leta hai; thoda zyada taaki kuch chhoote nahi).
Token: UPSTOX_ANALYTICS_TOKEN (GitHub secret). Output: archive/upstox_opt/<MKT>_<expiry>.csv.gz
Pehle se bani file chhod di jaati hai (dobara chalane par wahi se aage)."""
import csv, gzip, json, os, sys, time, urllib.request, urllib.parse, urllib.error
from collections import defaultdict
from datetime import date, datetime, timedelta

OUT = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "arch/archive", "upstox_opt")
SPOT = os.path.join(sys.argv[1] if len(sys.argv) > 1 else "arch/archive", "upstox_spot_1m.csv.gz")
TOKEN = os.getenv("UPSTOX_ANALYTICS_TOKEN") or os.getenv("UPSTOX_ACCESS_TOKEN") or ""
FROM = date.fromisoformat(os.getenv("OPT_FROM", "2026-06-01"))
UNDER = {"NIFTY": ("NSE_INDEX|Nifty 50", 50), "SENSEX": ("BSE_INDEX|SENSEX", 100)}
WIDTH = int(os.getenv("OPT_WIDTH", "12"))
BUDGET_S = float(os.getenv("OPT_BUDGET_S", "6600"))
T0 = time.time()
CALLS = [0]

if not TOKEN:
    sys.exit("UPSTOX_ANALYTICS_TOKEN secret nahi mila")


def get(path, params=None):
    url = "https://api.upstox.com" + path + (("?" + urllib.parse.urlencode(params)) if params else "")
    h = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) mongre-lab/1.0", "Authorization": "Bearer " + TOKEN}
    for a in range(6):
        CALLS[0] += 1
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=40) as r:
                j = json.loads(r.read().decode())
            time.sleep(0.75)                          # 2000 / 30 min ki seema ke andar
            return j
        except urllib.error.HTTPError as e:
            body = e.read().decode()[:300]
            if e.code in (401, 403):
                sys.exit(f"token/plan ki dikkat ({e.code}): {body}")
            if e.code == 429:
                time.sleep(30 * (a + 1)); continue
            if e.code == 400:
                print("400", path[:90], body[:150], flush=True); return None
            print("retry", e.code, body[:100], flush=True)
        except Exception as e:
            print("retry", str(e)[:80], flush=True)
        time.sleep(3 * (a + 1))
    return None


# spot ka subah ka daam (ATM ke liye)
spot_open = {}
with gzip.open(SPOT, "rt") as f:
    for r in csv.DictReader(f):
        if r["t"][11:16] == "09:15":
            spot_open[(r["m"], r["t"][:10])] = float(r["o"])
trading_days = defaultdict(list)
for (m, d) in spot_open:
    trading_days[m].append(d)
for m in trading_days:
    trading_days[m].sort()

os.makedirs(OUT, exist_ok=True)
summary = []
for m, (ukey, step) in UNDER.items():
    j = get("/v2/expired-instruments/expiries", {"instrument_key": ukey})
    exps = sorted(e for e in ((j or {}).get("data") or []) if e >= FROM.isoformat())
    print(m, "expiries", len(exps), exps[:3], "...", exps[-3:], flush=True)
    allexp = sorted((j or {}).get("data") or [])
    for e in exps:
        fn = os.path.join(OUT, f"{m}_{e}.csv.gz")
        if os.path.exists(fn):
            continue
        if time.time() - T0 > BUDGET_S:
            print("samay khatam — agli baar yahin se", flush=True); break
        prev = max([x for x in allexp if x < e], default=None)
        win = [d for d in trading_days[m] if (prev is None or d > prev) and d <= e]
        if not win:
            print("spot din nahi mile", m, e, flush=True); continue
        strikes = set()
        for d in win:
            atm = round(spot_open[(m, d)] / step) * step
            strikes.update(atm + k * step for k in range(-WIDTH, WIDTH + 1))
        cj = get("/v2/expired-instruments/option/contract", {"instrument_key": ukey, "expiry_date": e})
        cons = [c for c in ((cj or {}).get("data") or []) if float(c.get("strike_price", 0)) in strikes]
        rows = []
        for c in cons:
            key = c.get("instrument_key")
            path = "/v2/expired-instruments/historical-candle/" + urllib.parse.quote(key, safe="") + f"/1minute/{e}/{win[0]}"
            hj = get(path)
            for x in ((hj or {}).get("data") or {}).get("candles") or []:
                t = x[0][:16].replace("T", " ")
                rows.append([c.get("trading_symbol"), c.get("strike_price"), c.get("instrument_type"), c.get("lot_size"),
                             t, x[1], x[2], x[3], x[4], x[5] if len(x) > 5 else "", x[6] if len(x) > 6 else ""])
        rows.sort(key=lambda r: (r[0], r[4]))
        with gzip.open(fn, "wt", newline="") as f:
            w = csv.writer(f); w.writerow(["sym", "strike", "cp", "lot", "t", "o", "h", "l", "c", "v", "oi"]); w.writerows(rows)
        summary.append((m, e, len(win), len(cons), len(rows)))
        print(f"OPT {m} {e} din {len(win)} contract {len(cons)} rows {len(rows)} | calls {CALLS[0]} | {time.time() - T0:.0f}s", flush=True)
print("DONE", len(summary), "expiry files, calls", CALLS[0])
