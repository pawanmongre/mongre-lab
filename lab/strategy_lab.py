#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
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


def split_by_days(df):
    days = sorted(df["day"].unique())
    n = len(days)
    a, b = int(n * 0.50), int(n * 0.75)
    sets = {"train": days[:a], "val": days[a:b], "hold": days[b:]}
    return {k: df[df["day"].isin(v)].reset_index(drop=True) for k, v in sets.items()}, \
           {k: (str(v[0]), str(v[-1]), len(v)) for k, v in sets.items() if v}

# ───────────────────────── FEATURE ENGINE ─────────────────────────
# Allowed feature names (agents sirf yahi use kar sakte hain):
FEATURE_HELP = """close open high low volume vwap hhmm
ema_N sma_N rsi_N atr_N  macd macd_sig macd_hist
bbup_N bblo_N  (Bollinger 2sd)   hh_N ll_N (pichhle N bars ka high/low, current bar chhod ke)
ret_N (N-bar % return)   volsma_N   dayopen  pdh pdl pdc (previous day high/low/close)
orh_N orl_N (first N bars opening-range high/low; NaN until range complete)
hhmm = time as number e.g. 1030 for 10:30"""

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
        else:
            raise ValueError(f"unknown feature {name}")
        arr = s.to_numpy(dtype=float)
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


STYLES = [
    "TREND: momentum/trend-continuation ideas (EMA/MACD alignment, breakouts of hh_N/ll_N, VWAP side).",
    "MEAN-REVERSION: fade stretched moves (RSI extremes, Bollinger band touches, distance from VWAP) with tight time exits.",
    "LEVELS: opening-range (orh_N/orl_N), previous-day high/low/close (pdh/pdl/pdc), dayopen reactions and time-of-day (hhmm) filters.",
]


def ask_json(provider, system, user):
    """AI se JSON. Toota JSON aaye to ek baar galti bata kar dobara maangta hai. returns (obj, in_tok, out_tok)"""
    txt, a, b = llm_call(provider, system, user)
    try:
        return parse_json(txt), a, b
    except Exception as e:
        print("  JSON toota, dobara maang rahe hain:", e, "|", txt[:300].replace("\n", " "))
        fix = (user + "\n\nYOUR PREVIOUS OUTPUT WAS INVALID JSON (" + str(e) + "). Return ONLY valid minified JSON. "
               "Escape any double quotes inside strings; keep Hindi text short; no markdown.")
        txt2, a2, b2 = llm_call(provider, system, fix)
        return parse_json(txt2), a + a2, b + b2


def gen_sys(market, rnd=0):
    style = STYLES[rnd % len(STYLES)]
    return f"""You are BRAHMA, a quant strategy generator for {market} 5-minute intraday SPOT data (Indian market, IST).
This round your thinking style is -> {style}
Speak ONLY in compact machine JSON ("neuralese"). No prose outside JSON.
Output schema:
{{"spec":{{"side":"long|short|both","long_entry":[[lhs,op,rhs],...],"short_entry":[[lhs,op,rhs],...],
  "atr_len":14,"sl_atr":1.5,"tp_atr":3.0,"max_bars":12,"session":["09:20","15:00"],"eod_exit":"15:20"}},
 "hypothesis":"<=25 words: WHY this edge should exist (market behaviour)",
 "hi":"<=20 words Hindi summary for the human"}}
ops: > < xup xdn . lhs/rhs = feature name or number. Conditions inside a list are AND-ed.
Features: {FEATURE_HELP}
Rules: max 4 conditions per side; parameters must be round/common (avoid 13.7-style curve fitting);
every new spec must address the critic's top flaws OR be a genuinely new market idea;
do not repeat any spec listed in "recent"."""


CRIT_SYS = """You are SHUKRA, an adversarial risk auditor. Your only job: find weaknesses.
You get a strategy spec, its TRAIN and VALIDATION metrics (index points, after costs), a P&L breakdown,
and automatic rule-check flags. Look for: overfitting, look-ahead, regime dependence, too few trades,
profit concentrated in few days/hours, one-sided bias, SL/TP asymmetry, cost sensitivity,
options-translation risk (spot points != option premium; theta, IV crush, spread), expiry-day behaviour, slippage.
Speak ONLY compact JSON ("neuralese"):
{"flaws":[{"t":"TYPE","d":"<=20 words","sev":1-5},...],"verdict":"REJECT|IMPROVE|PROMISING",
 "fix":"<=30 words concrete instruction for BRAHMA","hi":"<=25 words Hindi summary for the human"}
Never call anything safe or guaranteed. PROMISING only if validation is positive with >=20 trades."""

