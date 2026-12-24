# -*- coding: utf-8 -*-
"""Live trader ke asli niyam par backtest + naye variant.
BASE: levels 85-95..145-165, signal = 5m close trigger ke upar (pichhla <= trigger) aur target ke neeche,
entry = close + 0.50, SL 18% (touch), target ke baad 1pt trail, 09:20-15:10 entry, 15:20 sab band,
50k roz, 2 lot (fund kam to 1), Angel ke asli charges.
Variant:
  ROOM x / ROOM p%  : entry tabhi jab target tak kam se kam x point / level chaudai ka p% bacha ho
  BE_HALF           : target ka aadha raasta chhua to SL entry+0.5
  BE_NEXT           : entry ke baad pehli candle entry ke upar close -> SL entry+0.5 (Pawan ka idea)
  BE_5              : +5 pt chhua to SL entry+0.5
  LOCK50            : +4 pt ke baad SL = entry + MFE ka 50%
  F1                : candle trigger ke neeche close -> exit (18% SL bhi)
  F2                : F1 + wapas upar close par dobara entry (max 2 baar)
"""
import os, sys, time
from datetime import datetime, timedelta
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import pandas as pd
import level_tracker as L
import instruments

LEVELS = [(85, 95), (95, 103), (110, 120), (130, 145), (145, 165)]
LOT = {"NIFTY": 65, "SENSEX": 20}
SEG = {"NIFTY": "NFO", "SENSEX": "BFO"}
CAP, SLP, BUF = 50000.0, 0.18, 0.5
LIVEU = os.getenv("BT_LIVEU") == "1"   # live jaisa: sirf nearest expiry, ATM +-10
TXN = {"NFO": 0.000355299, "BFO": 0.000325}; IPFT = {"NFO": 1e-9, "BFO": 0.0}


def chg(seg, side, v):
    t = v * TXN[seg]; se = v * 1e-6; ip = v * IPFT[seg]
    return 20 + t + se + ip + 0.18 * (20 + t + se + ip) + (v * 0.0015 if side == "S" else v * 0.00003)


def collect():
    c = instruments.load(); n = L.now(); today = n.date().isoformat()
    out = []
    for m in L.MARKETS:
        spot = None
        for a in range(5):
            try:
                spot, _, _ = L.chain(m); break
            except Exception as ex:
                print("chain retry", str(ex)[:80]); time.sleep(6)
        if spot is None:
            ex_, tk = instruments.index_token(m)
            spot = L.candles_today(tk, ex_, n - timedelta(days=5), n)[-1]["c"]
        opts = [o for o in c["options"] if o["n"] == m]
        exps = sorted({datetime.strptime(o["e"], "%d%b%Y").date() for o in opts
                       if datetime.strptime(o["e"], "%d%b%Y").date() >= n.date()})[:1 if LIVEU else 2]
        for e in exps:
            ch = [o for o in opts if datetime.strptime(o["e"], "%d%b%Y").date() == e]
            ks = sorted({o["k"] for o in ch}); atm = min(ks, key=lambda k: abs(k - spot)); i = ks.index(atm)
            W_ = 10 if LIVEU else 15
            keep = set(ks[max(0, i - W_): i + W_ + 1])
            for o in [x for x in ch if x["k"] in keep]:
                cs = L.candles_today(o["t"], o["x"], n - timedelta(days=60), n)
                time.sleep(1.0)
                byday = {}
                for k in cs:
                    byday.setdefault(k["t"][:10], []).append(k)
                for d, lst in byday.items():
                    if len(lst) >= 10 and d != today:
                        out.append((m, f"{o['t']}", d, lst))
        print(m, "contract-days", len(out), flush=True)
    return out


def hm(t):
    return t[11:16]


def run_contract(m, d, cs, V):
    """ek contract ek din: saare trade (entry_t, exit_t, entry, exit, trig)."""
    res = []
    last = max(i for i, k in enumerate(cs) if hm(k["t"]) <= "15:15")
    for trig, tgt in LEVELS:
        busy_till, reent = -1, 0
        for i in range(1, last + 1):
            k = cs[i]
            if i <= busy_till or not ("09:15" <= hm(k["t"]) <= "15:05"):
                continue
            prev = cs[i - 1]["c"]
            if not (k["c"] > trig and prev <= trig and k["c"] < tgt):
                continue
            if V.get("reent") is not None and res and any(r[4] == trig for r in res):
                if reent >= V["reent"]:
                    continue
                reent += 1
            elif V.get("reent") is None and any(r[4] == trig for r in res) and V.get("F"):
                continue      # F1: invalidation ke baad us level par dobara nahi
            e = k["c"] + BUF
            room = tgt - e
            if room <= 0:
                continue
            if V.get("room") and room < V["room"]:
                continue
            if V.get("roomp") and room < V["roomp"] * (tgt - trig):
                continue
            sl = e * (1 - SLP); hit, peak, mfe_hi = False, None, e
            px, j = None, last
            for j in range(i + 1, last + 1):
                c = cs[j]
                if c["l"] <= sl:
                    px = min(sl, c["o"]); break
                if hit:
                    ts = max(tgt - 1, peak - 1)
                    if c["l"] <= ts:
                        px = min(ts, c["o"]); break
                    peak = max(peak, c["h"]); continue
                if c["h"] >= tgt:
                    hit, peak = True, c["h"]; continue
                mfe_hi = max(mfe_hi, c["h"])
                if V.get("F") and c["c"] < trig:
                    px = c["c"]; break
                # SL upar khiskana (agli candle se lagu)
                if V.get("be") == "half" and mfe_hi >= e + room / 2: sl = max(sl, e + 0.5)
                if V.get("be") == "next" and j == i + 1 and c["c"] > e: sl = max(sl, e + 0.5)
                if V.get("be") == "p5" and mfe_hi >= e + 5: sl = max(sl, e + 0.5)
                if V.get("be") == "lock50" and mfe_hi >= e + 4: sl = max(sl, e + 0.5 * (mfe_hi - e))
            if px is None:
                px = cs[last]["c"]
            res.append((k["t"], cs[j]["t"], e, px, trig, m))
            busy_till = j
    return res


