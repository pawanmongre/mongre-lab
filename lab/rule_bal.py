# -*- coding: utf-8 -*-
"""Chalta hua balance (bina naya paisa daale): 50k / 100k se shuru, roz ka hisaab.
Lot: 85->95, 95->103, 110->120 = 2 lot | 130->145, 145->165 = 1 lot | baaki level nahi.
25% premium SL (touch) + target ke baad 2pt trail. Charge Rs37 buy + Rs37 sell, fund me se."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import rule_lab2 as R

LOTS = {85: 2, 95: 2, 110: 2, 130: 1, 145: 1}
tr = [t for t in R.collect() if t["trig"] in LOTS]
base = []
for t in tr:
    px, j = R.sim(t["cs"], t["i0"], t["trig"], t["tgt"], t["q"], ("pct", 0.25), "pts2")
    e = t["cs"][t["i0"]]["c"]
    base.append(dict(m=t["m"], d=t["d"], tin=t["t"], tout=t["cs"][j]["t"], e=e, px=px, qq=t["q"] * LOTS[t["trig"]], lv=t["trig"]))
B = pd.DataFrame(base).sort_values(["tin", "m", "e"]).reset_index(drop=True)
days = sorted(B.d.unique())
print("SIGNALS", len(B), "DAYS", len(days), days[0], days[-1])

# bina seema: sab signal lene ke liye kitna fund
ev = []
for r in B.itertuples():
    ev.append((r.tin, 1, r.e * r.qq + 37)); ev.append((r.tout, 0, -(r.e * r.qq + 37)))
cur = mx = 0.0; mxt = ""
for t, k, v in sorted(ev):
    cur += v
    if cur > mx: mx, mxt = cur, t
allnet = ((B.px - B.e) * B.qq - 74).sum()
print(f"UNLIM|sab signal|trades {len(B)}|net {allnet:.2f}|max ek saath fund {mx:.2f} at {mxt}")

for cap in (50000, 100000):
    bal = float(cap); tot_t = tot_s = 0; low_end = bal; peak = bal; dd = 0.0
    for d in days:
        g = B[B.d == d]
        start = bal; cash = bal; openp = []; taken = skipped = w = l = 0; pnl = 0.0; low_cash = cash
        for r in g.itertuples():
            still = []
            for o in openp:
                if o["tout"] <= r.tin: cash += o["px"] * o["qq"] - 37
                else: still.append(o)
            openp = still
            need = r.e * r.qq + 37
            if cash >= need:
                cash -= need; taken += 1
                openp.append({"tout": r.tout, "px": r.px, "qq": r.qq})
                n = (r.px - r.e) * r.qq - 74; pnl += n
                w += n > 0; l += n <= 0
                low_cash = min(low_cash, cash)
            else:
                skipped += 1
        for o in openp: cash += o["px"] * o["qq"] - 37
        bal = cash; tot_t += taken; tot_s += skipped
        peak = max(peak, bal); dd = max(dd, peak - bal); low_end = min(low_end, bal)
        print(f"DAY|{cap}|{d}|{start:.2f}|{bal:.2f}|{bal - start:.2f}|{74 * taken:.2f}|{taken}|{skipped}|{w}|{l}|{low_cash:.2f}")
    print(f"SUM|{cap}|end {bal:.2f}|net {bal - cap:.2f}|liye {tot_t}|chhode {tot_s}|lowest day-end {low_end:.2f}|DD {dd:.2f}|peak {peak:.2f}")
