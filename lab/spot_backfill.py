# -*- coding: utf-8 -*-
"""NIFTY + SENSEX spot ke pichhle ~29 din ke 1-minute candles -> archive/spot_1m_<din>.csv.gz"""
import csv, gzip, os, sys, time
from datetime import timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_angel, instruments
import level_tracker as L

out = sys.argv[1] if len(sys.argv) > 1 else "arch/archive"
sc = None
for k in range(8):
    try:
        fetch_angel._SESSION["sc"] = None; sc = fetch_angel.login(); break
    except Exception as e:
        print("login retry", k, str(e)[:50]); time.sleep(5 + 5 * k)
n = L.now(); rows = []
for m in L.MARKETS:
    ex, tk = instruments.index_token(m)
    for a in range(6):
        try:
            r = sc.getCandleData({"exchange": ex, "symboltoken": tk, "interval": "ONE_MINUTE",
                                  "fromdate": (n - timedelta(days=29)).strftime("%Y-%m-%d 09:15"), "todate": n.strftime("%Y-%m-%d 15:30")})
            if r and r.get("status"):
                for x in r.get("data") or []:
                    rows.append([m, str(x[0])[:16].replace("T", " "), *x[1:5]])
                break
        except Exception as e:
            print("retry", str(e)[:50])
        time.sleep(3 * (a + 1))
    print(m, "rows", len(rows), flush=True); time.sleep(1)
os.makedirs(out, exist_ok=True)
with gzip.open(os.path.join(out, f"spot_1m_{n:%Y-%m-%d}.csv.gz"), "wt", newline="") as f:
    w = csv.writer(f); w.writerow(["m", "t", "o", "h", "l", "c"]); w.writerows(rows)
print("DONE rows", len(rows))
