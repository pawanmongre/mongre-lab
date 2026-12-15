#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AGENT-3  KUBER  —  pass hui strategies ko roz ke NAYE data par paper me chalata hai aur P&L batata hai.

  * Portfolio me sirf CHAMPION aata hai: PARASHURAM ke har hamle (quarter, weekday, trend, volatility,
    dugni cost, +-20% parameters) me train+val par bhi profit, aur holdout (jo agents ne kabhi nahi dekha) par bhi.
  * Har market me max 5 strategy. Jagah na ho to sabse kam score wali hat-ti hai (agar nayi behtar ho).
  * Paper test sirf us din ke BAAD ke data par hota hai jis din strategy portfolio me aayi
    (forward test — yahi asli imtihaan hai, backtest nahi).
  * P&L index POINTS me (cost kaat kar) + "1 lot futures ke barabar" Rs.
    Options me asli P&L alag hoga (delta, theta, IV) — report me ye saaf likha jaata hai.
  * Koi order nahi. Sirf paper.
"""
import json, os
from datetime import timedelta

import pandas as pd

import strategy_lab as lab

LOT = {"NIFTY": int(os.getenv("NIFTY_LOT", "65")), "SENSEX": int(os.getenv("SENSEX_LOT", "20"))}
MAX_PER_MARKET = 5
WARMUP_DAYS = 15


def _paths(res):
    return os.path.join(res, "kuber_portfolio.json"), os.path.join(res, "kuber_paper_trades.csv")


def load_portfolio(res):
    p, _ = _paths(res)
    return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else {"NIFTY": [], "SENSEX": [], "last_day": {}}


def save_portfolio(res, pf):
    p, _ = _paths(res)
    json.dump(pf, open(p, "w", encoding="utf-8"), ensure_ascii=False, indent=1)


def consider(res, market, row, today):
    """lab ka har PROMISING row yahan aata hai. Portfolio me jaaye to True."""
    if row["verdict"] != "CHAMPION":       # sirf wahi jo har condition + holdout par bacha
        return False
    pf = load_portfolio(res)
    book = pf.setdefault(market, [])
    if any(s["hash"] == row["spec_hash"] for s in book):
        return False
    item = {"hash": row["spec_hash"], "round": int(row["round"]), "promoted": today,
            "score": float(row["val_net_pts"]) + float(row["hold_net_pts"]), "hi": row["brahma_hindi"],
            "spec": json.loads(row["neuralese_spec"]),
            "hold_net": float(row["hold_net_pts"]), "hold_trades": int(row["hold_trades"])}
    if len(book) >= MAX_PER_MARKET:
        worst = min(book, key=lambda s: s["score"])
        if worst["score"] >= item["score"]:
            return False
        book.remove(worst)
    book.append(item)
    save_portfolio(res, pf)
    return True


def run_paper(res, market, data_path):
    """Naye (abhi tak na chale) trading dinon par portfolio chalata hai. returns list of day-reports."""
    pf = load_portfolio(res)
    book = pf.get(market, [])
    if not os.path.exists(data_path):
        return []
    df = lab.load_data(data_path)
    days = sorted(df["day"].unique())
    last = pf.setdefault("last_day", {}).get(market)
    new_days = [d for d in days if last is None or str(d) > last]
    if last is None:                      # pehli baar: sirf aakhri din se shuru (purana backfill nahi)
        new_days = days[-1:]
    if not new_days:
        return []
    _, tpath = _paths(res)
    lab.COST_POINTS_PER_TRADE = lab.COST_POINTS.get(market, lab.COST_POINTS_PER_TRADE)
    lab.CURRENT_MARKET = market
    reports = []
    for d in new_days:
        i = days.index(d)
        window = df[df["day"].isin(days[max(0, i - WARMUP_DAYS): i + 1])].reset_index(drop=True)
        day_rows = []
        for s in book:
            if str(d) <= s["promoted"]:
                continue                  # promote hone ke din ya pehle ka data = cheating, skip
            trades, _ = lab.backtest(window, s["spec"])
            tdy = [t for t in trades if t["day"] == str(d)]
            pts = round(sum(t["pts"] for t in tdy), 2)
            for t in tdy:
                day_rows.append({"day": str(d), "market": market, "hash": s["hash"], "side": t["side"],
                                 "entry_hhmm": t["hhmm"], "exit": t["reason"], "pts": t["pts"],
                                 "rs_1lot_fut": round(t["pts"] * LOT[market], 2)})
            reports.append({"day": str(d), "market": market, "hash": s["hash"], "hi": s["hi"],
                            "n": len(tdy), "pts": pts, "rs": round(pts * LOT[market], 2)})
        if day_rows:
            pd.DataFrame(day_rows).to_csv(tpath, mode="a", header=not os.path.exists(tpath),
                                          index=False, encoding="utf-8-sig")
        pf["last_day"][market] = str(d)
    save_portfolio(res, pf)
    return reports or [{"day": str(new_days[-1]), "market": market, "empty": True}]


# ───────────── AGENT-4  YAMA — forward test me fail strategy ko portfolio se hatata hai ─────────────
YAMA_MIN_TRADES = 15      # itne forward trades ke baad faisla
YAMA_MAX_LOSS_STREAK = 8


def yama(res):
    """returns list of removed (market, item, reason)"""
    pf = load_portfolio(res)
    _, tpath = _paths(res)
    if not os.path.exists(tpath):
        return []
    t = pd.read_csv(tpath, encoding="utf-8-sig")
    removed = []
    for market in ("NIFTY", "SENSEX"):
        keep = []
        for s in pf.get(market, []):
            x = t[(t["market"] == market) & (t["hash"] == s["hash"])]["pts"].tolist()
            streak = best = 0
            for v in x:
                streak = streak + 1 if v <= 0 else 0
                best = max(best, streak)
            reason = None
            if len(x) >= YAMA_MIN_TRADES and sum(x) < 0:
                reason = f"{len(x)} forward trade me net {sum(x):+.2f} pts"
            elif best >= YAMA_MAX_LOSS_STREAK:
                reason = f"forward me {best} loss lagatar"
            if reason:
                removed.append((market, s, reason))
            else:
                keep.append(s)
        pf[market] = keep
    if removed:
        save_portfolio(res, pf)
    return removed


def cumulative(res, market, h):
    _, tpath = _paths(res)
    if not os.path.exists(tpath):
        return 0.0, 0
    t = pd.read_csv(tpath, encoding="utf-8-sig")
    t = t[(t["market"] == market) & (t["hash"] == h)]
    return round(float(t["pts"].sum()), 2), int(len(t))


def report_text(res, reports):
    if not reports or all(r.get("empty") for r in reports):
        return None            # portfolio khali — roz ki summary me already likha jaata hai
    lines = ["💰 KUBER — paper P&L report (forward test, koi asli order nahi)"]
    for market in ("NIFTY", "SENSEX"):
        rs = [r for r in reports if r["market"] == market]
        if not rs:
            continue
        day = max(r["day"] for r in rs)
        lines.append(f"\n{market} | {day} | 1 lot = {LOT[market]} qty")
        real = [r for r in rs if not r.get("empty") and r["day"] == day]
        if not real:
            lines.append("  Portfolio khali — abhi koi strategy holdout test pass nahi kar payi.")
            continue
        tot_pts = round(sum(r["pts"] for r in real), 2)
        for r in real:
            cp, cn = cumulative(res, market, r["hash"])
            lines.append(f"  • {r['hi'][:60]}\n    aaj {r['n']} trade, {r['pts']:+.2f} pts (Rs {r['rs']:+,.2f}) | "
                         f"shuru se {cn} trade, {cp:+.2f} pts (Rs {cp * LOT[market]:+,.2f})")
        lines.append(f"  AAJ KUL: {tot_pts:+.2f} pts = Rs {tot_pts * LOT[market]:+,.2f} (1 lot futures ke barabar)")
    lines.append("\n⚠ Points spot index ke hain, cost kaat kar. Options me P&L delta/theta/IV se alag hoga.")
    return "\n".join(lines)
