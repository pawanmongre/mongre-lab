# -*- coding: utf-8 -*-
"""Roz market band hone ke baad: aaj ke 1-minute candles (NIFTY + SENSEX options, 2 expiry, ATM +-15,
aur dono index spot) apne archive me save karo. Saath me aaj ke paper trades bhi.
Output: archive/<din>/candles_1m.csv.gz, archive/<din>/paper_trades.json, archive/<din>/meta.json
Sirf public market data — koi secret nahi likha jata.
"""
import gzip, json, os, sys, time, csv
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_angel, instruments
import level_tracker as L

OUT = sys.argv[1] if len(sys.argv) > 1 else "archive"
WIDTH = 15


def login():
    for k in range(8):
        try:
            fetch_angel._SESSION["sc"] = None
            return fetch_angel.login()
        except Exception as e:
            print("login retry", k, str(e)[:60]); time.sleep(5 + 5 * k)
    sys.exit("login fail")


def one_min(sc, tok, ex, day):
    p = {"exchange": ex, "symboltoken": str(tok), "interval": "ONE_MINUTE",
         "fromdate": f"{day} 09:15", "todate": f"{day} 15:30"}
    for a in range(6):
        try:
            r = sc.getCandleData(p)
            if r and r.get("status"):
                return r.get("data") or []
        except Exception as e:
            print("retry", str(e)[:60])
        time.sleep(2.5 * (a + 1))
    return None


def main():
    n = L.now(); day = os.getenv("ARCHIVE_DAY") or n.strftime("%Y-%m-%d")
    d0 = datetime.strptime(day, "%Y-%m-%d").date()
    sc = login()
    c = instruments.load(force=True)
    rows, meta, miss = [], {"day": day, "markets": {}}, []
    for m in L.MARKETS:
        ex, tk = instruments.index_token(m)
        spot_rows = one_min(sc, tk, ex, day) or []
        for x in spot_rows:
            rows.append([m + "-SPOT", tk, "", "", "", str(x[0])[:16].replace("T", " "), *x[1:6]])
        if not spot_rows:
            print("no spot data", m); continue
        spot = float(spot_rows[-1][4])
        opts = [o for o in c["options"] if o["n"] == m]
        exps = sorted({datetime.strptime(o["e"], "%d%b%Y").date() for o in opts
                       if datetime.strptime(o["e"], "%d%b%Y").date() >= d0})[:2]
        meta["markets"][m] = {"spot_close": spot, "expiries": [e.isoformat() for e in exps]}
        for e in exps:
            ch = [o for o in opts if datetime.strptime(o["e"], "%d%b%Y").date() == e]
            ks = sorted({o["k"] for o in ch}); atm = min(ks, key=lambda k: abs(k - spot)); i = ks.index(atm)
            keep = set(ks[max(0, i - WIDTH): i + WIDTH + 1])
            for o in sorted([x for x in ch if x["k"] in keep], key=lambda x: (x["k"], x["cp"])):
                data = one_min(sc, o["t"], o["x"], day)
                time.sleep(0.4)
                if data is None:
                    miss.append(o["s"]); continue
                for x in data:
                    rows.append([o["s"], o["t"], e.isoformat(), o["k"], o["cp"], str(x[0])[:16].replace("T", " "), *x[1:6]])
        print(m, "rows so far", len(rows), flush=True)
    if not rows:
        print("ARCHIVE koi data nahi (chhutti?)", day); return
    os.makedirs(os.path.join(OUT, day), exist_ok=True)
    with gzip.open(os.path.join(OUT, day, "candles_1m.csv.gz"), "wt", newline="") as f:
        w = csv.writer(f); w.writerow(["sym", "token", "expiry", "strike", "cp", "t", "o", "h", "l", "c", "v"]); w.writerows(rows)
    st = "live/mongre_level_state.json"
    if os.path.exists(st):
        s = json.load(open(st))
        if s.get("day") == day:
            json.dump({"day": day, "closed": s.get("closed", []), "realized": s.get("realized"),
                       "gross": s.get("gross"), "charges": s.get("charges")},
                      open(os.path.join(OUT, day, "paper_trades.json"), "w"), indent=1, default=str)
            meta["paper_trades"] = len(s.get("closed", []))
    lp = f"live/ltp_path_{day}.csv"
    if os.path.exists(lp):
        import shutil
        with open(lp, "rb") as a, gzip.open(os.path.join(OUT, day, "ltp_path.csv.gz"), "wb") as b:
            shutil.copyfileobj(a, b)
        meta["ltp_path"] = True
    meta.update({"rows": len(rows), "missing": miss, "contracts": len({r[0] for r in rows})})
    json.dump(meta, open(os.path.join(OUT, day, "meta.json"), "w"), indent=1)
    print("ARCHIVE", json.dumps(meta)[:500])


if __name__ == "__main__":
    main()
