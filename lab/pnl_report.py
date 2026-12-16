# -*- coding: utf-8 -*-
"""
LEVEL TRACKER ke har signal ko ek TRADE maan kar P&L (1 lot, 2 lot) + ek saath sabse zyada fund.
Niyam:
  Entry  = signal candle ka close           Exit A/B = target price      Exit C = din ka aakhri close
  OPEN   = aakhri close par mark-to-market   JUMP = trade nahi
  Charge = Rs CHARGE_PER_ORDER har order; 1 trade = 2 order (buy + sell); 2 lot ek hi order me
  Fund   = premium x quantity, jo trades ek saath khule the unka jod (5-min samay rekha par)
"""
import os
from datetime import datetime, timedelta

import pandas as pd

LOT = {"NIFTY": int(os.getenv("NIFTY_LOT", "65")), "SENSEX": int(os.getenv("SENSEX_LOT", "20"))}
CHARGE = float(os.getenv("CHARGE_PER_ORDER", "37"))


def trades(signals_csv, day):
    if not os.path.exists(signals_csv):
        return pd.DataFrame()
    s = pd.read_csv(signals_csv)
    s = s[(s["day"] == day) & s["outcome"].isin(["A", "B", "C", "OPEN"])].copy()
    if "exit_px" not in s.columns:
        return pd.DataFrame()
    s = s[s["exit_px"].notna()]
    s["qty1"] = s["market"].map(LOT)
    s["pts"] = s["exit_px"] - s["entry"]
    s = s.sort_values("entry_t").reset_index(drop=True)
    return s


def pnl_table(t, lots):
    t = t.copy()
    t["qty"] = t["qty1"] * lots
    t["gross"] = t["pts"] * t["qty"]
    t["chg"] = 2 * CHARGE
    t["net"] = t["gross"] - t["chg"]
    return t


def fund_curve(t, lots, day, now):
    if not len(t):
        return pd.DataFrame(columns=["time", "fund", "open"])
    st = datetime.strptime(day + " 09:15", "%Y-%m-%d %H:%M")
    end = min(datetime.strptime(day + " 15:30", "%Y-%m-%d %H:%M"), now)
    rows = []
    t = t.copy()
    t["t_in"] = pd.to_datetime(t["entry_t"]) + timedelta(minutes=5)       # entry candle ke close par
    t["t_out"] = pd.to_datetime(t["exit_t"]) + timedelta(minutes=5)
    t.loc[t["outcome"] == "C", "t_out"] = pd.Timestamp(day + " 15:30")
    t.loc[t["outcome"] == "OPEN", "t_out"] = pd.Timestamp(end) + timedelta(minutes=5)
    cur = st
    while cur <= end:
        o = t[(t["t_in"] <= cur) & (t["t_out"] > cur)]
        rows.append({"time": cur, "fund": float((o["entry"] * o["qty1"] * lots).sum()), "open": len(o),
                     "pos": "; ".join(f"{r.market[0]} {int(r.strike)}{r.cp} {r.level}@{r.entry:.2f}" for r in o.itertuples())})
        cur += timedelta(minutes=5)
    return pd.DataFrame(rows)


def _style(tb, rows, color_col=None):
    for (i, j), cell in tb.get_celld().items():
        if i == 0:
            cell.set_facecolor("#1f3b57"); cell.set_text_props(color="white", fontweight="bold")
        elif rows[i - 1][0] == "TOTAL":
            cell.set_facecolor("#e8eef5"); cell.set_text_props(fontweight="bold")
        elif color_col is not None:
            v = rows[i - 1][color_col]
            try:
                x = float(str(v).replace(",", "").replace("Rs ", ""))
                cell.set_facecolor("#dff3e3" if x > 0 else "#f9e0e0" if x < 0 else "white")
            except ValueError:
                pass


def rs(x):
    return f"{x:,.2f}"


