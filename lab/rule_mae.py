# -*- coding: utf-8 -*-
"""MAE adhyayan: 'SL nahi + target ke baad 2pt trail' wale har trade ke liye —
jeetne wale target se pehle kitna neeche gaye, aur haarne wale kab pehchaane ja sakte the."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import numpy as np, pandas as pd
import rule_lab2 as R

def walk(t):
    cs, i0, trig, tgt, q = t["cs"], t["i0"], t["trig"], t["tgt"], t["q"]
    entry = cs[i0]["c"]
    px, jx = R.sim(cs, i0, trig, tgt, q, ("none", None), "pts2")
    hit_j = next((j for j in range(i0 + 1, len(cs)) if cs[j]["h"] >= tgt), None)
    end = hit_j if hit_j is not None else len(cs) - 1
    lows = [cs[j]["l"] for j in range(i0 + 1, end + 1)] or [entry]
    mae = max(0.0, entry - min(lows))
    jm = i0 + 1 + int(np.argmin(lows)) if len(lows) else i0
    # har candle ke baad ab tak ka sabse neeche (path) — threshold kab chhua
    path = []
    lo = entry
    for j in range(i0 + 1, end + 1):
        lo = min(lo, cs[j]["l"]); path.append((j - i0, entry - lo, cs[j]["c"] < trig))
    return dict(m=t["m"], d=t["d"], entry=entry, trig=trig, tgt=tgt, q=q, win=hit_j is not None,
                n_hit=(hit_j - i0) if hit_j is not None else None, mae=mae, mae_pct=100 * mae / entry,
                mae_rs=mae * q, mae_at=jm - i0, net=(px - entry) * q - R.CHG, path=path,
                below_trig=any(b for _, _, b in path))

tr = R.collect()
rows = [walk(t) for t in tr]
df = pd.DataFrame(rows)
print(f"ALLTRADES {len(df)} win {int(df.win.sum())} loss {int((~df.win).sum())} net {df.net.sum():.2f}")
for m in ("NIFTY", "SENSEX", "ALL"):
    x = df if m == "ALL" else df[df.m == m]
    w, l = x[x.win], x[~x.win]
    q = lambda s, p: f"{np.percentile(s, p):.2f}" if len(s) else "-"
    print(f"MKT|{m}|trades {len(x)}|win {len(w)}|loss {len(l)}|win net {w.net.sum():.2f}|loss net {l.net.sum():.2f}")
    print(f"WINMAE|{m}|pts p50 {q(w.mae,50)} p75 {q(w.mae,75)} p90 {q(w.mae,90)} p95 {q(w.mae,95)} max {q(w.mae,100)}"
          f"|pct p50 {q(w.mae_pct,50)} p75 {q(w.mae_pct,75)} p90 {q(w.mae_pct,90)} p95 {q(w.mae_pct,95)}"
          f"|rs p50 {q(w.mae_rs,50)} p90 {q(w.mae_rs,90)} p95 {q(w.mae_rs,95)} max {q(w.mae_rs,100)}"
          f"|candles-to-hit p50 {q(w.n_hit,50)} p90 {q(w.n_hit,90)} | below-trig-first {100*w.below_trig.mean():.1f}%")
    print(f"LOSSMAE|{m}|pts p50 {q(l.mae,50)} p90 {q(l.mae,90)}|pct p50 {q(l.mae_pct,50)} p90 {q(l.mae_pct,90)}|rs p50 {q(l.mae_rs,50)} max {q(l.mae_rs,100)}|avg net {l.net.mean() if len(l) else 0:.2f}")
    # point of no return: % neeche
    for th in (3, 5, 8, 10, 12, 15, 20, 25, 30, 40):
        reach = x[x.mae_pct >= th]
        if len(reach):
            print(f"PNR|{m}|{th}%|reached {len(reach)}|later target {int(reach.win.sum())} ({100*reach.win.mean():.1f}%)|avg net {reach.net.mean():.2f}|sum net {reach.net.sum():.2f}")
    # samay: N candle tak target nahi aaya
    for N in (1, 2, 3, 4, 6, 8, 10, 12, 18, 24):
        still = x[(x.n_hit.isna()) | (x.n_hit > N)]
        if len(still):
            print(f"TIME|{m}|{N} candle ({N*5} min) tak target nahi|{len(still)} trade|baad me target {int(still.win.sum())} ({100*still.win.mean():.1f}%)|avg net {still.net.mean():.2f}")
    # combo: N candle + X% neeche
    for N, th in ((3, 10), (3, 15), (6, 10), (6, 15), (6, 20), (12, 10), (12, 15)):
        sel = x[[any(c <= N and d / e * 100 >= th for c, d, _ in p) for p, e in zip(x.path, x.entry)]]
        if len(sel):
            print(f"COMBO|{m}|{N} candle ke andar {th}% neeche|{len(sel)}|baad me target {100*sel.win.mean():.1f}%|avg net {sel.net.mean():.2f}")
