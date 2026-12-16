# -*- coding: utf-8 -*-
"""
Gehra adhyayan: SL x TRAIL x FILTER ke saare combination, chalu contracts ke poore available itihaas par.
Walk-forward: pehle 60% din par sabse achha chuna, baaki 40% (anjaan) din par jaancha.
"""
import itertools, os, sys, time
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import level_tracker as L
import instruments

LOT = {"NIFTY": 65, "SENSEX": 20}
CHG = 74.0
RUNGS = sorted({x for p in L.LEVELS for x in p})

STOPS = {   # naam: (mode, param)
    "S0 koi SL nahi": ("none", None),
    "S1 trigger ke neeche close": ("close_trig", None),
    "S2 fixed Rs300/lot (touch)": ("fixed_rs", 300),
    "S3 fixed Rs500/lot (touch)": ("fixed_rs", 500),
    "S4 trigger close + Rs500 hard": ("trig_hard", 500),
    "S5 trigger close + 6 candle time-stop": ("trig_time", 6),
}
TRAILS = {
    "T0 target par exit": "target",
    "T1 target ke baad 2pt trail": "pts2",
    "T2 ladder trail (agla rung, close)": "ladder",
    "T3 pichhli candle low trail": "prevlow",
    "T4 aadhe raste par breakeven + ladder": "be_ladder",
}
FILTERS = ["RR", "EXP", "CONC"]   # RR: bacha raasta >=50% ; EXP: expiry din/pichhla din nahi ; CONC: ek market me max 3 khule


def sim(cs, i0, trig, tgt, qty, stop, trail):
    mode, par = stop
    entry = cs[i0]["c"]
    hard = entry - par / qty if mode in ("fixed_rs", "trig_hard") else (entry * (1 - par) if mode == "pct" else None)
    hit, peak, be = False, None, False
    for j in range(i0 + 1, len(cs)):
        k = cs[j]
        # hard stop (touch)
        if hard is not None and k["l"] <= hard and not hit:
            return hard, j
        if be and not hit and k["l"] <= entry + 1:
            return entry + 1, j
        if hit:
            if trail.startswith("pts"):
                tn = float(trail[3:])
                ts = max(tgt - tn, peak - tn)
                if k["l"] <= ts:
                    return ts, j
                peak = max(peak, k["h"])
            elif trail in ("ladder", "be_ladder"):
                ts = max(r for r in RUNGS if r < max(peak, tgt)) if any(r < max(peak, tgt) for r in RUNGS) else tgt - 2
                if k["c"] < ts:
                    return k["c"], j
                peak = max(peak, k["h"])
            elif trail == "prevlow":
                if k["c"] < cs[j - 1]["l"]:
                    return k["c"], j
            continue
        if k["h"] >= tgt:
            if trail == "target":
                return float(tgt), j
            hit, peak = True, k["h"]
            continue
        if trail == "be_ladder" and k["h"] >= entry + (tgt - entry) / 2:
            be = True
        if mode in ("close_trig", "trig_hard", "trig_time") and k["c"] < trig:
            return k["c"], j
        if mode == "trig_time" and j - i0 >= par:
            return k["c"], j
    return cs[-1]["c"], len(cs) - 1


def collect():
    c = instruments.load()
    n = L.now()
    trades = []
    for m in L.MARKETS:
        spot = None
        for a in range(4):
            try:
                spot, _, _ = L.chain(m); break
            except Exception as ex:
                print("chain retry", ex); time.sleep(5); L.fetch_angel._SESSION["sc"] = None
        if spot is None:
            ex_, tk = instruments.index_token(m)
            ic = L.candles_today(tk, ex_, n - timedelta(days=5), n)
            spot = ic[-1]["c"]
        opts = [o for o in c["options"] if o["n"] == m]
        today = n.date()
        exps = sorted({datetime.strptime(o["e"], "%d%b%Y").date() for o in opts if datetime.strptime(o["e"], "%d%b%Y").date() >= today})[:2]
        for e in exps:
            ch = [o for o in opts if datetime.strptime(o["e"], "%d%b%Y").date() == e]
            ks = sorted({o["k"] for o in ch})
            atm = min(ks, key=lambda k: abs(k - spot)); i = ks.index(atm)
            keep = set(ks[max(0, i - 15): i + 16])
            for o in [x for x in ch if x["k"] in keep]:
                cs = L.candles_today(o["t"], o["x"], n - timedelta(days=60), n)
                time.sleep(0.5)
                byday = {}
                for k in cs:
                    byday.setdefault(k["t"][:10], []).append(k)
                for d, lst in byday.items():
                    if len(lst) < 10:
                        continue
                    dte = (e - datetime.strptime(d, "%Y-%m-%d").date()).days
                    for s in L.signals_for_day(lst, final=True):
                        if s["outcome"] == "JUMP":
                            continue
                        i0 = [x["t"] for x in lst].index(s["entry_t"])
                        trades.append({"m": m, "d": d, "t": s["entry_t"], "trig": s["trig"], "tgt": s["tgt"],
                                       "entry": s["entry"], "i0": i0, "cs": lst, "dte": dte, "q": LOT[m]})
        print(m, "trades so far", len(trades))
    return trades