def pnl_image(t, lots, day, now, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    p = pnl_table(t, lots)
    res_name = {"A": "A target", "B": "B target", "C": "C fail", "OPEN": "OPEN (abhi)"}
    rows = [[str(r.entry_t)[11:16], r.market, f"{int(r.strike)} {r.cp}", r.level, int(r.qty), f"{r.entry:.2f}",
             f"{r.exit_px:.2f}", res_name.get(r.outcome, r.outcome), f"{r.pts:+.2f}", rs(r.gross), rs(r.chg), rs(r.net)]
            for r in p.itertuples()]
    closed = p[p["outcome"] != "OPEN"]
    rows.append(["TOTAL", "", f"{len(p)} trade", "", "", "", "", f"open {int((p['outcome'] == 'OPEN').sum())}",
                 f"{p['pts'].sum():+.2f}", rs(p["gross"].sum()), rs(p["chg"].sum()), rs(p["net"].sum())])
    cols = ["Entry", "Mkt", "Strike", "Level", "Qty", "Entry px", "Exit px", "Result", "Points", "Gross Rs", "Charges Rs", "Net Rs"]
    wins, loss = int((closed["net"] > 0).sum()), int((closed["net"] <= 0).sum())
    by = " | ".join(f"{m}: {rs(p[p['market'] == m]['net'].sum())}" for m in ("NIFTY", "SENSEX") if (p["market"] == m).any())
    real, unreal = closed["net"].sum(), p[p["outcome"] == "OPEN"]["net"].sum()
    h = 2.1 + 0.29 * (len(rows) + 1)
    fig = plt.figure(figsize=(14, h))
    fig.text(0.5, 1 - 0.35 / h, f"P&L - {lots} LOT har trade | {day} (till {now.strftime('%H:%M')} IST)",
             ha="center", fontsize=14, fontweight="bold")
    fig.text(0.5, 1 - 0.75 / h, f"NET Rs {rs(p['net'].sum())}   (band trade Rs {rs(real)} + chalu trade Rs {rs(unreal)})",
             ha="center", fontsize=12.5, fontweight="bold", color="#1b7a33" if p["net"].sum() >= 0 else "#b02a2a")
    fig.text(0.5, 1 - 1.12 / h, f"Band trade: {len(closed)} (munafa {wins}, nuksaan {loss}) | Gross Rs {rs(p['gross'].sum())} | "
             f"Charges Rs {rs(p['chg'].sum())} | {by}", ha="center", fontsize=9.5)
    fig.text(0.5, 1 - 1.45 / h, f"Qty: NIFTY {LOT['NIFTY'] * lots}, SENSEX {LOT['SENSEX'] * lots} | Charge Rs {CHARGE:.0f}/order x 2 "
             f"(buy+sell) = Rs {2 * CHARGE:.0f}/trade", ha="center", fontsize=9, color="#444")
    if len(p):
        ax = fig.add_axes([0.01, 0.01, 0.98, 0.29 * (len(rows) + 1) / h]); ax.axis("off")
        tb = ax.table(cellText=rows, colLabels=cols, cellLoc="center", bbox=[0, 0, 1, 1])
        tb.auto_set_font_size(False); tb.set_fontsize(8.8)
        _style(tb, rows, color_col=11)
    else:
        fig.text(0.5, 0.2, "Aaj abhi tak koi trade nahi", ha="center", fontsize=12)
    fig.savefig(out, dpi=130, bbox_inches="tight", pil_kwargs={"quality": 92})
    plt.close(fig)
    return float(p["net"].sum()) if len(p) else 0.0


def fund_image(t, day, now, out):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    c1, c2 = fund_curve(t, 1, day, now), fund_curve(t, 2, day, now)
    fig = plt.figure(figsize=(14, 8.2))
    fig.text(0.5, 0.965, f"EK SAATH SABSE ZYADA FUND | {day} (till {now.strftime('%H:%M')} IST)", ha="center",
             fontsize=14, fontweight="bold")
    if not len(c1) or c1["fund"].max() == 0:
        fig.text(0.5, 0.5, "Aaj abhi tak koi trade nahi", ha="center", fontsize=12)
        fig.savefig(out, dpi=130, pil_kwargs={"quality": 92}); plt.close(fig); return
    pk = c1.loc[c1["fund"].idxmax()]
    pk2 = c2.loc[c2["fund"].idxmax()]
    fig.text(0.5, 0.915, f"1 LOT: Rs {rs(pk['fund'])} ({pk['time'].strftime('%H:%M')}, {int(pk['open'])} trade khule)     |     "
             f"2 LOT: Rs {rs(pk2['fund'])} ({pk2['time'].strftime('%H:%M')})", ha="center", fontsize=12.5, fontweight="bold", color="#1f3b57")
    fig.text(0.5, 0.88, "Fund = premium x quantity (sirf kharidne ka paisa; charges alag). Entry candle ke close se exit tak trade khula maana.",
             ha="center", fontsize=9, color="#444")
    ax = fig.add_axes([0.07, 0.47, 0.9, 0.36])
    ax.plot(c1["time"], c1["fund"], label="1 lot", color="#2b6cb0", lw=2)
    ax.plot(c2["time"], c2["fund"], label="2 lot", color="#c05621", lw=2)
    ax.scatter([pk["time"], pk2["time"]], [pk["fund"], pk2["fund"]], color="black", zorder=5)
    ax.set_ylabel("Rs"); ax.grid(alpha=.3); ax.legend(loc="upper left")
    import matplotlib.dates as mdates
    ax.xaxis.set_major_formatter(mdates.DateFormatter("%H:%M"))
    pos = [x for x in str(pk["pos"]).split("; ") if x]
    rows = []
    tt = t.copy()
    for x in pos:
        rows.append([x])
    det = []
    o = t[(pd.to_datetime(t["entry_t"]) + timedelta(minutes=5) <= pk["time"])]
    for r in o.itertuples():
        key = f"{r.market[0]} {int(r.strike)}{r.cp} {r.level}@{r.entry:.2f}"
        if key in pos:
            det.append([r.market, f"{int(r.strike)} {r.cp}", r.level, str(r.entry_t)[11:16], f"{r.entry:.2f}",
                        int(r.qty1), rs(r.entry * r.qty1), int(r.qty1 * 2), rs(r.entry * r.qty1 * 2)])
    det.append(["TOTAL", "", "", "", "", "", rs(pk["fund"]), "", rs(pk["fund"] * 2)])
    cols = ["Mkt", "Strike", "Level", "Entry", "Entry px", "Qty (1 lot)", "Fund 1 lot Rs", "Qty (2 lot)", "Fund 2 lot Rs"]
    ax2 = fig.add_axes([0.01, 0.02, 0.98, min(0.38, 0.034 * (len(det) + 1))]); ax2.axis("off")
    ax2.set_title(f"{pk['time'].strftime('%H:%M')} par khule trade (sabse zyada fund ka samay)", fontsize=10.5, loc="left", fontweight="bold")
    tb = ax2.table(cellText=det, colLabels=cols, cellLoc="center", bbox=[0, 0, 1, 1])
    tb.auto_set_font_size(False); tb.set_fontsize(9)
    _style(tb, det)
    fig.savefig(out, dpi=130, pil_kwargs={"quality": 92})
    plt.close(fig)


def make_all(signals_csv, outdir, now):
    day = now.strftime("%Y-%m-%d")
    t = trades(signals_csv, day)
    n = now.replace(tzinfo=None)
    f1, f2, f3 = (os.path.join(outdir, x) for x in ("pnl_1lot.jpg", "pnl_2lot.jpg", "fund_max.jpg"))
    a = pnl_image(t, 1, day, n, f1)
    b = pnl_image(t, 2, day, n, f2)
    fund_image(t, day, n, f3)
    return [(f1, f"1 LOT P&L: net Rs {rs(a)}"), (f2, f"2 LOT P&L: net Rs {rs(b)}"), (f3, "Ek saath sabse zyada fund")]
