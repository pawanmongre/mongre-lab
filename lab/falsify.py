# -*- coding: utf-8 -*-
"""
AGENT  PARASHURAM  —  har logic ko galat sabit karne ki koshish (bina AI, sirf numbers).

Ek logic tabhi bachta hai jab cost kaat kar PROFIT de:
  * har quarter (3 mahine) me
  * har weekday me (expiry din isi me aate hain)
  * trend-up / trend-down / sideways — teeno tarah ke dino me
  * kam / beech / zyada volatility — teeno tarah ke dino me
  * DUGNI trading cost par bhi
  * apne har parameter ko +-20% badalne par bhi (curve-fit nahi hona chahiye)
Kisi bhi hisse me 5 se kam trade = "saabit nahi hua" = FAIL.
"""
import copy, re

import numpy as np
import pandas as pd

import strategy_lab as lab

MIN_SLICE_TRADES = 5
TREND_PCT = 0.30          # din ka close/open +-0.30% se zyada = trend din


def _day_regimes(df):
    g = df.groupby("day").agg(o=("open", "first"), c=("close", "last"), h=("high", "max"), l=("low", "min"))
    ret = (g["c"] / g["o"] - 1) * 100
    rng = (g["h"] - g["l"]) / g["o"] * 100
    trend = np.where(ret > TREND_PCT, "UP", np.where(ret < -TREND_PCT, "DOWN", "SIDEWAYS"))
    cuts = rng.quantile([1 / 3, 2 / 3]).tolist()
    vol = np.where(rng <= cuts[0], "LOWVOL", np.where(rng <= cuts[1], "MIDVOL", "HIGHVOL"))
    return {str(d): (t, v) for d, t, v in zip(g.index, trend, vol)}


def _variants(spec):
    """Ek-ek parameter ko +-20% (thresholds +-5%) badal kar padosi logic."""
    out = []

    def bump_feat(f, k):
        m = re.fullmatch(r"([a-z]+)_(\d+)", str(f))
        if not m:
            return None
        n = int(m.group(2))
        nn = max(2, int(round(n * k)))
        return None if nn == n else f"{m.group(1)}_{nn}"

    for side in ("long_entry", "short_entry"):
        for i, cond in enumerate(spec.get(side) or []):
            for j in (0, 2):
                v = cond[j]
                for k in (0.8, 1.2):
                    nv = None
                    if isinstance(v, (int, float)) and not isinstance(v, bool):
                        if j == 2 and v != 0 and not (isinstance(cond[0], str) and cond[0] == "hhmm"):
                            nv = round(v * (0.95 if k < 1 else 1.05), 4)
                    else:
                        nv = bump_feat(v, k)
                    if nv is not None:
                        s = copy.deepcopy(spec)
                        s[side][i][j] = nv
                        out.append(s)
    for key in ("sl_atr", "tp_atr"):
        for k in (0.8, 1.2):
            s = copy.deepcopy(spec)
            s[key] = round(float(spec.get(key, 1.5 if key == "sl_atr" else 3.0)) * k, 3)
            out.append(s)
    # max 10 padosi, deterministic
    seen, res = set(), []
    for s in out:
        h = lab.spec_hash(s)
        if h not in seen:
            seen.add(h)
            res.append(s)
    return res[:10]


def attack(df, spec, use_neighbors=True):
    """returns dict: passed, total, failed(list), detail(dict), trades, net"""
    base_cost = lab.COST_POINTS_PER_TRADE
    trades, m = lab.backtest(df, spec)
    checks = {}
    reg = _day_regimes(df)
    t = pd.DataFrame(trades) if trades else pd.DataFrame(columns=["day", "pts"])
    if len(t):
        t["q"] = pd.PeriodIndex(pd.to_datetime(t["day"]), freq="Q").astype(str)
        t["wd"] = pd.to_datetime(t["day"]).dt.day_name().str[:3].str.upper()
        t["trend"] = t["day"].map(lambda d: reg.get(d, ("?", "?"))[0])
        t["vol"] = t["day"].map(lambda d: reg.get(d, ("?", "?"))[1])
    all_q = sorted(pd.PeriodIndex(pd.to_datetime(sorted(df["day"].astype(str).unique())), freq="Q").astype(str).unique())
    groups = {"q": all_q, "wd": ["MON", "TUE", "WED", "THU", "FRI"],
              "trend": ["UP", "DOWN", "SIDEWAYS"], "vol": ["LOWVOL", "MIDVOL", "HIGHVOL"]}
    for col, vals in groups.items():
        for v in vals:
            sub = t[t[col] == v] if len(t) else t
            n, net = int(len(sub)), round(float(sub["pts"].sum()) if len(sub) else 0.0, 2)
            checks[f"{v}"] = (n >= MIN_SLICE_TRADES and net > 0, n, net)
    # dugni cost
    lab.COST_POINTS_PER_TRADE = base_cost * 2
    try:
        _, m2 = lab.backtest(df, spec)
    finally:
        lab.COST_POINTS_PER_TRADE = base_cost
    checks["COSTx2"] = (m2["n"] > 0 and m2["net"] > 0, m2["n"], m2["net"])
    # padosi parameters
    if use_neighbors:
        for k, s in enumerate(_variants(spec)):
            _, mv = lab.backtest(df, s)
            checks[f"NB{k + 1}"] = (mv["n"] > 0 and mv["net"] > 0, mv["n"], mv["net"])
    failed = [k for k, (ok, _, _) in checks.items() if not ok]
    return {"passed": len(checks) - len(failed), "total": len(checks), "failed": failed,
            "detail": {k: [n, net] for k, (_, n, net) in checks.items()}, "n": m["n"], "net": m["net"]}