# ──────────────── MOCK agents (bina API ke pipeline test karne ke liye) ────────────────
def mock_gen(rnd):
    f = random.choice([5, 9, 12, 20]); s = random.choice([21, 34, 50])
    return {"spec": {"side": random.choice(["long", "short", "both"]),
                     "long_entry": [[f"ema_{f}", "xup", f"ema_{s}"], ["close", ">", "vwap"]],
                     "short_entry": [[f"ema_{f}", "xdn", f"ema_{s}"], ["close", "<", "vwap"]],
                     "atr_len": 14, "sl_atr": random.choice([1.0, 1.5, 2.0]), "tp_atr": random.choice([2.0, 3.0]),
                     "max_bars": random.choice([6, 12, 24]), "session": ["09:20", "14:45"], "eod_exit": "15:20"},
            "hypothesis": "trend continuation after EMA cross aligned with VWAP",
            "hi": f"EMA {f}/{s} cross + VWAP filter (mock round {rnd})"}


def mock_crit(hard):
    return {"flaws": [{"t": t, "d": d, "sev": s} for t, d, s in hard] or
            [{"t": "REGIME", "d": "sirf ek market phase ka data", "sev": 3}],
            "verdict": "REJECT" if any(s == 5 for _, _, s in hard) else "IMPROVE",
            "fix": "add trend filter, test other session window", "hi": "mock critic output"}

# ───────────────────────── TABLE ─────────────────────────
COLUMNS = ["round", "time_ist", "market", "spec_hash", "verdict", "score_val",
           "brahma_hindi", "hypothesis", "shukra_hindi", "top_flaws", "fix_for_next",
           "tr_trades", "tr_net_pts", "tr_win%", "tr_pf", "tr_exp", "tr_mdd",
           "val_trades", "val_net_pts", "val_win%", "val_pf", "val_exp", "val_mdd",
           "hold_trades", "hold_net_pts", "hold_win%", "hold_pf",
           "in_tokens", "out_tokens", "cost_usd",
           "neuralese_spec", "neuralese_critic"]


def append_row(out_csv, row):
    new = pd.DataFrame([row], columns=COLUMNS)
    new.to_csv(out_csv, mode="a", header=not os.path.exists(out_csv), index=False, encoding="utf-8-sig")


def write_xlsx(out_csv, out_xlsx):
    allr = pd.read_csv(out_csv, encoding="utf-8-sig")
    lb = allr[(allr["val_trades"] >= 20) & (allr["verdict"] != "REJECT")].sort_values("score_val", ascending=False).head(25)
    with pd.ExcelWriter(out_xlsx, engine="openpyxl") as xw:
        allr.to_excel(xw, sheet_name="ALL_ROUNDS", index=False)
        lb.to_excel(xw, sheet_name="LEADERBOARD", index=False)
    return lb


def score(va):
    if va["n"] == 0:
        return -999.0
    return round(va["exp"] * np.sqrt(va["n"]) - 0.05 * va["mdd"], 3)


def spec_hash(spec):
    return hashlib.md5(json.dumps(spec, sort_keys=True).encode()).hexdigest()[:10]

