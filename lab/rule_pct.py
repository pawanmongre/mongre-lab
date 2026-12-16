# -*- coding: utf-8 -*-
"""25% premium SL (touch) + target ke baad 2pt trail — 1 lot aur 2 lot. Tulna: SL nahi + 2pt trail."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import rule_lab2 as R

tr = R.collect()
days = sorted({t["d"] for t in tr}); cut = int(len(days) * 0.6)
for name, stop in (("SL25", ("pct", 0.25)), ("NOSL", ("none", None))):
    rows = []
    for t in tr:
        px, j = R.sim(t["cs"], t["i0"], t["trig"], t["tgt"], t["q"], stop, "pts2")
        e = t["cs"][t["i0"]]["c"]
        g1 = (px - e) * t["q"]
        why = "SL" if stop[0] == "pct" and abs(px - e * 0.75) < 1e-9 else ("TRAIL" if px >= t["tgt"] - 2 - 1e-9 and any(t["cs"][k]["h"] >= t["tgt"] for k in range(t["i0"] + 1, j + 1)) else "EOD")
        rows.append({"m": t["m"], "d": t["d"], "tin": t["t"], "tout": t["cs"][j]["t"], "entry": e, "q": t["q"],
                     "n1": g1 - R.CHG, "n2": 2 * g1 - R.CHG, "why": why})
    df = pd.DataFrame(rows)
    for lot, col in ((1, "n1"), (2, "n2")):
        for seg, x in (("ALL", df), ("NIFTY", df[df.m == "NIFTY"]), ("SENSEX", df[df.m == "SENSEX"])):
            byd = x.groupby("d")[col].sum()
            eq = x.sort_values("tin")[col].cumsum()
            w, l = x[x[col] > 0], x[x[col] <= 0]
            lr = x[x.d.isin(days[:cut])][col].sum(); te = x[x.d.isin(days[cut:])][col].sum()
            print(f"RES|{name}|{lot}lot|{seg}|trades {len(x)}|win {len(w)}|loss {len(l)}|net {x[col].sum():.2f}|"
                  f"gross {x[col].sum() + len(x) * R.CHG:.2f}|charges {len(x) * R.CHG:.2f}|avgwin {w[col].mean():.2f}|avgloss {l[col].mean():.2f}|"
                  f"maxloss {x[col].min():.2f}|maxwin {x[col].max():.2f}|posdays {int((byd > 0).sum())}/{len(byd)}|bestday {byd.max():.2f}|worstday {byd.min():.2f}|"
                  f"DD {float((eq.cummax() - eq).max()):.2f}|learn {lr:.2f}|test {te:.2f}|perday {x[col].sum() / max(1, len(byd)):.2f}")
        if lot == 1:
            print(f"EXIT|{name}|" + " ".join(f"{k}:{v}" for k, v in df.why.value_counts().items()))
    # max fund ek saath
    ev = []
    for r in df.itertuples():
        ev.append((r.tin, r.entry * r.q)); ev.append((r.tout, -r.entry * r.q))
    cur = mx = 0.0
    for t, v in sorted(ev, key=lambda z: (z[0], z[1] < 0 and 0 or 1)):
        cur += v; mx = max(mx, cur)
    print(f"FUND|{name}|1lot max {mx:.2f}|2lot max {2 * mx:.2f}")
print("DAYS", len(days), days[0], days[-1])
