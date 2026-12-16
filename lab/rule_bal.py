# -*- coding: utf-8 -*-
"""Roz fund wahi (50k / 100k). Din ke andar: ghata hua paisa hi use; munafe wala extra paisa use nahi.
Pehle aaya signal pehle; fund kam to chhodo. 25% premium SL (touch) + target ke baad N pt trail.
Charge Rs37 buy + Rs37 sell, fund me se."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import rule_lab2 as R

MAPS = {"A (85-120=1 lot, 130-165=2 lot)": {85: 1, 95: 1, 110: 1, 130: 2, 145: 2},
        "B (85-120=2 lot, 130-165=1 lot)": {85: 2, 95: 2, 110: 2, 130: 1, 145: 1}}
TRAILS = [1, 2, 3, 5, 7]
tr = [t for t in R.collect() if t["trig"] in (85, 95, 110, 130, 145)]
days = sorted({t["d"] for t in tr})
print("SIGNALS", len(tr), "DAYS", len(days), days[0], days[-1])
cache = {}
for tn in TRAILS:
    rows = []
    for t in tr:
        px, j = R.sim(t["cs"], t["i0"], t["trig"], t["tgt"], t["q"], ("pct", 0.25), f"pts{tn}")
        rows.append(dict(m=t["m"], d=t["d"], tin=t["t"], tout=t["cs"][j]["t"], e=t["cs"][t["i0"]]["c"], px=px, q=t["q"], lv=t["trig"]))
    cache[tn] = pd.DataFrame(rows).sort_values(["tin", "m", "e"]).reset_index(drop=True)

for mname, lots in MAPS.items():
    for tn in TRAILS:
        B = cache[tn].copy(); B["qq"] = B.q * B.lv.map(lots)
        for cap in (50000, 100000):
            tot = 0.0; T = S = W = L = 0; chg = 0.0; worst = best = None; dd = peak = cum = 0.0; maxlock = 0.0; low_any = cap
            for d in days:
                g = B[B.d == d]
                cash, openp, pnl, taken, skip, w, l = float(cap), [], 0.0, 0, 0, 0, 0
                low = cash
                for r in g.itertuples():
                    still = []
                    for o in openp:
                        if o["tout"] <= r.tin: cash += o["px"] * o["qq"] - 37
                        else: still.append(o)
                    openp = still
                    locked = sum(o["cost"] for o in openp)
                    usable = min(cash, cap - locked)
                    need = r.e * r.qq + 37
                    if usable >= need:
                        cash -= need; taken += 1
                        openp.append({"tout": r.tout, "px": r.px, "qq": r.qq, "cost": need})
                        n = (r.px - r.e) * r.qq - 74; pnl += n; w += n > 0; l += n <= 0
                        maxlock = max(maxlock, locked + need); low = min(low, cash)
                    else:
                        skip += 1
                for o in openp: cash += o["px"] * o["qq"] - 37
                dayp = cash - cap
                tot += dayp; T += taken; S += skip; W += w; L += l; chg += 74 * taken
                cum += dayp; peak = max(peak, cum); dd = max(dd, peak - cum); low_any = min(low_any, low)
                worst = dayp if worst is None else min(worst, dayp); best = dayp if best is None else max(best, dayp)
                print(f"DAY|{mname[0]}|{tn}|{cap}|{d}|{cap}|{cash:.2f}|{dayp:.2f}|{74 * taken:.2f}|{taken}|{skip}|{w}|{l}|{low:.2f}")
            print(f"SUM|{mname}|trail {tn}|{cap}|liye {T}|chhode {S}|win {W}|loss {L}|charges {chg:.2f}|NET {tot:.2f}|perday {tot / len(days):.2f}|"
                  f"bestday {best:.2f}|worstday {worst:.2f}|DD {dd:.2f}|max laga {maxlock:.2f}|sabse kam free cash {low_any:.2f}")
