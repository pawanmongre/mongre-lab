# -*- coding: utf-8 -*-
"""Exit research (1-minute data). Entry = live trader ke niyam (5m close level ke upar, LTP check, chase 5,
level toota skip, 50k fund, 2/1 lot, 18% hard SL, 15m level-fail). Sirf EXIT ka tareeka badalta hai.
Data: abhi chal rahe contracts ke pichhle ~30 din ke 1-minute candles (Angel limit), archive me save bhi.
"""
import csv, gzip, json, os, sys, time
from collections import defaultdict
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

LEVELS = [(85, 95), (95, 103), (110, 120), (130, 145), (145, 165)]
SEG = {"NIFTY": "NFO", "SENSEX": "BFO"}; LOT = {"NIFTY": 65, "SENSEX": 20}
TXN = {"NFO": 0.000355299, "BFO": 0.000325}; IPFT = {"NFO": 1e-9, "BFO": 0.0}
CAP, SLP, BUF, CHASE = 50000.0, 0.18, 0.5, 5.0
WIN = [os.getenv("WIN_A", "09:20"), os.getenv("WIN_B", "15:10")]
ONLY = os.getenv("ONLY", "")
FILTER = None   # research: f(day, market, end, "CE"/"PE") -> bool


def chg(seg, side, v):
    t = v * TXN[seg]; se = v * 1e-6; ip = v * IPFT[seg]
    return 20 + t + se + ip + 0.18 * (20 + t + se + ip) + (v * 0.0015 if side == "S" else v * 0.00003)


# ---------------- data ----------------
def fetch(out_dir):
    import fetch_angel, instruments
    import level_tracker as L
    sc = None
    for k in range(8):
        try:
            fetch_angel._SESSION["sc"] = None; sc = fetch_angel.login(); break
        except Exception as e:
            print("login retry", k, str(e)[:50]); time.sleep(5 + 5 * k)
    c = instruments.load(force=True); n = L.now()
    frm = (n - timedelta(days=29)).strftime("%Y-%m-%d 09:15"); to = n.strftime("%Y-%m-%d 15:30")
    rows = []
    for m in L.MARKETS:
        ex, tk = instruments.index_token(m)
        r = sc.getMarketData("LTP", {ex: [tk]}); spot = float(r["data"]["fetched"][0]["ltp"]); time.sleep(1)
        opts = [o for o in c["options"] if o["n"] == m]
        exps = sorted({datetime.strptime(o["e"], "%d%b%Y").date() for o in opts
                       if datetime.strptime(o["e"], "%d%b%Y").date() >= n.date()})[:2]
        for e in exps:
            ch = [o for o in opts if datetime.strptime(o["e"], "%d%b%Y").date() == e]
            ks = sorted({o["k"] for o in ch}); atm = min(ks, key=lambda k: abs(k - spot)); i = ks.index(atm)
            keep = set(ks[max(0, i - 15): i + 16])
            for o in [x for x in ch if x["k"] in keep]:
                data = None
                for a in range(6):
                    try:
                        r = sc.getCandleData({"exchange": o["x"], "symboltoken": o["t"], "interval": "ONE_MINUTE",
                                              "fromdate": frm, "todate": to})
                        if r and r.get("status"):
                            data = r.get("data") or []; break
                    except Exception as ex_:
                        print("retry", str(ex_)[:50])
                    time.sleep(2.5 * (a + 1))
                time.sleep(0.5)
                for x in data or []:
                    rows.append([o["s"], m, str(x[0])[:16].replace("T", " "), *x[1:5]])
        print(m, "rows", len(rows), flush=True)
    os.makedirs(out_dir, exist_ok=True)
    fn = os.path.join(out_dir, f"backfill_1m_{n:%Y-%m-%d}.csv.gz")
    with gzip.open(fn, "wt", newline="") as f:
        w = csv.writer(f); w.writerow(["sym", "m", "t", "o", "h", "l", "c"]); w.writerows(rows)
    return fn


def load(fn):
    by = defaultdict(list)
    with gzip.open(fn, "rt") as f:
        for r in csv.DictReader(f):
            by[(r["t"][:10], r["sym"], r["m"])].append(
                {"t": r["t"][11:16], "o": float(r["o"]), "h": float(r["h"]), "l": float(r["l"]), "c": float(r["c"])})
    for v in by.values():
        v.sort(key=lambda k: k["t"])
    return by


