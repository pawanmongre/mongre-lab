# -*- coding: utf-8 -*-
"""Aaj ke level signals par alag-alag exit/SL niyam chala kar tulna (1 lot, Rs 74/trade)."""
import os, sys, time
from datetime import timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import level_tracker as L
import instruments

LOT = {"NIFTY": 65, "SENSEX": 20}
CHG = 74.0
TRAIL = 2.0


def ema(v, n):
    k, out, e = 2 / (n + 1), [], None
    for x in v:
        e = x if e is None else e + k * (x - e)
        out.append(e)
    return out


def sim(cs, i0, trig, tgt, rule, ext):
    """cs: candles, i0: entry index. returns (exit_px, exit_idx, reason)."""
    entry = cs[i0]["c"]
    elow = cs[i0]["l"]
    stop = None
    if rule == "SL1to1":
        stop = entry - (tgt - trig)
    hit = False
    peak = None
    be = False
    for j in range(i0 + 1, len(cs)):
        k = cs[j]
        # --- stops (pehle stop, phir target: conservative)
        if rule == "TIME5" and j == i0 + 1 and k["c"] <= entry and not (k["h"] >= tgt):
            return k["c"], j, "5min"
        if rule == "TIME5" and be and k["l"] <= entry:
            return entry, j, "BE"
        if stop is not None and k["l"] <= stop and not hit:
            return stop, j, "SL"
        if hit and ext == "TRAIL":
            tstop = max(tgt - TRAIL, peak - TRAIL)
            if k["l"] <= tstop:
                return tstop, j, "TRAIL"
        if not hit and k["h"] >= tgt:
            if ext == "NONE":
                return float(tgt), j, "TGT"
            hit = True
            peak = k["h"]
            continue
        if hit:
            peak = max(peak, k["h"])
            continue
        if rule == "TRIG" and k["c"] < trig:
            return k["c"], j, "SLclose"
        if rule == "ELOW" and k["c"] < elow:
            return k["c"], j, "SLlow"
        if rule == "TIME5" and k["h"] >= entry + 1:
            be = True
    return cs[-1]["c"], len(cs) - 1, "EOD"


def main():
    n = L.now()
    day0 = n.replace(hour=9, minute=15, second=0, microsecond=0)
    trades = []
    for m in L.MARKETS:
        spot, exp, ch = L.chain(m)
        seg = ch[0]["x"]
        ex, tok = instruments.index_token(m)
        sp = L.candles_today(tok, ex, day0, n)
        sp = [k for k in sp if k["t"][:10] == n.strftime("%Y-%m-%d")]
        e4, e9 = ema([k["c"] for k in sp], 4), ema([k["c"] for k in sp], 9)
        trend = {k["t"]: (1 if (a > b and k["c"] > b) else -1 if (a < b and k["c"] < b) else 0) for k, a, b in zip(sp, e4, e9)}
        for o in ch:
            cs = L.candles_today(o["t"], seg, day0, n)
            time.sleep(0.45)
            cs = [k for k in cs if k["t"][:10] == n.strftime("%Y-%m-%d")]
            from datetime import datetime
            cs = [k for k in cs if datetime.strptime(k["t"], "%Y-%m-%d %H:%M").replace(tzinfo=L.IST) + timedelta(minutes=5) <= n]
            if len(cs) < 2:
                continue
            for s in L.signals_for_day(cs, final=True):
                if s["outcome"] == "JUMP":
                    continue
                i0 = [k["t"] for k in cs].index(s["entry_t"])
                trades.append({"m": m, "cp": o["cp"], "k": o["k"], "lv": s["level"], "trig": s["trig"], "tgt": s["tgt"],
                               "i0": i0, "cs": cs, "t": s["entry_t"][11:16], "entry": s["entry"],
                               "trend": trend.get(s["entry_t"], 0)})
    print("TRADES", len(trades), "asof", n.strftime("%H:%M"))
    variants = [("BASE (abhi wala)", "NONE", "NONE", False), ("SL: trigger ke neeche close", "TRIG", "NONE", False),
                ("SL: entry candle low ke neeche close", "ELOW", "NONE", False), ("SL: 1:1 (target jitna neeche)", "SL1to1", "NONE", False),
                ("5-min niyam + breakeven", "TIME5", "NONE", False), ("Spot disha filter (BASE)", "NONE", "NONE", True),
                ("Disha filter + trigger SL", "TRIG", "NONE", True), ("Trigger SL + target ke baad trail 2", "TRIG", "TRAIL", False),
                ("Disha filter + trigger SL + trail 2", "TRIG", "TRAIL", True)]
    rows = []
    for name, rule, ext, filt in variants:
        nets, nets2, big = [], [], 0
        for t in trades:
            if filt and not ((t["cp"] == "CE" and t["trend"] == 1) or (t["cp"] == "PE" and t["trend"] == -1)):
                continue
            px, j, why = sim(t["cs"], t["i0"], t["trig"], t["tgt"], rule, ext)
            q = LOT[t["m"]]
            net = (px - t["entry"]) * q - CHG
            nets.append(net)
            # 2 lot: 1 lot target par + 1 lot is niyam se
            if ext == "TRAIL":
                px1, _, _ = sim(t["cs"], t["i0"], t["trig"], t["tgt"], rule, "NONE")
                nets2.append((px1 - t["entry"]) * q + (px - t["entry"]) * q - CHG * 2)
            else:
                nets2.append((px - t["entry"]) * 2 * q - CHG)
        s = pd.Series(nets) if nets else pd.Series([0.0])
        rows.append([name, len(nets), int((s > 0).sum()), int((s <= 0).sum()), round(s.sum(), 2),
                     round(s[s > 0].mean(), 2) if (s > 0).any() else 0, round(s[s <= 0].mean(), 2) if (s <= 0).any() else 0,
                     round(s.min(), 2), round(sum(nets2), 2)])
    print("RES|niyam|trades|win|loss|net1|avgwin|avgloss|maxloss|net2")
    for r in rows:
        print("RES|" + "|".join(map(str, r)))
    # loss ke trades ki pehchaan
    lo = []
    for t in trades:
        px, j, why = sim(t["cs"], t["i0"], t["trig"], t["tgt"], "NONE", "NONE")
        lo.append({"m": t["m"], "cp": t["cp"], "hr": t["t"][:2], "lv": t["lv"], "trend": t["trend"], "win": why == "TGT",
                   "net": (px - t["entry"]) * LOT[t["m"]] - CHG})
    d = pd.DataFrame(lo)
    for col in ("m", "cp", "hr", "lv", "trend"):
        g = d.groupby(col).agg(n=("net", "size"), hit=("win", "mean"), net=("net", "sum"))
        for k, r in g.iterrows():
            print(f"GRP|{col}|{k}|{int(r['n'])}|{100 * r['hit']:.1f}|{r['net']:.2f}")


if __name__ == "__main__":
    main()