# ───────────────────────── RUN (N rounds, time budget ke andar) ─────────────────────────
def run_rounds(market, data_path, outdir, provider="anthropic", rounds=1, time_budget_s=150, on_promising=None):
    global COST_POINTS_PER_TRADE
    COST_POINTS_PER_TRADE = COST_POINTS.get(market, COST_POINTS_PER_TRADE)
    os.makedirs(outdir, exist_ok=True)
    out_csv, state_path = os.path.join(outdir, "lab_results.csv"), os.path.join(outdir, "lab_state.json")
    t0 = time.time()
    df = load_data(data_path)
    parts, ranges = split_by_days(df)
    print(f"[{market}] DATA:", {k: f"{a} -> {b} ({n} din)" for k, (a, b, n) in ranges.items()})
    if ranges.get("train", (0, 0, 0))[2] < 40:
        print("CHETAVANI: train me 40 se kam din — results bharosemand nahi.")

    st = json.load(open(state_path, encoding="utf-8")) if os.path.exists(state_path) else \
        {"round": 0, "history": [], "tried": [], "spend": {}}
    month = datetime.now(IST).strftime("%Y-%m")
    st.setdefault("spend", {}).setdefault(month, 0.0)
    done = 0
    while done < rounds:
        if time.time() - t0 > time_budget_s:
            print("time budget khatam — agla round agle run me"); break
        if provider != "mock" and st["spend"][month] >= MONTHLY_BUDGET_USD:
            print(f"MONTHLY_BUDGET_USD ${MONTHLY_BUDGET_USD} poora ({st['spend'][month]:.4f}) — AI call band"); break
        done += 1
        st["round"] += 1
        rnd = st["round"]
        tin = tout = 0
        try:
            ctx = {"market": market, "round": rnd, "recent": st["history"][-HISTORY_FOR_AGENTS:]}
            if provider == "mock":
                g = mock_gen(rnd)
            else:
                g, a, b = ask_json(provider, gen_sys(market, rnd), json.dumps(ctx, ensure_ascii=False, separators=(",", ":")))
                tin += a; tout += b
            spec = g["spec"]
            h = spec_hash(spec)
            if h in st["tried"]:
                print(f"[{market} {rnd}] duplicate spec {h} — skip")
                st["spend"][month] += (tin * PRICE_IN + tout * PRICE_OUT) / 1e6
                continue

            tr_tr, tr = backtest(parts["train"], spec)
            va_tr, va = backtest(parts["val"], spec)
            _, ho = backtest(parts["hold"], spec)          # agents ko KABHI nahi dikhaya jaata
            hard = hard_checks(tr, va)

            cin = {"market": market, "spec": spec, "hypothesis": g.get("hypothesis"), "train": tr, "val": va,
                   "train_breakdown": breakdown(tr_tr), "val_breakdown": breakdown(va_tr),
                   "auto_flags": [{"t": t, "d": d, "sev": s} for t, d, s in hard],
                   "cost_pts_per_trade": COST_POINTS_PER_TRADE}
            if provider == "mock":
                c = mock_crit(hard)
            else:
                c, a, b = ask_json(provider, CRIT_SYS, json.dumps(cin, ensure_ascii=False, separators=(",", ":")))
                tin += a; tout += b
            flaws = c.get("flaws", [])
            have = {f.get("t") for f in flaws}
            flaws += [{"t": t, "d": d, "sev": s} for t, d, s in hard if t not in have]
            if any(s == 5 for _, _, s in hard):
                c["verdict"] = "REJECT"
            c["flaws"] = sorted(flaws, key=lambda x: -int(x.get("sev", 0) or 0))
            top = " | ".join(f"{f.get('t')}({f.get('sev')}): {f.get('d')}" for f in c["flaws"][:4])
            cost = round((tin * PRICE_IN + tout * PRICE_OUT) / 1e6, 6)
            st["spend"][month] = round(st["spend"][month] + cost, 6)

            row = [rnd, datetime.now(IST).strftime("%Y-%m-%d %H:%M:%S"), market, h, c.get("verdict"), score(va),
                   g.get("hi"), g.get("hypothesis"), c.get("hi"), top, c.get("fix"),
                   tr["n"], tr["net"], tr["win"], tr["pf"], tr["exp"], tr["mdd"],
                   va["n"], va["net"], va["win"], va["pf"], va["exp"], va["mdd"],
                   ho["n"], ho["net"], ho["win"], ho["pf"],
                   tin, tout, cost,
                   json.dumps(spec, separators=(",", ":")),
                   json.dumps({"flaws": c["flaws"], "v": c.get("verdict")}, separators=(",", ":"), ensure_ascii=False)]
            append_row(out_csv, row)

            st["tried"].append(h)
            st["tried"] = st["tried"][-5000:]
            st["history"].append({"r": rnd, "spec": spec, "train": tr, "val": va,
                                  "critic": {"v": c.get("verdict"), "flaws": c["flaws"][:5], "fix": c.get("fix")}})
            st["history"] = st["history"][-60:]
            print(f"[{market} {rnd}] {h} {c.get('verdict')} train {tr['n']}t {tr['net']:+.2f} | "
                  f"val {va['n']}t {va['net']:+.2f} | score {score(va)} | {tin}+{tout} tok ${cost}")
            if c.get("verdict") == "PROMISING" and on_promising:
                on_promising(market, dict(zip(COLUMNS, row)))
        except Exception as e:
            print(f"[{market} {rnd}] error: {e}")
            traceback.print_exc(limit=1)
            st["spend"][month] = round(st["spend"][month] + (tin * PRICE_IN + tout * PRICE_OUT) / 1e6, 6)
        finally:
            json.dump(st, open(state_path, "w", encoding="utf-8"), ensure_ascii=False)
    return st


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--market", default="NIFTY", choices=["NIFTY", "SENSEX"])
    ap.add_argument("--data", default=None, help="default: data/<MARKET>_5m.csv")
    ap.add_argument("--provider", default="anthropic", choices=["anthropic", "gemini", "mock"])
    ap.add_argument("--rounds", type=int, default=1)
    ap.add_argument("--time-budget", type=int, default=150)
    a = ap.parse_args()
    data = a.data or os.path.join(ROOT, "data", f"{a.market}_5m.csv")
    outdir = os.path.join(ROOT, "results", a.market)
    run_rounds(a.market, data, outdir, a.provider, a.rounds, a.time_budget)
    write_xlsx(os.path.join(outdir, "lab_results.csv"), os.path.join(outdir, "lab_results.xlsx"))


if __name__ == "__main__":
    main()