def five(m1):
    b = defaultdict(list)
    for k in m1:
        hh, mm = int(k["t"][:2]), int(k["t"][3:]); s = (hh * 60 + mm) // 5 * 5
        b[f"{s // 60:02d}:{s % 60:02d}"].append(k)
    return [{"t": t, "c": v[-1]["c"]} for t, v in sorted(b.items())]


def add(t, m):
    return (datetime.strptime(t, "%H:%M") + timedelta(minutes=m)).strftime("%H:%M")


# ---------------- exit models ----------------
def run_exit(m1, i0, e, trig, tgt, mode, lf=True):
    """return list of (fraction, price, j) sells."""
    sl = e * (1 - SLP); hit = False; peak = None; pc = None; done = 0.0; out = []
    lf_seen = set()
    for j in range(i0 + 1, len(m1)):
        c = m1[j]
        if c["t"] >= "15:20":
            out.append((1 - done, c["o"], j)); return out
        if c["l"] <= sl:
            out.append((1 - done, min(sl, c["o"]), j)); return out
        if not hit:
            if c["h"] >= tgt:
                hit = True; peak = c["h"]; pc = c["c"]
                if mode == "tgt":
                    out.append((1.0, max(tgt, c["o"]), j)); return out
                if mode == "half":
                    out.append((0.5, max(tgt, c["o"]), j)); done = 0.5; sl = max(sl, e + 0.5)
                if mode.startswith("tk"):         # tgt+k limit, target chhoone ke baad SL entry par
                    sl = max(sl, e + 0.5)
                    k = float(mode[2:])
                    if c["h"] >= tgt + k:
                        out.append((1.0, tgt + k, j)); return out
                if mode.startswith("lock"):       # target chhoote hi SL = target - x
                    sl = max(sl, tgt - float(mode[4:]))
                continue
            if lf:
                hh, mm = int(c["t"][:2]), int(c["t"][3:])
                if (hh * 60 + mm + 1) % 15 == 0 and c["t"] not in lf_seen:
                    lf_seen.add(c["t"])
                    if c["c"] < trig:
                        nx = m1[j + 1]["o"] if j + 1 < len(m1) else c["c"]
                        out.append((1 - done, nx, j + 1)); return out
            continue
        # target ke baad
        if mode == "trail1":
            ts = max(tgt - 1, peak - 1)
            if c["l"] <= ts: out.append((1 - done, min(ts, c["o"]), j)); return out
            peak = max(peak, c["h"])
        elif mode.startswith("tt"):               # touch trail X pt
            x = float(mode[2:]); ts = max(tgt - x, peak - x)
            if c["l"] <= ts: out.append((1 - done, min(ts, c["o"]), j)); return out
            peak = max(peak, c["h"])
        elif mode.startswith("tc"):               # 1-min CLOSE trail X pt (close par becho)
            x = float(mode[2:])
            if c["c"] < max(tgt, pc) - x: out.append((1 - done, c["c"], j)); return out
            pc = max(pc, c["c"])
        elif mode == "half":                      # baaki aadha: 1-min close 3 pt neeche ya tgt+8
            if c["h"] >= tgt + 8: out.append((0.5, tgt + 8, j)); return out
            if c["c"] < max(tgt, pc) - 3: out.append((0.5, c["c"], j)); return out
            pc = max(pc, c["c"])
        elif mode.startswith("tk"):
            k = float(mode[2:])
            if c["h"] >= tgt + k: out.append((1.0, tgt + k, j)); return out
        elif mode.startswith("lock"):
            x = float(mode[4:])
            if c["c"] < max(tgt, pc) - x - 2: out.append((1 - done, c["c"], j)); return out
            pc = max(pc, c["c"])
    out.append((1 - done, m1[-1]["c"], len(m1) - 1)); return out


