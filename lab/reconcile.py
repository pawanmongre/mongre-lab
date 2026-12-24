# -*- coding: utf-8 -*-
"""Paper vs backtest milaan: archive ke 1-minute data par live trader ke niyam chala kar
aaj ke asli paper trades se trade-by-trade tulna.
python lab/reconcile.py arch/archive 2026-12-24
"""
import csv, gzip, json, os, sys
from collections import defaultdict
from datetime import datetime, timedelta

LEVELS = [(85, 95), (95, 103), (110, 120), (130, 145), (145, 165)]
SEG = {"NIFTY": "NFO", "SENSEX": "BFO"}
TXN = {"NFO": 0.000355299, "BFO": 0.000325}; IPFT = {"NFO": 1e-9, "BFO": 0.0}
CAP, SLP, BUF, CHASE, TRAIL = 50000.0, float(os.getenv("SL", "0.18")), 0.5, 5.0, 1.0
LOT = {"NIFTY": 65, "SENSEX": 20}
LF15 = os.getenv("LF15") == "1"
TOOTA_FROM = os.getenv("TOOTA_FROM", "00:00")   # "level toota" niyam kab se laga (24 Dec: 11:09)
LTPW = float(os.getenv("LTPW", "0.75"))        # scan ~45s baad: 1m candle ka open + 0.75*(close-open)


def chg(seg, side, v):
    t = v * TXN[seg]; se = v * 1e-6; ip = v * IPFT[seg]
    return 20 + t + se + ip + 0.18 * (20 + t + se + ip) + (v * 0.0015 if side == "S" else v * 0.00003)


def load(arch, day):
    by = defaultdict(list); info = {}
    with gzip.open(os.path.join(arch, day, "candles_1m.csv.gz"), "rt") as f:
        for r in csv.DictReader(f):
            k = {"t": r["t"][11:16], "o": float(r["o"]), "h": float(r["h"]), "l": float(r["l"]), "c": float(r["c"])}
            by[r["sym"]].append(k)
            if r["sym"] not in info:
                info[r["sym"]] = r
    return by, info


def five(m1):
    b = defaultdict(list)
    for k in m1:
        hh, mm = int(k["t"][:2]), int(k["t"][3:])
        s = (hh * 60 + mm) // 5 * 5
        b[f"{s // 60:02d}:{s % 60:02d}"].append(k)
    return [{"t": t, "o": v[0]["o"], "h": max(x["h"] for x in v), "l": min(x["l"] for x in v), "c": v[-1]["c"]}
            for t, v in sorted(b.items())]


def add(t, m):
    d = datetime.strptime(t, "%H:%M") + timedelta(minutes=m); return d.strftime("%H:%M")


def universe(by, info, meta):
    out = []
    for m, mi in meta["markets"].items():
        exp = mi["expiries"][0]
        sp = by.get(m + "-SPOT") or []
        spot = sp[0]["o"] if sp else mi["spot_close"]
        ks = sorted({float(r["strike"]) for s, r in info.items() if r["expiry"] == exp and s.startswith(m) and r["cp"]})
        if not ks: continue
        atm = min(ks, key=lambda k: abs(k - spot)); i = ks.index(atm); keep = set(ks[max(0, i - 10): i + 11])
        out += [s for s, r in info.items() if r["expiry"] == exp and r["cp"] and float(r["strike"]) in keep and s.startswith(m)]
    return out


