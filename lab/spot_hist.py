# -*- coding: utf-8 -*-
"""NIFTY + SENSEX spot 1-minute history (180 din, 30-din ke tukdon me) -> archive/spot_1m_hist.csv.gz"""
import csv, gzip, os, sys, time
from datetime import timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_angel, instruments
import level_tracker as L
out = sys.argv[1] if len(sys.argv) > 1 else "arch/archive"
sc = None
for k in range(10):
    try:
        fetch_angel._SESSION["sc"] = None; sc = fetch_angel.login(); break
    except Exception as e:
        print("login retry", k, str(e)[:40]); time.sleep(15 + 10 * k)
if sc is None: sys.exit("login fail")
n = L.now(); rows = []
for m in L.MARKETS:
    ex, tk = instruments.index_token(m)
    end = n
    for chunk in range(7):
        st = end - timedelta(days=29)
        for a in range(6):
            try:
                r = sc.getCandleData({"exchange": ex, "symboltoken": tk, "interval": "ONE_MINUTE",
                                      "fromdate": st.strftime("%Y-%m-%d 09:15"), "todate": end.strftime("%Y-%m-%d 15:30")})
                if r and r.get("status"):
                    for x in r.get("data") or []:
                        rows.append([m, str(x[0])[:16].replace("T", " "), *x[1:5]])
                    break
            except Exception as e:
                print("retry", str(e)[:50])
            time.sleep(3 * (a + 1))
        end = st - timedelta(days=1); time.sleep(1.5)
    print(m, "rows", len(rows), flush=True)
rows = sorted({tuple(r) for r in rows}, key=lambda r: (r[0], r[1]))
os.makedirs(out, exist_ok=True)
with gzip.open(os.path.join(out, "spot_1m_hist.csv.gz"), "wt", newline="") as f:
    w = csv.writer(f); w.writerow(["m", "t", "o", "h", "l", "c"]); w.writerows(rows)
print("DONE rows", len(rows), rows[0][1] if rows else "", "->", rows[-1][1] if rows else "")