def simulate(by, mode, lf=True):
    days = sorted({k[0] for k in by})
    res = {}
    for d in days:
        sig = []
        for (dd, s, m), m1 in by.items():
            if dd != d or len(m1) < 30 or (ONLY and m != ONLY): continue
            c5 = five(m1); idx = {k["t"]: i for i, k in enumerate(m1)}
            for j in range(1, len(c5)):
                k, prev = c5[j], c5[j - 1]["c"]; end = add(k["t"], 5)
                if not (WIN[0] <= end <= WIN[1]): continue
                for trig, tgt in LEVELS:
                    if k["c"] > trig and prev <= trig and k["c"] < tgt and end in idx and (FILTER is None or FILTER(d, m, end, s[-2:])):
                        sig.append((end, s, m, trig, tgt, k["c"], idx[end]))
        sig.sort()
        realized, openp, busy, tr = 0.0, [], {}, []
        for end, s, m, trig, tgt, close, i0 in sig:
            if busy.get((s, trig), "00:00") > end: continue
            m1 = by[(d, s, m)]; b = m1[i0]; ltp = b["o"] + 0.75 * (b["c"] - b["o"])
            if ltp >= tgt or ltp > close + CHASE or ltp < trig: continue
            seg = SEG[m]; e = round(ltp + BUF, 2)
            still = []
            for o in openp:
                if o["out"] <= end: realized += o["net"]
                else: still.append(o)
            openp = still
            usable = CAP + realized - sum(o["cost"] for o in openp)
            lots = next((n for n in (2, 1) if usable >= e * LOT[m] * n * 1.003 + 25), 0)
            if not lots: continue
            q = LOT[m] * lots
            md = "tgt" if (mode == "half" and lots == 1) else mode
            sells = run_exit(m1, i0, e, trig, tgt, md, lf)
            bc = chg(seg, "B", e * q); net = -bc
            for fr, px, j in sells:
                qq = q * fr; net += (px - e) * qq - chg(seg, "S", px * qq)
            jx = min(sells[-1][2], len(m1) - 1); out_t = m1[jx]["t"]
            busy[(s, trig)] = out_t
            openp.append({"out": out_t, "net": net, "cost": e * q + bc})
            tr.append(net)
        res[d] = tr
    return res


def report(name, res):
    allt = [x for v in res.values() for x in v]; dn = {d: sum(v) for d, v in res.items()}
    days = sorted(dn); cut = len(days) // 2
    w = [x for x in allt if x > 0]; l = [x for x in allt if x <= 0]
    print(f"RES|{name}|days {len(days)}|trades {len(allt)}|win% {100 * len(w) / max(1, len(allt)):.1f}|NET {sum(allt):.2f}|"
          f"perday {sum(allt) / max(1, len(days)):.2f}|avgwin {sum(w) / max(1, len(w)):.2f}|avgloss {sum(l) / max(1, len(l)):.2f}|"
          f"exp/trade {sum(allt) / max(1, len(allt)):.2f}|posdays {sum(1 for v in dn.values() if v > 0)}/{len(dn)}|"
          f"worst {min(dn.values()):.2f}|first-half {sum(dn[d] for d in days[:cut]):.2f}|second-half {sum(dn[d] for d in days[cut:]):.2f}", flush=True)
    return dn


def main():
    out_dir = sys.argv[1] if len(sys.argv) > 1 else "arch/archive"
    fn = os.getenv("BACKFILL") or fetch(out_dir)
    by = load(fn)
    days = sorted({k[0] for k in by}); print("DAYS", len(days), days[0], "->", days[-1], "contracts", len({k[1] for k in by}))
    modes = [("trail1 (abhi wala, sirf tulna)", "trail1"), ("target par poora becho", "tgt"),
             ("target+2 limit", "tk2"), ("target+4 limit", "tk4"), ("target+6 limit", "tk6"),
             ("touch trail 3pt", "tt3"), ("touch trail 5pt", "tt5"),
             ("1m-close trail 2pt", "tc2"), ("1m-close trail 3pt", "tc3"), ("1m-close trail 5pt", "tc5"),
             ("aadha target + aadha trail", "half"), ("target ke baad SL tgt-2, close trail", "lock2")]
    for nm, md in modes:
        report(nm + " | LF15 on", simulate(by, md, True))
    for nm, md in modes[:3]:
        report(nm + " | LF15 off", simulate(by, md, False))
    print("DONE")


if __name__ == "__main__":
    main()
