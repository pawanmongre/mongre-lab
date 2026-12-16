# -*- coding: utf-8 -*-
"""Fund ki seema ke saath: har din C rupaye se shuru; pehle aaye signal pehle; fund kam to signal chhodo.
Niyam: sirf 85+ level, 25% premium SL (touch), target ke baad 2pt trail. Charge Rs37 buy + Rs37 sell."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import rule_lab2 as R

tr = [t for t in R.collect() if t["trig"] >= 85]
days = sorted({t["d"] for t in tr}); cut = int(len(days) * 0.6)
base = []
for t in tr:
    px, j = R.sim(t["cs"], t["i0"], t["trig"], t["tgt"], t["q"], ("pct", 0.25), "pts2")
    e = t["cs"][t["i0"]]["c"]
    base.append(dict(m=t["m"], d=t["d"], tin=t["t"], tout=t["cs"][j]["t"], e=e, px=px, q=t["q"]))
B = pd.DataFrame(base).sort_values(["tin", "m", "e"]).reset_index(drop=True)
print("SIGNALS", len(B), "DAYS", len(days), days[0], days[-1])
for cap in (50000, 100000):
    for lot in (1, 2, 3):
        taken, skipped, rows, minfree, maxused = 0, 0, [], [], []
        for d, g in B.groupby("d", sort=True):
            cash, openp, used_mx, low = float(cap), [], 0.0, float(cap)
            for r in g.itertuples():
                # pehle jo trade band ho chuke (exit candle <= is entry candle) unka paisa wapas
                still = []
                for o in openp:
                    if o["tout"] <= r.tin:
                        cash += o["px"] * o["qq"] - 37
                    else:
                        still.append(o)
                openp = still
                qq = r.q * lot
                need = r.e * qq + 37
                if cash >= need:
                    cash -= need; taken += 1
                    openp.append({"tout": r.tout, "px": r.px, "qq": qq})
                    rows.append(dict(d=d, tin=r.tin, net=(r.px - r.e) * qq - 74, m=r.m))
                    used_mx = max(used_mx, cap - cash); low = min(low, cash)
                else:
                    skipped += 1
            maxused.append(used_mx)
        x = pd.DataFrame(rows)
        byd = x.groupby("d")["net"].sum().reindex(days, fill_value=0.0)
        eq = byd.cumsum()
        w, l = x[x.net > 0], x[x.net <= 0]
        print(f"CAP|{cap}|{lot}lot|signals {len(B)}|liye {taken}|chhode {skipped}|win {len(w)}|loss {len(l)}|"
              f"gross {x.net.sum() + 74 * len(x):.2f}|charges {74 * len(x):.2f}|NET {x.net.sum():.2f}|perday {x.net.sum() / len(days):.2f}|"
              f"return% {100 * x.net.sum() / cap:.1f}|avgwin {w.net.mean():.2f}|avgloss {l.net.mean():.2f}|maxloss {x.net.min():.2f}|"
              f"posdays {int((byd > 0).sum())}/{len(days)}|bestday {byd.max():.2f}|worstday {byd.min():.2f}|DD {float((eq.cummax() - eq).max()):.2f}|"
              f"learn {byd[days[:cut]].sum():.2f}|test {byd[days[cut:]].sum():.2f}|NIFTY {x[x.m=='NIFTY'].net.sum():.2f}|SENSEX {x[x.m=='SENSEX'].net.sum():.2f}|"
              f"max fund laga {max(maxused):.2f}")
