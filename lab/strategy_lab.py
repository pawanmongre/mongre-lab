#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MISSION: see MISSION.md
MONGRE STRATEGY LAB  (cloud edition)  —  BRAHMA (logic banata hai) + SHUKRA (kamiyan dhundta hai)
Indian market only: NIFTY 50 + SENSEX, 5-minute spot data.

Ye file GitHub Actions me run_cloud.py se chalti hai, lekin PC par bhi chal sakti hai:
  python lab/strategy_lab.py --market NIFTY --provider mock --rounds 3

SURAKSHA:
  * Ye code KABHI order place nahi karta. Sirf backtest + research.
  * Data 3 hisso me: TRAIN 50% | VALIDATION 25% | HOLDOUT 25%.
    HOLDOUT ke numbers agents ko KABHI nahi dikhaye jaate.
  * MONTHLY_BUDGET_USD paar hote hi AI calls apne aap band (us mahine ke liye).
"""

import argparse, json, os, random, re, sys, time, hashlib, traceback
from datetime import datetime, timezone, timedelta

import numpy as np
import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# ───────────────────────────── CONFIG ─────────────────────────────
# round-trip cost (brokerage + slippage + charges) INDEX POINTS me — apne hisaab se .env/secret se badlo
COST_POINTS = {"NIFTY": float(os.getenv("COST_PTS_NIFTY", "1.5")), "SENSEX": float(os.getenv("COST_PTS_SENSEX", "5.0"))}
COST_POINTS_PER_TRADE = COST_POINTS["NIFTY"]
MIN_TRADES_TRAIN      = 30      # isse kam trades = statistically bekaar
HISTORY_FOR_AGENTS    = 12      # pichhle kitne rounds agents ko yaad dilaye

# ───────────────────────────── DATA ─────────────────────────────
def load_data(path):
    df = pd.read_csv(path)
    df.columns = [c.strip().lower() for c in df.columns]
    tcol = next((c for c in ("datetime", "date", "timestamp", "time") if c in df.columns), None)
    if tcol is None:
        sys.exit("CSV me datetime column chahiye")
    df["dt"] = pd.to_datetime(df[tcol])
    if getattr(df["dt"].dt, "tz", None) is not None:
        df["dt"] = df["dt"].dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    for c in ("open", "high", "low", "close"):
        df[c] = pd.to_numeric(df[c], errors="coerce")
    if "volume" not in df.columns:
        df["volume"] = 0.0
    df = df.dropna(subset=["open", "high", "low", "close"]).sort_values("dt").reset_index(drop=True)
    df["day"] = df["dt"].dt.date
    df["hhmm"] = df["dt"].dt.hour * 100 + df["dt"].dt.minute
    return df[["dt", "day", "hhmm", "open", "high", "low", "close", "volume"]]


def split_by_days(df, fixed=None):
    """Pehli baar 50/25/25 se TRAIN/VAL/HOLDOUT ki taarikh tay hoti hai aur phir HAMESHA wahi rehti hai
    (fixed dict state me save hota hai). Holdout ke baad aane wala naya data lab ko nahi milta — wo KUBER
    ke forward test ke liye hai. Isse holdout kabhi 'leak' nahi hota."""
    days = sorted(df["day"].unique())
    if not fixed:
        n = len(days)
        a, b = int(n * 0.50), int(n * 0.75)
        fixed = {"train_end": str(days[a - 1]), "val_end": str(days[b - 1]), "hold_end": str(days[-1])}
    ds = df["day"].astype(str)
    sets = {"train": df[ds <= fixed["train_end"]],
            "val": df[(ds > fixed["train_end"]) & (ds <= fixed["val_end"])],
            "hold": df[(ds > fixed["val_end"]) & (ds <= fixed["hold_end"])]}
    sets = {k: v.reset_index(drop=True) for k, v in sets.items()}
    ranges = {k: (str(v["day"].iloc[0]), str(v["day"].iloc[-1]), int(v["day"].nunique())) for k, v in sets.items() if len(v)}
    return sets, ranges, fixed

# ───────────────────────── FEATURE ENGINE ─────────────────────────
# Allowed feature names (agents sirf yahi use kar sakte hain):
FEATURE_HELP = """close open high low volume vwap hhmm
ema_N sma_N rsi_N atr_N  macd macd_sig macd_hist
bbup_N bblo_N  (Bollinger 2sd)   hh_N ll_N (pichhle N bars ka high/low, current bar chhod ke)
ret_N (N-bar % return)   volsma_N   dayopen  pdh pdl pdc (previous day high/low/close)
orh_N orl_N (first N bars opening-range high/low; NaN until range complete)
hhmm = time as number e.g. 1030 for 10:30 ; mins (minutes since 09:15) ; dow (0=Mon..4=Fri)
adx_N stoch_N (%K 0-100) cci_N willr_N (-100..0) supert_N (Supertrend line, mult 3) zscore_N ((close-sma)/sd)
body upwick dnwick (candle points) rangepct (bar range % of close) gap (dayopen vs pdc, %) daypos (0..1 close inside day's range so far)
htfema_N htfrsi_N (15-minute timeframe, completed bars only) dsma_N dhh_N dll_N (previous N DAYS close-SMA / high / low)
INDIA VIX: vix (level) vixret_N (N-bar % change) vixpd (previous day close)
BANKNIFTY: bnfret_N (N-bar % return) relret_N (own ret_N minus BANKNIFTY ret_N)
GLOBAL (previous day % change, known before Indian open): gspx gndx gdji gtnx gdxy gcrude ggold ginr gnikkei ghsi gbtc"""
OI_HELP = """OPTION CHAIN (hourly snapshots, as-of): pcr (put/call OI ratio) mpdist (close - max pain, points)
cewall pewall (distance in points from close to highest CE-OI / PE-OI strike) straddle (ATM CE+PE premium)"""

AUX = {}   # load_aux() bharta hai: BANKNIFTY, INDIAVIX 5m, GLOBAL prev-day returns, OI snapshots


def load_aux(data_dir):
    AUX.clear()
    for k in ("BANKNIFTY", "INDIAVIX"):
        p = os.path.join(data_dir, f"{k}_5m.csv")
        if os.path.exists(p):
            a = pd.read_csv(p, parse_dates=["datetime"]).drop_duplicates("datetime").set_index("datetime")["close"].astype(float).sort_index()
            AUX[k] = a
    gp = os.path.join(data_dir, "GLOBAL_daily.csv")
    if os.path.exists(gp):
        AUX["GLOBAL"] = pd.read_csv(gp, parse_dates=["date"]).set_index("date").sort_index()
    op = os.path.join(data_dir, "OI_snapshots.csv")
    if os.path.exists(op):
        AUX["OI"] = pd.read_csv(op, parse_dates=["time_ist"]).sort_values("time_ist")
    print("AUX:", {k: len(v) for k, v in AUX.items()})


def _aux_series(key, dts):
    a = AUX.get(key)
    if a is None:
        return pd.Series(np.nan, index=range(len(dts)))
    return pd.Series(a.reindex(pd.DatetimeIndex(dts), method="ffill").to_numpy(float))

class Features:
    def __init__(self, df):
        self.df = df
        self.cache = {}

    def get(self, name):
        if isinstance(name, (int, float)):
            return np.full(len(self.df), float(name))
        if name in self.cache:
            return self.cache[name]
        d = self.df
        c, h, l = d["close"], d["high"], d["low"]
        if name in ("macd", "macd_sig", "macd_hist"):
            mac = c.ewm(span=12, adjust=False).mean() - c.ewm(span=26, adjust=False).mean()
            sig = mac.ewm(span=9, adjust=False).mean()
            arr = {"macd": mac, "macd_sig": sig, "macd_hist": mac - sig}[name].to_numpy(float)
            self.cache[name] = arr
            return arr
        m = re.fullmatch(r"([a-z]+)(?:_(\d+))?", str(name))
        if not m:
            raise ValueError(f"unknown feature {name}")
        base, n = m.group(1), int(m.group(2)) if m.group(2) else None
        g = d.groupby("day")
        if base in ("close", "open", "high", "low", "volume", "hhmm"):
            s = d[base].astype(float)
        elif base == "ema":
            s = c.ewm(span=n, adjust=False).mean()
        elif base == "sma":
            s = c.rolling(n).mean()
        elif base == "rsi":
            dlt = c.diff()
            up = dlt.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
            dn = (-dlt.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
            s = 100 - 100 / (1 + up / dn.replace(0, np.nan))
        elif base == "atr":
            tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
            s = tr.ewm(alpha=1 / n, adjust=False).mean()
        elif base == "bbup":
            s = c.rolling(n).mean() + 2 * c.rolling(n).std()
        elif base == "bblo":
            s = c.rolling(n).mean() - 2 * c.rolling(n).std()
        elif base == "hh":
            s = h.shift(1).rolling(n).max()
        elif base == "ll":
            s = l.shift(1).rolling(n).min()
        elif base == "ret":
            s = c.pct_change(n) * 100
        elif base == "volsma":
            s = d["volume"].rolling(n).mean()
        elif base == "vwap":
            tp = (h + l + c) / 3
            v = d["volume"].replace(0, 1.0)
            s = (tp * v).groupby(d["day"]).cumsum() / v.groupby(d["day"]).cumsum()
        elif base == "dayopen":
            s = g["open"].transform("first")
        elif base in ("pdh", "pdl", "pdc"):
            daily = g.agg(H=("high", "max"), L=("low", "min"), C=("close", "last")).shift(1)
            key = {"pdh": "H", "pdl": "L", "pdc": "C"}[base]
            s = d["day"].map(daily[key])
        elif base in ("orh", "orl"):
            idx = g.cumcount()
            col = h if base == "orh" else l
            first = col.where(idx < n)
            agg = first.groupby(d["day"]).transform("max" if base == "orh" else "min")
            s = agg.where(idx >= n)          # opening range poora hone se pehle use nahi
        elif base == "mins":
            s = (d["dt"].dt.hour * 60 + d["dt"].dt.minute - 555).astype(float)
        elif base == "dow":
            s = d["dt"].dt.weekday.astype(float)
        elif base == "adx":
            up, dn = h.diff(), -l.diff()
            pdm = up.where((up > dn) & (up > 0), 0.0)
            ndm = dn.where((dn > up) & (dn > 0), 0.0)
            tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
            atrw = tr.ewm(alpha=1 / n, adjust=False).mean()
            pdi = 100 * pdm.ewm(alpha=1 / n, adjust=False).mean() / atrw
            ndi = 100 * ndm.ewm(alpha=1 / n, adjust=False).mean() / atrw
            dx = 100 * (pdi - ndi).abs() / (pdi + ndi).replace(0, np.nan)
            s = dx.ewm(alpha=1 / n, adjust=False).mean()
        elif base == "stoch":
            lo, hi = l.rolling(n).min(), h.rolling(n).max()
            s = 100 * (c - lo) / (hi - lo).replace(0, np.nan)
        elif base == "willr":
            lo, hi = l.rolling(n).min(), h.rolling(n).max()
            s = -100 * (hi - c) / (hi - lo).replace(0, np.nan)
        elif base == "cci":
            tp = (h + l + c) / 3
            ma = tp.rolling(n).mean()
            md = (tp - ma).abs().rolling(n).mean()
            s = (tp - ma) / (0.015 * md.replace(0, np.nan))
        elif base == "zscore":
            s = (c - c.rolling(n).mean()) / c.rolling(n).std().replace(0, np.nan)
        elif base == "supert":
            tr = pd.concat([h - l, (h - c.shift()).abs(), (l - c.shift()).abs()], axis=1).max(axis=1)
            at = tr.ewm(alpha=1 / n, adjust=False).mean().to_numpy(float)
            hl2 = ((h + l) / 2).to_numpy(float); cc = c.to_numpy(float)
            ub, lb = hl2 + 3 * at, hl2 - 3 * at
            st = np.full(len(cc), np.nan); fu, fl, trend = ub.copy(), lb.copy(), 1
            for i in range(1, len(cc)):
                fu[i] = ub[i] if (ub[i] < fu[i - 1] or cc[i - 1] > fu[i - 1]) else fu[i - 1]
                fl[i] = lb[i] if (lb[i] > fl[i - 1] or cc[i - 1] < fl[i - 1]) else fl[i - 1]
                if trend == 1 and cc[i] < fl[i]:
                    trend = -1
                elif trend == -1 and cc[i] > fu[i]:
                    trend = 1
                st[i] = fl[i] if trend == 1 else fu[i]
            s = pd.Series(st)
        elif base == "body":
            s = (c - d["open"]).abs()
        elif base == "upwick":
            s = h - np.maximum(c, d["open"])
        elif base == "dnwick":
            s = np.minimum(c, d["open"]) - l
        elif base == "rangepct":
            s = (h - l) / c * 100
        elif base == "gap":
            pdcv = d["day"].map(g["close"].last().shift(1))
            s = (g["open"].transform("first") / pdcv - 1) * 100
        elif base == "daypos":
            hi, lo = g["high"].cummax(), g["low"].cummin()
            s = (c - lo) / (hi - lo).replace(0, np.nan)
        elif base in ("htfema", "htfrsi"):
            mins = d["dt"].dt.hour * 60 + d["dt"].dt.minute - 555
            done = ((mins + 5) % 15 == 0)
            cl = c[done]
            if base == "htfema":
                v = cl.ewm(span=n, adjust=False).mean()
            else:
                dl = cl.diff()
                up = dl.clip(lower=0).ewm(alpha=1 / n, adjust=False).mean()
                dn = (-dl.clip(upper=0)).ewm(alpha=1 / n, adjust=False).mean()
                v = 100 - 100 / (1 + up / dn.replace(0, np.nan))
            s = pd.Series(np.nan, index=d.index); s[done] = v; s = s.ffill()
        elif base in ("dsma", "dhh", "dll"):
            daily = g.agg(H=("high", "max"), L=("low", "min"), C=("close", "last"))
            col = {"dsma": daily["C"].rolling(n).mean(), "dhh": daily["H"].rolling(n).max(),
                   "dll": daily["L"].rolling(n).min()}[base].shift(1)
            s = d["day"].map(col)
        elif base == "vix":
            s = _aux_series("INDIAVIX", d["dt"])
        elif base == "vixret":
            v = _aux_series("INDIAVIX", d["dt"]); s = v.pct_change(n) * 100
        elif base == "vixpd":
            v = _aux_series("INDIAVIX", d["dt"])
            last = v.groupby(d["day"].values).last().shift(1)
            s = pd.Series(d["day"].map(last).to_numpy(float))
        elif base in ("bnfret", "relret"):
            b = _aux_series("BANKNIFTY", d["dt"]).pct_change(n) * 100
            s = b if base == "bnfret" else pd.Series((c.pct_change(n) * 100).to_numpy(float)) - b
        elif base in ("gspx", "gndx", "gdji", "gtnx", "gdxy", "gcrude", "ggold", "ginr", "gnikkei", "ghsi", "gbtc"):
            gdf = AUX.get("GLOBAL")
            if gdf is None or base not in gdf.columns:
                s = pd.Series(np.nan, index=d.index)
            else:
                r = (gdf[base].dropna().pct_change() * 100).dropna()
                days = pd.to_datetime(pd.Series(sorted(d["day"].unique())))
                pos = r.index.searchsorted(days, side="left") - 1
                mp = {dd.date(): (float(r.iloc[i]) if i >= 0 else np.nan) for dd, i in zip(days, pos)}
                s = d["day"].map(mp).astype(float)
        elif base in ("pcr", "mpdist", "cewall", "pewall", "straddle"):
            oi = AUX.get("OI")
            mk = globals().get("CURRENT_MARKET", "NIFTY")
            if oi is None or not len(oi):
                s = pd.Series(np.nan, index=d.index)
            else:
                o = oi[oi["market"] == mk][["time_ist", "pcr_oi", "maxpain", "ce_wall", "pe_wall", "straddle"]]
                left = pd.DataFrame({"t": d["dt"] + pd.Timedelta(minutes=5), "c": c})
                mm = pd.merge_asof(left.sort_values("t"), o.rename(columns={"time_ist": "t"}).sort_values("t"),
                                   on="t", direction="backward", tolerance=pd.Timedelta(hours=2)).set_index(left.sort_values("t").index).sort_index()
                s = {"pcr": mm["pcr_oi"], "mpdist": mm["c"] - mm["maxpain"], "cewall": mm["ce_wall"] - mm["c"],
                     "pewall": mm["c"] - mm["pe_wall"], "straddle": mm["straddle"]}[base]
        else:
            raise ValueError(f"unknown feature {name}")
        arr = np.asarray(s, dtype=float)
        self.cache[name] = arr
        return arr

# ───────────────────────── BACKTESTER ─────────────────────────
def _cond(F, cond):
    lhs, op, rhs = cond
    a, b = F.get(lhs), F.get(rhs)
    if op == ">":
        return a > b
    if op == "<":
        return a < b
    pa, pb = np.roll(a, 1), np.roll(b, 1)
    pa[0] = pb[0] = np.nan
    if op == "xup":
        return (a > b) & (pa <= pb)
    if op == "xdn":
        return (a < b) & (pa >= pb)
    raise ValueError(f"bad op {op}")


def _all(F, conds, n):
    m = np.ones(n, dtype=bool)
    for cnd in conds or []:
        m &= np.nan_to_num(_cond(F, cnd), nan=0).astype(bool)
    return m


def backtest(df, spec):
    """Signal bar i ke CLOSE pe, entry bar i+1 ke OPEN pe (no look-ahead).
    SL aur TP dono ek hi candle me lagein to SL maana jaata hai (conservative)."""
    F = Features(df)
    n = len(df)
    if n < 50:
        return [], {}
    atr = F.get(f"atr_{int(spec.get('atr_len', 14))}")
    s_from, s_to = [int(x.replace(":", "")) for x in spec.get("session", ["09:20", "15:00"])]
    eod = int(spec.get("eod_exit", "15:20").replace(":", ""))
    side = spec.get("side", "both")
    L = _all(F, spec.get("long_entry"), n) if side in ("long", "both") and spec.get("long_entry") else np.zeros(n, bool)
    S = _all(F, spec.get("short_entry"), n) if side in ("short", "both") and spec.get("short_entry") else np.zeros(n, bool)
    sl_k, tp_k = float(spec.get("sl_atr", 1.5)), float(spec.get("tp_atr", 3.0))
    max_bars = int(spec.get("max_bars", 12))
    O, H, Lo, C = (df[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    hhmm, day = df["hhmm"].to_numpy(), df["day"].to_numpy()
    trades, i = [], 0
    while i < n - 1:
        t = hhmm[i]
        sig = 1 if L[i] else (-1 if S[i] else 0)
        if sig == 0 or not (s_from <= t <= s_to) or np.isnan(atr[i]) or day[i + 1] != day[i]:
            i += 1
            continue
        e = i + 1
        px = O[e]
        sl = px - sig * sl_k * atr[i]
        tp = px + sig * tp_k * atr[i]
        exit_px, reason, j = None, None, e
        while j < n:
            if day[j] != day[e] or hhmm[j] >= eod:
                exit_px, reason = (O[j], "EOD") if day[j] != day[e] else (C[j], "EOD")
                break
            hit_sl = Lo[j] <= sl if sig == 1 else H[j] >= sl
            hit_tp = H[j] >= tp if sig == 1 else Lo[j] <= tp
            if hit_sl:
                exit_px, reason = sl, "SL"; break
            if hit_tp:
                exit_px, reason = tp, "TP"; break
            if j - e + 1 >= max_bars:
                exit_px, reason = C[j], "TIME"; break
            j += 1
        if exit_px is None:
            break
        pts = sig * (exit_px - px) - COST_POINTS_PER_TRADE
        trades.append({"side": "L" if sig == 1 else "S", "hhmm": int(hhmm[e]), "pts": round(pts, 2),
                       "reason": reason, "day": str(day[e])})
        i = j + 1
    return trades, metrics(trades)


def metrics(trades):
    if not trades:
        return {"n": 0, "net": 0.0, "win": 0.0, "pf": 0.0, "exp": 0.0, "mdd": 0.0,
                "avgw": 0.0, "avgl": 0.0, "lstreak": 0}
    p = np.array([t["pts"] for t in trades])
    w, l = p[p > 0], p[p <= 0]
    eq = np.cumsum(p)
    mdd = float(np.max(np.maximum.accumulate(np.concatenate([[0], eq]))[1:] - eq)) if len(eq) else 0
    streak = best = 0
    for x in p:
        streak = streak + 1 if x <= 0 else 0
        best = max(best, streak)
    return {"n": int(len(p)), "net": round(float(p.sum()), 2), "win": round(100 * len(w) / len(p), 2),
            "pf": round(float(w.sum() / -l.sum()), 3) if l.sum() < 0 else 999.0,
            "exp": round(float(p.mean()), 3), "mdd": round(mdd, 2),
            "avgw": round(float(w.mean()), 2) if len(w) else 0.0,
            "avgl": round(float(l.mean()), 2) if len(l) else 0.0, "lstreak": int(best)}


def breakdown(trades):
    """Critic ke liye: ghante-wise, side-wise, exit-reason-wise P&L."""
    if not trades:
        return {}
    t = pd.DataFrame(trades)
    t["hr"] = t["hhmm"] // 100
    r = lambda s: {str(k): round(float(v), 1) for k, v in s.items()}
    top_day_share = 0.0
    dsum = t.groupby("day")["pts"].sum()
    if t["pts"].sum() > 0:
        top_day_share = round(float(dsum.nlargest(3).sum() / t["pts"].sum() * 100), 1)
    return {"by_hour": r(t.groupby("hr")["pts"].sum()), "by_side": r(t.groupby("side")["pts"].sum()),
            "by_exit": r(t.groupby("reason")["pts"].sum()), "top3_days_pct_of_profit": top_day_share}

# ─────────────────── RULE-BASED CRITIC (numbers kabhi jhooth nahi bolte) ───────────────────
def hard_checks(tr, va):
    f = []
    if tr["n"] < MIN_TRADES_TRAIN:
        f.append(("SAMPLE", f"train me sirf {tr['n']} trades (<{MIN_TRADES_TRAIN})", 5))
    if tr["net"] <= 0:
        f.append(("NO_EDGE", f"cost ke baad train net {tr['net']} pts", 5))
    if va["n"] and va["net"] <= 0 < tr["net"]:
        f.append(("OVERFIT", f"train +{tr['net']} lekin validation {va['net']} — out-of-sample fail", 5))
    if tr["exp"] > 0 and va["n"] and va["exp"] < tr["exp"] * 0.4:
        f.append(("DECAY", f"expectancy train {tr['exp']} -> val {va['exp']} (60%+ girawat)", 4))
    if tr["n"] and tr["exp"] < COST_POINTS_PER_TRADE * 0.5:
        f.append(("THIN_EDGE", f"per-trade edge {tr['exp']} pts — slippage badhi to khatam", 3))
    if tr["mdd"] > max(tr["net"], 1) * 0.6:
        f.append(("DRAWDOWN", f"max DD {tr['mdd']} vs net {tr['net']}", 3))
    if tr["lstreak"] >= 8:
        f.append(("STREAK", f"{tr['lstreak']} loss lagatar — psychologically/capital-wise bhaari", 2))
    return f


# ───────────────────────── LLM LAYER (token + cost har call ka record) ─────────────────────────
PRICE_IN  = float(os.getenv("LAB_PRICE_IN_PER_M", "0.10"))   # $ per 1M input tokens  (claude-haiku-5-5, prompt <=100K)
PRICE_OUT = float(os.getenv("LAB_PRICE_OUT_PER_M", "0.50"))  # $ per 1M output tokens
MONTHLY_BUDGET_USD = float(os.getenv("MONTHLY_BUDGET_USD", "2.00"))
FAMILY_CAP = int(os.getenv("FAMILY_CAP", "12"))   # ek hi "idea family" ke itne variant ke baad family band


def llm_call(provider, system, user):
    """returns (text, input_tokens, output_tokens)"""
    if provider == "anthropic":
        import anthropic
        cl = anthropic.Anthropic(api_key=os.getenv("ANTHROPIC_API_KEY"))
        r = cl.messages.create(model=os.getenv("ANTHROPIC_MODEL", "claude-haiku-5-5"), max_tokens=2500,
                               system=system, messages=[{"role": "user", "content": user}])
        txt = "".join(b.text for b in r.content if getattr(b, "type", "") == "text")
        return txt, int(r.usage.input_tokens), int(r.usage.output_tokens)
    if provider == "gemini":
        from google import genai
        cl = genai.Client(api_key=os.getenv("GEMINI_API_KEY"))
        r = cl.models.generate_content(model=os.getenv("GEMINI_MODEL", "gemini-2.5-flash"),
                                       contents=system + "\n\n" + user)
        um = getattr(r, "usage_metadata", None)
        return r.text, int(getattr(um, "prompt_token_count", 0) or 0), int(getattr(um, "candidates_token_count", 0) or 0)
    raise ValueError(provider)


def parse_json(text):
    text = text.replace("```json", "").replace("```", "")
    a, b = text.find("{"), text.rfind("}")
    if a < 0 or b < 0:
        raise ValueError("JSON nahi mila")
    return json.loads(text[a:b + 1])


def ask_json(provider, system, user):
    """AI se JSON. Toota JSON aaye to ek baar galti bata kar dobara maangta hai. returns (obj, in_tok, out_tok)"""
    txt, a, b = llm_call(provider, system, user)
    try:
        return parse_json(txt), a, b
    except Exception as e:
        print("  JSON toota, dobara maang rahe hain:", e)
        fix = (user + "\n\nYOUR PREVIOUS OUTPUT WAS INVALID JSON (" + str(e) + "). Return ONLY valid minified JSON. "
               "Escape any double quotes inside strings; keep Hindi text short; no markdown.")
        txt2, a2, b2 = llm_call(provider, system, fix)
        return parse_json(txt2), a + a2, b + b2

# ───────────────────────── NO-REPEAT: canonical spec + idea family ─────────────────────────
def canonical(spec):
    s = {"side": spec.get("side", "both")}
    for side in ("long_entry", "short_entry"):
        if s["side"] in ("both", side.split("_")[0]) and spec.get(side):
            conds = [[str(c[0]) if not isinstance(c[0], (int, float)) else round(float(c[0]), 3), str(c[1]),
                      str(c[2]) if not isinstance(c[2], (int, float)) else round(float(c[2]), 3)] for c in spec[side]]
            s[side] = sorted(conds, key=lambda c: json.dumps(c))
    for k, d in (("atr_len", 14), ("sl_atr", 1.5), ("tp_atr", 3.0), ("max_bars", 12)):
        s[k] = round(float(spec.get(k, d)), 3)
    s["session"] = list(spec.get("session", ["09:20", "15:00"]))
    s["eod_exit"] = spec.get("eod_exit", "15:20")
    return s


def family(spec):
    """Numbers hata kar idea ki 'jaati': kaunse features, kaunse operator, kaunsi side."""
    def b(x):
        return "#" if isinstance(x, (int, float)) else re.sub(r"_\d+$", "", str(x))
    parts = [spec.get("side", "both")]
    for side in ("long_entry", "short_entry"):
        c = canonical(spec).get(side)
        if c:
            parts.append(side[0].upper() + ":" + "&".join(sorted({f"{b(x[0])}{x[1]}{b(x[2])}" for x in c})))
    return "|".join(parts)


def spec_hash(spec):
    return hashlib.md5(json.dumps(canonical(spec), sort_keys=True).encode()).hexdigest()[:10]

# ───────────────────────── PROMPTS ─────────────────────────
MISSION = ("MISSION: find an intraday rule set that stays profitable after costs under EVERY market condition — "
           "every quarter, every weekday (incl. expiry days), trend-up / trend-down / sideways days, low / mid / high "
           "volatility days, at DOUBLE trading cost, and when each parameter is moved +-20%. Never repeat an idea. "
           "Keep searching until such a rule set is found.")

STYLES = [
    "TREND: momentum/trend-continuation (EMA/MACD alignment, breakouts of hh_N/ll_N, VWAP side).",
    "MEAN-REVERSION: fade stretched moves (RSI extremes, Bollinger touches, distance from VWAP) with tight time exits.",
    "LEVELS: opening range (orh_N/orl_N), previous-day pdh/pdl/pdc, dayopen reactions, time-of-day (hhmm) filters.",
    "REGIME-ADAPTIVE: combine a regime filter (vix level, adx_N, close vs dsma_N, htfema_N) with an entry trigger so the rule switches off in hostile conditions.",
    "INTERMARKET: use overnight global moves (gspx, gndx, gcrude, ginr, gdxy...), INDIA VIX and BANKNIFTY relative strength (relret_N) to decide direction or permission to trade.",
]


OI_MIN_DAYS = int(os.getenv("OI_MIN_DAYS", "60"))


def feature_help():
    oi = AUX.get("OI")
    days = oi["time_ist"].dt.date.nunique() if oi is not None and len(oi) else 0
    return FEATURE_HELP + ("\n" + OI_HELP if days >= OI_MIN_DAYS else "")


def gen_sys(market, rnd=0):
    style = STYLES[rnd % len(STYLES)]
    return f"""You are BRAHMA, an inventor of trading logic for {market} 5-minute intraday SPOT data (Indian market, IST).
{MISSION}
This round your thinking style is -> {style}
Speak ONLY compact JSON ("neuralese"), no prose outside JSON:
{{"spec":{{"side":"long|short|both","long_entry":[[lhs,op,rhs],...],"short_entry":[[lhs,op,rhs],...],
  "atr_len":14,"sl_atr":1.5,"tp_atr":3.0,"max_bars":12,"session":["09:20","15:00"],"eod_exit":"15:20"}},
 "hypothesis":"<=25 words: WHY this edge should survive every condition",
 "hi":"<=20 words Hindi summary for the human"}}
ops: > < xup xdn . lhs/rhs = feature name or number. Conditions in a list are AND-ed. Max 4 per side.
Features: {feature_help()}
Use cross-market (VIX, BANKNIFTY, GLOBAL) and higher-timeframe features as regime filters where useful.
Context you receive: "recent" = last attempts with the conditions where they FAILED; "families" = idea families already
tried with counts; "closed" = families that are exhausted (forbidden). Pick an UNTRIED family or a clear fix for the
failures. Round, common parameter values only (no curve-fitting)."""


CRIT_SYS = """You are SHUKRA, the prosecutor. Your job is to PROVE the logic wrong.
You get: the logic, its TRAIN/VALIDATION metrics (index points after costs), and PARASHURAM's attack report:
net points and trade count per quarter, weekday, trend regime (UP/DOWN/SIDEWAYS), volatility regime, at double cost,
and for +-20% parameter neighbours (NB*). A condition FAILS if net<=0 or trades<5.
Explain the root cause of the failures in market terms, name the conditions this idea can never handle, and give
BRAHMA ONE concrete next move (a fix, or abandon this family and try a specific different one).
Speak ONLY compact JSON: {"flaws":[{"t":"TYPE","d":"<=20 words","sev":1-5},...],"never":["condition",...],
 "fix":"<=30 words instruction for BRAHMA","hi":"<=25 words Hindi summary for the human"}
Never call anything safe or guaranteed."""

# ──────────────── MOCK agents (bina API ke pipeline test karne ke liye) ────────────────
def mock_gen(rnd):
    f = random.choice([5, 9, 12, 20]); s = random.choice([21, 34, 50])
    return {"spec": {"side": random.choice(["long", "short", "both"]),
                     "long_entry": [[f"ema_{f}", "xup", f"ema_{s}"], ["close", ">", "vwap"]],
                     "short_entry": [[f"ema_{f}", "xdn", f"ema_{s}"], ["close", "<", "vwap"]],
                     "atr_len": 14, "sl_atr": random.choice([1.0, 1.5, 2.0]), "tp_atr": random.choice([2.0, 3.0]),
                     "max_bars": random.choice([6, 12, 24]), "session": ["09:20", "14:45"], "eod_exit": "15:20"},
            "hypothesis": "trend continuation after EMA cross aligned with VWAP",
            "hi": f"EMA {f}/{s} cross + VWAP filter (mock {rnd})"}


def mock_crit():
    return {"flaws": [{"t": "REGIME", "d": "sideways dino me fail", "sev": 4}], "never": ["SIDEWAYS"],
            "fix": "add regime filter", "hi": "mock critic"}

# ───────────────────────── TABLE ─────────────────────────
COLUMNS = ["round", "time_ist", "market", "spec_hash", "family", "verdict",
           "attacks_passed", "attacks_total", "failed_conditions",
           "brahma_hindi", "hypothesis", "shukra_hindi", "shukra_never", "fix_for_next",
           "tr_trades", "tr_net_pts", "tr_win%", "tr_pf", "tr_exp", "tr_mdd",
           "val_trades", "val_net_pts", "val_win%", "val_pf", "val_exp", "val_mdd",
           "hold_checked", "hold_passed", "hold_total", "hold_trades", "hold_net_pts",
           "in_tokens", "out_tokens", "cost_usd", "neuralese_spec", "neuralese_attack"]
RESULTS_FILE = "hunt_results.csv"
STATE_FILE = "hunt_state.json"
VERDICT_RANK = {"DUPLICATE": -1, "CLOSED_FAMILY": -1, "REJECT": 0, "WEAK": 1, "SURVIVOR": 2, "CHAMPION": 3}


def append_row(out_csv, row):
    new = pd.DataFrame([row], columns=COLUMNS)
    new.to_csv(out_csv, mode="a", header=not os.path.exists(out_csv), index=False, encoding="utf-8-sig")


def write_xlsx(out_csv, out_xlsx):
    allr = pd.read_csv(out_csv, encoding="utf-8-sig")
    allr["_r"] = allr["verdict"].map(VERDICT_RANK).fillna(-1)
    allr["_p"] = allr["attacks_passed"] / allr["attacks_total"].replace(0, np.nan)
    lb = allr[allr["_r"] >= 1].sort_values(["_r", "_p", "val_net_pts"], ascending=False).head(50)
    fam = allr.groupby("family").agg(tries=("round", "count"), best_pass=("_p", "max"),
                                     best_verdict=("_r", "max")).sort_values("tries", ascending=False).reset_index()
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as xw:
        allr.drop(columns=["_r", "_p"]).to_excel(xw, sheet_name="ALL_ROUNDS", index=False)
        lb.drop(columns=["_r", "_p"]).to_excel(xw, sheet_name="LEADERBOARD", index=False)
        fam.to_excel(xw, sheet_name="IDEA_FAMILIES", index=False)
    return lb

# ───────────────────────── HUNT (N rounds, time budget ke andar) ─────────────────────────
def _compact(h):
    return {"spec": h["spec"], "v": h["v"], "fail": h["fail"][:12], "fix": h.get("fix")}


def run_rounds(market, data_path, outdir, provider="anthropic", rounds=1, time_budget_s=150, on_event=None):
    import falsify
    global COST_POINTS_PER_TRADE, CURRENT_MARKET
    COST_POINTS_PER_TRADE = COST_POINTS.get(market, COST_POINTS_PER_TRADE)
    CURRENT_MARKET = market
    os.makedirs(outdir, exist_ok=True)
    out_csv, state_path = os.path.join(outdir, RESULTS_FILE), os.path.join(outdir, STATE_FILE)
    t0 = time.time()
    st = json.load(open(state_path, encoding="utf-8")) if os.path.exists(state_path) else \
        {"round": 0, "history": [], "tried": [], "families": {}, "split": None, "spend": {}, "closed_streak": 0}
    df = load_data(data_path)
    parts, ranges, st["split"] = split_by_days(df, st.get("split"))
    tv = pd.concat([parts["train"], parts["val"]]).reset_index(drop=True)
    print(f"[{market}] DATA:", {k: f"{a} -> {b} ({n} din)" for k, (a, b, n) in ranges.items()})
    month = datetime.now(IST).strftime("%Y-%m")
    st.setdefault("spend", {}).setdefault(month, 0.0)
    events, done = [], 0
    while done < rounds:
        if time.time() - t0 > time_budget_s:
            print("time budget khatam — agla round agle run me"); break
        if provider != "mock" and st["spend"][month] >= MONTHLY_BUDGET_USD:
            print(f"MONTHLY_BUDGET_USD ${MONTHLY_BUDGET_USD} poora — AI call band"); break
        done += 1
        st["round"] += 1
        rnd = st["round"]
        tin = tout = 0
        try:
            fams = st["families"]
            closed = [f for f, c in fams.items() if c >= FAMILY_CAP]
            top = dict(sorted(fams.items(), key=lambda x: -x[1])[:40])
            ctx = {"market": market, "round": rnd, "recent": [_compact(h) for h in st["history"][-8:]],
                   "families": top, "closed": closed[-60:]}
            if provider == "mock":
                g = mock_gen(rnd)
            else:
                g, a, b = ask_json(provider, gen_sys(market, rnd), json.dumps(ctx, ensure_ascii=False, separators=(",", ":")))
                tin += a; tout += b
            spec = g["spec"]
            h, fam = spec_hash(spec), family(spec)
            cost = lambda: round((tin * PRICE_IN + tout * PRICE_OUT) / 1e6, 6)
            # ---- no repeat ----
            if h in st["tried"] or fams.get(fam, 0) >= FAMILY_CAP:
                v = "DUPLICATE" if h in st["tried"] else "CLOSED_FAMILY"
                st["closed_streak"] = st.get("closed_streak", 0) + 1
                st["spend"][month] = round(st["spend"][month] + cost(), 6)
                st["history"].append({"spec": spec, "v": v, "fail": ["already tried — pick a NEW family"], "fix": None})
                print(f"[{market} {rnd}] {v} {fam} — skip")
                if st["closed_streak"] in (20, 100, 500):
                    events.append(("EXHAUSTED", market, {"streak": st["closed_streak"], "families": len(fams)}))
                continue
            st["closed_streak"] = 0
            st["tried"].append(h)
            fams[fam] = fams.get(fam, 0) + 1

            # ---- core backtest ----
            _, tr = backtest(parts["train"], spec)
            _, va = backtest(parts["val"], spec)
            hard = hard_checks(tr, va)
            atk = falsify.attack(tv, spec)                       # PARASHURAM (train+val only)
            verdict = "REJECT" if any(s == 5 for _, _, s in hard) else ("WEAK" if atk["failed"] else "SURVIVOR")
            hold = {"checked": False, "passed": 0, "total": 0, "n": 0, "net": 0.0, "failed": []}
            if verdict == "SURVIVOR":                              # holdout sirf yahan, aur agents ko nahi dikhta
                ha = falsify.attack(parts["hold"], spec)
                hold = {"checked": True, "passed": ha["passed"], "total": ha["total"], "n": ha["n"],
                        "net": ha["net"], "failed": ha["failed"]}
                if not ha["failed"]:
                    verdict = "CHAMPION"

            # ---- SHUKRA ----
            cin = {"market": market, "spec": spec, "hypothesis": g.get("hypothesis"), "train": tr, "val": va,
                   "rule_flags": [{"t": t, "d": d} for t, d, _ in hard],
                   "attack": {"passed": atk["passed"], "total": atk["total"], "failed": atk["failed"], "detail": atk["detail"]},
                   "cost_pts_per_trade": COST_POINTS_PER_TRADE}
            if provider == "mock":
                c = mock_crit()
            else:
                c, a, b = ask_json(provider, CRIT_SYS, json.dumps(cin, ensure_ascii=False, separators=(",", ":")))
                tin += a; tout += b
            cst = cost()
            st["spend"][month] = round(st["spend"][month] + cst, 6)
            fails = [f"{t}: {d}" for t, d, _ in hard] + atk["failed"]
            row = [rnd, datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"), market, h, fam, verdict,
                   atk["passed"], atk["total"], " ".join(atk["failed"])[:500],
                   g.get("hi"), g.get("hypothesis"), c.get("hi"), ", ".join(map(str, c.get("never", []) or []))[:200], c.get("fix"),
                   tr["n"], tr["net"], tr["win"], tr["pf"], tr["exp"], tr["mdd"],
                   va["n"], va["net"], va["win"], va["pf"], va["exp"], va["mdd"],
                   hold["checked"], hold["passed"], hold["total"], hold["n"], hold["net"],
                   tin, tout, cst, json.dumps(spec, separators=(",", ":")),
                   json.dumps(atk["detail"], separators=(",", ":"))]
            append_row(out_csv, row)
            st["history"].append({"spec": spec, "v": verdict, "fail": fails, "fix": c.get("fix")})
            print(f"[{market} {rnd}] {h} {verdict:8s} attacks {atk['passed']}/{atk['total']} | train {tr['net']:+.1f} "
                  f"val {va['net']:+.1f} | {tin}+{tout} tok ${cst}")
            if verdict in ("SURVIVOR", "CHAMPION"):
                events.append((verdict, market, dict(zip(COLUMNS, row))))
        except Exception as e:
            print(f"[{market} {rnd}] error: {e}")
            traceback.print_exc(limit=2)
            st["spend"][month] = round(st["spend"][month] + (tin * PRICE_IN + tout * PRICE_OUT) / 1e6, 6)
        finally:
            st["history"] = st["history"][-40:]
            st["tried"] = st["tried"][-20000:]
            json.dump(st, open(state_path, "w", encoding="utf-8"), ensure_ascii=False)
    if on_event:
        for e in events:
            on_event(*e)
    return st, done


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="NIFTY", choices=["NIFTY", "SENSEX"])
    ap.add_argument("--data", default=None)
    ap.add_argument("--provider", default="anthropic", choices=["anthropic", "gemini", "mock"])
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--time-budget", type=int, default=150)
    a = ap.parse_args()
    data = a.data or os.path.join(ROOT, "data", f"{a.market}_5m.csv")
    outdir = os.path.join(ROOT, "results", a.market)
    run_rounds(a.market, data, outdir, a.provider, a.rounds, a.time_budget)
    write_xlsx(os.path.join(outdir, RESULTS_FILE), os.path.join(outdir, "hunt_results.xlsx"))


if __name__ == "__main__":
    main()
