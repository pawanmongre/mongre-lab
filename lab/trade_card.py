"""Exit par HQ trade-card image (1080 px chaudi JPG) — Telegram ke liye. Colorful + professional."""
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch, Circle

W = 1080
DPI = 200

BG = "#0e1726"; PANEL = "#16223a"; PANEL2 = "#1c2b49"
WHITE = "#ffffff"; TXT = "#e8eef8"; MUTED = "#93a4c3"
GREEN = "#22c55e"; RED = "#f43f5e"; GOLD = "#fbbf24"
C_SIG, C_ENT, C_EXIT, C_FUND = "#818cf8", "#22d3ee", "#fbbf24", "#c084fc"


def rs(x, sign=False):
    s = f"{abs(x):,.2f}"
    if sign:
        return ("+ " if x >= 0 else "- ") + "Rs " + s
    return ("- " if x < 0 else "") + "Rs " + s


def f2(x):
    return "-" if x is None else f"{x:.2f}"


def trade_card(path, d):
    win = d["net"] >= 0
    acc = GREEN if win else RED
    c1, c2 = ("#065f46", "#10b981") if win else ("#7f1d1d", "#e11d48")
    H = 2400
    fig = plt.figure(figsize=(W / DPI, H / DPI), dpi=DPI)
    ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, W); ax.set_ylim(H, 0); ax.axis("off")
    fig.patch.set_facecolor(BG)

    def T(x, y, s, size=7.0, color=TXT, weight="normal", ha="left"):
        ax.text(x, y, s, fontsize=size, color=color, fontweight=weight, ha=ha, va="center",
                family="DejaVu Sans", zorder=6)

    def rbox(x, y, w, h, fc, r=18, z=1, alpha=1.0):
        ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}",
                                    fc=fc, ec="none", lw=0, zorder=z, alpha=alpha))

    # ── gradient header ──
    gx, gy, gw, gh = 36, 34, W - 72, 300
    im = ax.imshow(np.linspace(0, 1, 256).reshape(1, -1), extent=[gx, gx + gw, gy + gh, gy],
                   cmap=LinearSegmentedColormap.from_list("g", [c1, c2]), aspect="auto", zorder=1)
    clip = FancyBboxPatch((gx, gy), gw, gh, boxstyle="round,pad=0,rounding_size=26", fc="none", ec="none")
    ax.add_patch(clip); im.set_clip_path(clip)
    for cx, cy, r, a in ((W - 130, 80, 160, 0.07), (W - 40, 310, 120, 0.06)):
        c = Circle((cx, cy), r, fc=WHITE, alpha=a, zorder=2); ax.add_patch(c); c.set_clip_path(clip)
    rbox(64, 60, 330, 46, WHITE, r=23, z=3, alpha=0.18)
    T(229, 83, f"MONGRE LEVEL TRADER · {d['mode']}", 5.6, WHITE, "bold", "center")
    T(W - 66, 83, d["date"], 6.0, WHITE, ha="right")
    T(66, 152, f"{d['index']} {d['strike']} {d['cp']}", 14.5, WHITE, "bold")
    T(66, 202, f"{d['symbol']}   ·   Level {d['trig']} → {d['tgt']}", 6.2, WHITE)
    rbox(66, 240, 230, 56, WHITE, r=28, z=3)
    T(181, 268, "PROFIT" if win else "LOSS", 8.0, c1, "bold", "center")
    T(W - 66, 232, rs(d["net"], True), 15.5, WHITE, "bold", "right")
    T(W - 66, 288, "Net P&L after all charges", 5.6, WHITE, ha="right")

    # ── KPI tiles ──
    ret = d["net"] / (d["entry_val"] + d["buy_chg"]["total"]) * 100
    tiles = [("ENTRY", f"{d['entry']:.2f}", C_ENT), ("EXIT", f"{d['exit']:.2f}", C_EXIT),
             ("QTY", f"{d['qty']}", C_SIG), ("RETURN", f"{ret:+.2f}%", acc)]
    tw = (W - 72 - 3 * 18) / 4
    for i, (lab, val, col) in enumerate(tiles):
        x = 36 + i * (tw + 18)
        rbox(x, 358, tw, 122, PANEL, r=18, z=2)
        rbox(x + 18, 366, tw - 36, 7, col, r=3, z=3)
        T(x + tw / 2, 404, lab, 5.4, MUTED, "bold", "center")
        T(x + tw / 2, 448, val, 9.5, col, "bold", "center")

    def section(y0, col, num, title, rows, h_row=52):
        h = 84 + h_row * len(rows)
        rbox(36, y0, W - 72, h, PANEL, r=20, z=2)
        rbox(36, y0 + 18, 8, h - 36, col, r=4, z=3)
        ax.add_patch(Circle((88, y0 + 42), 21, fc=col, zorder=4))
        T(88, y0 + 42, str(num), 6.6, BG, "bold", "center")
        T(122, y0 + 42, title.upper(), 6.8, col, "bold")
        y = y0 + 84 + h_row / 2 - 6
        for i, r in enumerate(rows):
            lab, val = r[0], r[1]
            vc = r[2] if len(r) > 2 else TXT
            wt = r[3] if len(r) > 3 else "normal"
            if i % 2 == 0:
                rbox(58, y - h_row / 2 + 4, W - 116, h_row - 8, PANEL2, r=12, z=3)
            T(80, y, lab, 6.2, MUTED)
            if wt == "pill":
                pw = 40 + 11.5 * len(val)
                rbox(W - 80 - pw, y - 19, pw, 38, vc, r=19, z=4)
                T(W - 80 - pw / 2, y, val, 5.8, BG, "bold", "center")
            else:
                T(W - 80, y, val, 6.6, vc, wt, "right")
            y += h_row
        return y0 + h + 22

    reason, rcol = {"SL": ("STOP-LOSS HIT", RED), "TRAIL": ("TRAIL AFTER TARGET", GREEN),
                    "15:20": ("DAY-END EXIT", GOLD)}.get(d["why"], (str(d["why"]), GOLD))
    b, s_ = d["buy_chg"], d["sell_chg"]
    y = 504
    y = section(y, C_SIG, 1, "Signal confirmation", [
        ("Trigger  →  Target", f"{d['trig']}  →  {d['tgt']}"),
        ("Confirmation candle (5m)", f"{d.get('conf_t') or '-'}  ·  close {f2(d.get('conf_close'))}"),
        ("Previous candle close", f"{f2(d.get('prev_close'))}  (≤ {d['trig']})"),
        ("LTP at signal", f2(d.get('sig_ltp'))),
    ])
    y = section(y, C_ENT, 2, "Entry", [
        ("Time  ·  Price", f"{d['entry_t']}  ·  {d['entry']:.2f}"),
        ("Quantity", f"{d['lots']} lot × {d['lot']} = {d['qty']}"),
        ("Premium (fund used)", rs(d["entry_val"])),
        ("Buy charges", rs(b["total"])),
        ("Total deployed", rs(d["entry_val"] + b["total"]), C_ENT, "bold"),
        ("Stop-loss 18%  ·  Highest seen", f"{f2(d.get('sl'))}  ·  {f2(d.get('peak'))}"),
    ])
    y = section(y, C_EXIT, 3, "Exit", [
        ("Time  ·  Price", f"{d['exit_t']}  ·  {d['exit']:.2f}"),
        ("Exit reason", reason, rcol, "pill"),
        ("Exit value", rs(d["exit_val"])),
        (f"Sell charges (STT {s_['stt']:.2f})", rs(s_["total"])),
    ])
    y = section(y, acc, 4, "Result", [
        ("Gross P&L", rs(d["gross"], True), GREEN if d["gross"] >= 0 else RED, "bold"),
        ("Brokerage + exchange + GST", rs(b["brok"] + s_["brok"] + b["txn"] + s_["txn"] + b["gst"] + s_["gst"])),
        ("STT + stamp + SEBI", rs(s_["stt"] + b["stamp"] + b["sebi"] + s_["sebi"])),
        ("Total charges", rs(d["chg"]), GOLD),
        ("Net P&L", rs(d["net"], True), acc, "bold"),
    ])
    y = section(y, C_FUND, 5, "Fund", [
        ("Starting capital", rs(d["start"])),
        (f"Today · {d['day_trades']} closed · gross", rs(d["day_gross"], True)),
        (f"Today · charges", rs(d["day_chg"]), GOLD),
        ("Realised P&L so far (net)", rs(d["total_pnl"], True), GREEN if d["total_pnl"] >= 0 else RED, "bold"),
        ("Fund now", rs(d["fund_now"]), WHITE, "bold"),
        ("In open trades", rs(d["locked"])),
    ])
    # available banner (gradient violet)
    bh = 116
    im2 = ax.imshow(np.linspace(0, 1, 256).reshape(1, -1), extent=[36, W - 36, y + bh, y],
                    cmap=LinearSegmentedColormap.from_list("v", ["#7c3aed", "#c084fc"]), aspect="auto", zorder=2)
    clip2 = FancyBboxPatch((36, y), W - 72, bh, boxstyle="round,pad=0,rounding_size=22", fc="none", ec="none")
    ax.add_patch(clip2); im2.set_clip_path(clip2)
    T(70, y + bh / 2, "AVAILABLE FOR NEXT ENTRY", 7.0, WHITE, "bold")
    T(W - 70, y + bh / 2, rs(d["available"]), 12.0, WHITE, "bold", "right")
    end = y + bh + 70
    T(W / 2, end - 30, "Charges per Angel One pricing (Options): brokerage Rs 20/order · STT 0.15% sell · GST 18%",
      4.9, MUTED, ha="center")
    ax.set_ylim(end, 0)
    fig.set_size_inches(W / DPI, end / DPI)
    fig.savefig(path, dpi=DPI, facecolor=BG, pil_kwargs={"quality": 95})
    plt.close(fig)
    return path
