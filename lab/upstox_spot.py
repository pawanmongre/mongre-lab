# -*- coding: utf-8 -*-
"""Upstox se NIFTY 50 + SENSEX spot 1-minute history (V3, Jan 2022 se; 1 request = 1 mahina).
Ye API bina login ke chalti hai. Output: archive/upstox_spot_1m.csv.gz  (m,t,o,h,l,c)"""
import csv, gzip, json, os, sys, time, urllib.request, urllib.parse, urllib.error
from datetime import date, timedelta

OUT = sys.argv[1] if len(sys.argv) > 1 else "arch/archive"
KEYS = {"NIFTY": "NSE_INDEX|Nifty 50", "SENSEX": "BSE_INDEX|SENSEX"}
START = date(2022, 1, 1)
END = date.today()
TOKEN = os.getenv("UPSTOX_ANALYTICS_TOKEN") or ""


def get(url):
    h = {"Accept": "application/json", "User-Agent": "Mozilla/5.0 (X11; Linux x86_64) mongre-lab/1.0"}
    if TOKEN:
        h["Authorization"] = "Bearer " + TOKEN
    for a in range(6):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30) as r:
                return json.loads(r.read().decode())
        except urllib.error.HTTPError as e:
            print("retry", a, e.code, e.read().decode()[:120], flush=True)
            if e.code in (401, 403): return None
            time.sleep(3 * (a + 1))
        except Exception as e:
            print("retry", a, str(e)[:80], flush=True); time.sleep(3 * (a + 1))
    return None


rows = []
for m, key in KEYS.items():
    k = urllib.parse.quote(key, safe="")
    cur = START; n0 = len(rows)
    while cur <= END:
        nxt = min(date(cur.year + (cur.month == 12), cur.month % 12 + 1, 1) - timedelta(days=1), END)
        url = f"https://api.upstox.com/v3/historical-candle/{k}/minutes/1/{nxt}/{cur}"
        j = get(url)
        c = ((j or {}).get("data") or {}).get("candles") or []
        for x in c:
            t = x[0][:16].replace("T", " ")
            if "09:15" <= t[11:] <= "15:29":
                rows.append([m, t, x[1], x[2], x[3], x[4]])
        if not c:
            print("khali", m, cur, (j or {}).get("status"), str((j or {}).get("errors", ""))[:120], flush=True)
        cur = nxt + timedelta(days=1); time.sleep(0.25)
    print(m, "rows", len(rows) - n0, flush=True)
rows.sort(key=lambda r: (r[0], r[1]))
os.makedirs(OUT, exist_ok=True)
with gzip.open(os.path.join(OUT, "upstox_spot_1m.csv.gz"), "wt", newline="") as f:
    w = csv.writer(f); w.writerow(["m", "t", "o", "h", "l", "c"]); w.writerows(rows)
days = {(r[0], r[1][:10]) for r in rows}
print("DONE rows", len(rows), "din NIFTY", sum(1 for d in days if d[0] == "NIFTY"), "SENSEX", sum(1 for d in days if d[0] == "SENSEX"),
      rows[0][1] if rows else "", "->", rows[-1][1] if rows else "")
