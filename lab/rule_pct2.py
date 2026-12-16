# -*- coding: utf-8 -*-
"""25% SL + 2pt trail: sab levels vs sirf 85 aur upar wale levels — 1, 2, 3 lot."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import rule_lab2 as R

tr = R.collect()
days = sorted({t["d"] for t in tr}); cut = int(len(days) * 0.6)
print("DAYS", len(days), days[0], days[-1], "| learn upto", days[cut - 1])
base = []
for t in tr:
    px, j = R.sim(t["cs"], t["i0"], t["trig"], t["tgt"], t["q"], ("pct", 0.25), "pts2")
    e = t["cs"][t["i0"]]["c"]
    base.append({"m": t["m"], "d": t["d"], "trig": t["trig"], "tin": t["t"], "tout": t["cs"][j]["t"], "entry": e, "q": t["q"],
                 "g1": (px - e) * t["q"], "sl": abs(px - e * 0.75) < 1e-9})
df0 = pd.DataFrame(base)
for name, x0 in (("SAB LEVEL (60 se)", df0), ("SIRF 85+ LEVEL", df0[df0.trig >= 85])):
    print(f"SET|{name}|trades {len(x0)}|NIFTY {int((x0.m=='NIFTY').sum())}|SENSEX {int((x0.m=='SENSEX').sum())}|SL hit {int(x0.sl.sum())}")
    for lot in (1, 2, 3):
        x = x0.copy(); x["net"] = x.g1 * lot - R.CHG
        byd = x.groupby("d")["net"].sum()
        eq = x.sort_values("tout")["net"].cumsum()
        peak_i = (eq.cummax() - eq).idxmax() if len(eq) else None
        w, l = x[x.net > 0], x[x.net <= 0]
        ev = []
        for r in x.itertuples():
            ev.append((r.tin, 1, r.entry * r.q * lot)); ev.append((r.tout, 0, -r.entry * r.q * lot))
        cur = mx = 0.0; mxt = ""
        for t, k, v in sorted(ev):
            cur += v
            if cur > mx: mx, mxt = cur, t
        for seg, y in (("ALL", x), ("NIFTY", x[x.m == "NIFTY"]), ("SENSEX", x[x.m == "SENSEX"])):
            if seg != "ALL":
                print(f"SEG|{name}|{lot}lot|{seg}|trades {len(y)}|net {y.net.sum():.2f}"); continue
            print(f"RES|{name}|{lot}lot|trades {len(y)}|win {len(w)}|loss {len(l)}|gross {x.g1.sum() * lot:.2f}|charges {len(x) * R.CHG:.2f}|"
                  f"NET {x.net.sum():.2f}|perday {x.net.sum() / len(byd):.2f}|avgwin {w.net.mean():.2f}|avgloss {l.net.mean():.2f}|maxloss {x.net.min():.2f}|"
                  f"posdays {int((byd > 0).sum())}/{len(byd)}|bestday {byd.max():.2f}|worstday {byd.min():.2f}|DD {float((eq.cummax() - eq).max()):.2f}|"
                  f"learn {x[x.d.isin(days[:cut])].net.sum():.2f}|test {x[x.d.isin(days[cut:])].net.sum():.2f}|maxfund {mx:.2f} at {mxt}")