def evaluate(data, V):
    tr = []
    for m, tok, d, cs in data:
        for t_in, t_out, e, px, trig, mm in run_contract(m, d, cs, V):
            tr.append(dict(d=d, m=mm, tin=t_in, tout=t_out, e=e, px=px, q=LOT[mm], seg=SEG[mm]))
    B = pd.DataFrame(tr).sort_values(["tin", "m", "e"]).reset_index(drop=True)
    days = sorted({x[2] for x in data})
    rows, byd = [], {}
    for d in days:
        g = B[B.d == d]; realized, openp = 0.0, []
        for r in g.itertuples():
            still = []
            for o in openp:
                if o["tout"] <= r.tin: realized += o["net"]
                else: still.append(o)
            openp = still
            usable = CAP + realized - sum(o["cost"] for o in openp)
            for lots in (2, 1):
                qq = r.q * lots; bc = chg(r.seg, "B", r.e * qq); cost = r.e * qq + bc
                if usable >= cost:
                    net = (r.px - r.e) * qq - bc - chg(r.seg, "S", r.px * qq)
                    openp.append(dict(tout=r.tout, net=net, cost=cost))
                    rows.append(dict(d=d, m=r.m, net=net, chg=bc + chg(r.seg, "S", r.px * qq))); break
        byd[d] = sum(x["net"] for x in rows if x["d"] == d)
    if V.get("_days"):
        for d in days:
            dd = [r for r in rows if r["d"] == d]
            print(f"DAY|{V['_days']}|{d}|trades {len(dd)}|NET {byd[d]:.2f}", flush=True)
    x = pd.DataFrame(rows); s = pd.Series(byd); eq = s.cumsum()
    cut = int(len(days) * 0.6)
    w, l = x[x.net > 0], x[x.net <= 0]
    return dict(n=len(x), win=round(100 * len(w) / max(1, len(x)), 1), net=x.net.sum(), chg=x.chg.sum(),
                avgw=w.net.mean() if len(w) else 0, avgl=l.net.mean() if len(l) else 0,
                pos=f"{int((s > 0).sum())}/{len(s)}", worst=s.min(), dd=float((eq.cummax() - eq).max()),
                learn=s.iloc[:cut].sum(), test=s.iloc[cut:].sum(), days=len(days))


def main():
    t0 = time.time()
    data = collect()
    days = sorted({x[2] for x in data})
    print(f"DATA contract-days {len(data)} | DAYS {len(days)} {days[0]} -> {days[-1]} | fetch {time.time()-t0:.0f}s", flush=True)
    VARS = {"BASE (abhi wala)": {"_days": "BASE"}}
    for x in (2, 3, 4, 5): VARS[f"ROOM >= {x} pt"] = {"room": x, **({"_days": "ROOM4"} if x == 4 else {})}
    for p in (0.3, 0.4, 0.5): VARS[f"ROOM >= {int(p*100)}% chaudai"] = {"roomp": p}
    VARS.update({"BE_HALF": {"be": "half"}, "BE_NEXT": {"be": "next"}, "BE_5": {"be": "p5"}, "LOCK50": {"be": "lock50"},
                 "F1 trigger-neeche-close exit": {"F": 1}, "F2 F1 + 2 re-entry": {"F": 1, "reent": 2}})
    res = {}
    for name, V in VARS.items():
        res[name] = evaluate(data, V); pr(name, res[name])
    # combos: har ROOM ke saath har BE
    for rn in ("ROOM >= 3 pt", "ROOM >= 4 pt", "ROOM >= 40% chaudai"):
        for bn in ("BE_HALF", "BE_NEXT", "BE_5", "LOCK50", "F1 trigger-neeche-close exit", "F2 F1 + 2 re-entry"):
            V = dict(VARS[rn]); V.pop("_days", None); V.update(VARS[bn]); nm = f"{rn} + {bn}"
            res[nm] = evaluate(data, V); pr(nm, res[nm])
    print("DONE", f"{time.time()-t0:.0f}s")


def pr(n, r):
    print(f"RES|{n}|trades {r['n']}|win% {r['win']}|NET {r['net']:.2f}|charges {r['chg']:.2f}|perday {r['net']/r['days']:.2f}|"
          f"avgwin {r['avgw']:.2f}|avgloss {r['avgl']:.2f}|posdays {r['pos']}|worstday {r['worst']:.2f}|DD {r['dd']:.2f}|"
          f"learn {r['learn']:.2f}|test {r['test']:.2f}", flush=True)


if __name__ == "__main__":
    main()