def simulate(by, syms):
    sig = []
    for s in syms:
        m1 = by[s]; c5 = five(m1); idx = {k["t"]: i for i, k in enumerate(m1)}
        for j in range(1, len(c5)):
            k, prev = c5[j], c5[j - 1]["c"]
            end = add(k["t"], 5)
            if not ("09:20" <= end <= "15:10"): continue
            for trig, tgt in LEVELS:
                if k["c"] > trig and prev <= trig and k["c"] < tgt:
                    i0 = idx.get(end)
                    if i0 is None: continue
                    sig.append((end, s, trig, tgt, k["c"], i0))
    sig.sort()
    trades, skips, busy = [], defaultdict(int), {}
    realized, openp = 0.0, []
    for end, s, trig, tgt, close, i0 in sig:
        if busy.get((s, trig), "00:00") > end: skips["pehle se khula"] += 1; continue
        m1 = by[s]; ltp = round(m1[i0]["o"] + LTPW * (m1[i0]["c"] - m1[i0]["o"]), 2)
        if ltp >= tgt or ltp > close + CHASE: skips["der ho gayi"] += 1; continue
        if ltp < trig and end >= TOOTA_FROM[:5]: skips["level toota"] += 1; continue
        mk = "NIFTY" if s.startswith("NIFTY") else "SENSEX"; seg = SEG[mk]
        e = round(ltp + BUF, 2)
        still = []
        for o in openp:
            if o["out"] <= end: realized += o["net"]
            else: still.append(o)
        openp = still
        usable = CAP + realized - sum(o["cost"] for o in openp)
        lots = next((n for n in (2, 1) if usable >= e * LOT[mk] * n + chg(seg, "B", e * LOT[mk] * n)), 0)
        if not lots: skips["fund kam"] += 1; continue
        q = LOT[mk] * lots; sl = e * (1 - SLP); hit, peak, px, why, jx = False, None, None, None, None
        lf_seen = set()
        for j in range(i0 + 1, len(m1)):
            c = m1[j]
            if c["t"] >= "15:20": px, why, jx = c["o"], "15:20", j; break
            if c["l"] <= sl: px, why, jx = min(sl, c["o"]), "SL", j; break
            if hit:
                ts = max(tgt - TRAIL, peak - TRAIL)
                if c["l"] <= ts: px, why, jx = min(ts, c["o"]), "TRAIL", j; break
                peak = max(peak, c["h"]); continue
            if c["h"] >= tgt: hit, peak = True, c["h"]; continue
            if LF15:
                hh, mm = int(c["t"][:2]), int(c["t"][3:])
                if (hh * 60 + mm + 1) % 15 == 0 and c["t"] not in lf_seen:   # 15m candle ka aakhri minute
                    lf_seen.add(c["t"])
                    if c["c"] < trig: px, why, jx = m1[j + 1]["c"] if j + 1 < len(m1) else c["c"], "LEVEL FAIL", j + 1; break
        if px is None: px, why, jx = m1[-1]["c"], "END", len(m1) - 1
        bc = chg(seg, "B", e * q); net = (px - e) * q - bc - chg(seg, "S", px * q)
        out_t = m1[min(jx, len(m1) - 1)]["t"]
        busy[(s, trig)] = out_t
        openp.append({"out": out_t, "net": net, "cost": e * q + bc})
        trades.append(dict(s=s, lv=f"{trig}->{tgt}", e_t=end, x_t=out_t, e=e, x=round(px, 2), q=q, why=why, net=round(net, 2)))
    return trades, skips


def main():
    arch, day = sys.argv[1], sys.argv[2]
    meta = json.load(open(os.path.join(arch, day, "meta.json")))
    by, info = load(arch, day)
    syms = universe(by, info, meta)
    sim, skips = simulate(by, syms)
    pt = os.path.join(arch, day, "paper_trades.json")
    paper = json.load(open(pt))["closed"] if os.path.exists(pt) else []
    print(f"DIN {day} | universe {len(syms)} contract | SIM trades {len(sim)} NET {sum(t['net'] for t in sim):.2f} | "
          f"PAPER trades {len(paper)} NET {sum(float(t.get('net', 0)) for t in paper):.2f} | sim skips {dict(skips)}")
    used = set(); matched = []
    for p in paper:
        best = None
        for i, s in enumerate(sim):
            if i in used or s["s"] != p.get("s") or s["lv"] != p.get("lv"): continue
            dt = abs((datetime.strptime(s["e_t"], "%H:%M") - datetime.strptime(str(p.get("e_t"))[:5], "%H:%M")).total_seconds())
            if dt <= 600 and (best is None or dt < best[0]): best = (dt, i)
        if best: used.add(best[1]); matched.append((p, sim[best[1]]))
        else: print("SIRF PAPER", p.get("e_t"), p.get("s"), p.get("lv"), p.get("in"), "->", p.get("out"), p.get("why"), p.get("net"))
    for i, s in enumerate(sim):
        if i not in used: print("SIRF SIM", s["e_t"], s["s"], s["lv"], s["e"], "->", s["x"], s["why"], s["net"])
    for p, s in matched:
        print(f"MILA {p.get('s')} {p.get('lv')} | paper {str(p.get('e_t'))[:5]} {p.get('in')}->{p.get('out')} {p.get('why')} {p.get('net')} "
              f"| sim {s['e_t']} {s['e']}->{s['x']} {s['why']} {s['net']}")
    pm = sum(float(p.get("net", 0)) for p, _ in matched); sm = sum(s["net"] for _, s in matched)
    print(f"SAAR mile {len(matched)} | sirf paper {len(paper) - len(matched)} | sirf sim {len(sim) - len(matched)} | "
          f"mile hue trade NET: paper {pm:.2f} sim {sm:.2f}")


if __name__ == "__main__":
    main()