def evaluate(trades, stop, trail, flt):
    rows = []
    for t in trades:
        if "RR" in flt and (t["tgt"] - t["entry"]) < 0.5 * (t["tgt"] - t["trig"]):
            continue
        if "EXP" in flt and t["dte"] <= 1:
            continue
        px, j = sim(t["cs"], t["i0"], t["trig"], t["tgt"], t["q"], stop, trail)
        rows.append({"m": t["m"], "d": t["d"], "tin": t["t"], "tout": t["cs"][j]["t"], "net": (px - t["entry"]) * t["q"] - CHG})
    df = pd.DataFrame(rows)
    if len(df) and "CONC" in flt:
        keep, openl = [], {}
        for r in df.sort_values("tin").itertuples():
            ol = [x for x in openl.get(r.m, []) if x > r.tin]
            if len(ol) >= 3:
                openl[r.m] = ol; continue
            ol.append(r.tout); openl[r.m] = ol; keep.append(r.Index)
        df = df.loc[keep]
    return df


def summarize(df, days):
    x = df[df["d"].isin(days)] if len(df) else df
    if not len(x):
        return dict(n=0, net=0.0, posd="0/0", worst=0.0, maxl=0.0, dd=0.0, wr=0.0)
    byd = x.groupby("d")["net"].sum()
    eq = x.sort_values("tin")["net"].cumsum()
    return dict(n=len(x), net=round(x["net"].sum(), 2), posd=f"{int((byd > 0).sum())}/{len(byd)}", worst=round(byd.min(), 2),
                maxl=round(x["net"].min(), 2), dd=round(float((eq.cummax() - eq).max()), 2), wr=round(100 * (x["net"] > 0).mean(), 1))


def main():
    tr = collect()
    days = sorted({t["d"] for t in tr})
    cut = max(1, int(len(days) * 0.6))
    learn, test = days[:cut], days[cut:]
    print(f"TRADES {len(tr)} | DAYS {len(days)} ({days[0]} -> {days[-1]}) | learn {len(learn)} test {len(test)}")
    res = []
    fsets = [()] + [tuple(c) for r in range(1, 4) for c in itertools.combinations(FILTERS, r)]
    for (sn, sv), (tn, tv), fl in itertools.product(STOPS.items(), TRAILS.items(), fsets):
        df = evaluate(tr, sv, tv, fl)
        a, b, al = summarize(df, learn), summarize(df, test), summarize(df, days)
        res.append([sn, tn, "+".join(fl) or "-", a, b, al])
    res.sort(key=lambda r: -r[3]["net"])
    base = [r for r in res if r[0].startswith("S0") and r[1].startswith("T0") and r[2] == "-"][0]
    def out(tag, r):
        a, b, al = r[3], r[4], r[5]
        print(f"{tag}|{r[0]}|{r[1]}|{r[2]}|L {a['n']} {a['net']} {a['posd']}|T {b['n']} {b['net']} {b['posd']} worstday {b['worst']}|"
              f"ALL n{al['n']} net {al['net']} win% {al['wr']} posdays {al['posd']} worstday {al['worst']} maxloss {al['maxl']} DD {al['dd']}")
    out("BASE", base)
    for r in res[:15]:
        out("TOP", r)
    # sabse sthir: test me bhi positive, sabse kam DD
    stable = [r for r in res if r[3]["net"] > 0 and r[4]["net"] > 0]
    stable.sort(key=lambda r: (-(r[5]["net"] / (r[5]["dd"] + 1))))
    for r in stable[:10]:
        out("STABLE", r)
    print("COUNT combos", len(res), "both-positive", len(stable))


if __name__ == "__main__":
    main()
