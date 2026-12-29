# -*- coding: utf-8 -*-
"""
ROZ 15:30 KE BAAD KI JAANCH — P85 niyam (NIFTY + SENSEX) ne aaj kya kiya, kya galat hua, kya sudhar sakte hain.
Sirf padhta hai: aaj ka 1-minute archive (archive_day.py ka) + GitHub PAPER bot ki state. Koi order nahi, koi API call nahi.

Niyam (laptop LIVE aur GitHub PAPER dono yahi):
  5m option candle level ke upar band (pichhla close level par/neeche, close < target), level 85->95 / 95->103,
  candle 09:20-09:50 ke beech band · entry agle minute ke open + 0.50 · CE sirf jab index aaj ke 1-min ausat ke upar, PE neeche
  SL 18% · +3 par stop +2, phir 1 point trail · 15:20 band (laptop LIVE 14:50) · 1 lot · Rs 15,000 · din ki seema Rs 2,000

Chalana: python lab/daily_review.py <archive_dir> [din]      -> <archive_dir>/<din>/review.md  + Telegram
"""
import os, sys, json, gzip, math
import pandas as pd
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import requests

ARCH = sys.argv[1] if len(sys.argv) > 1 else "archive"
DAY = sys.argv[2] if len(sys.argv) > 2 else sorted(d for d in os.listdir(ARCH) if d[:2] == "20" and len(d) == 10)[-1]
LOT = {"NIFTY": 65, "SENSEX": 20}
SEG = {"NIFTY": "NFO", "SENSEX": "BFO"}
LEVELS = [(85, 95), (95, 103)]
CAP, DAY_LOSS = 15000.0, 2000.0

# charges — live_trader.charges jaisa hi (wahan se copy taaki smartapi import na karna pade)
BROKERAGE, GST, SEBI, STT_SELL, STAMP_BUY = 20.0, 0.18, 10 / 1e7, 0.001, 0.00003
TXN = {"NFO": 0.0003503, "BFO": 0.000325}
try:
    import live_trader as _T
    BROKERAGE, GST, SEBI, STT_SELL, STAMP_BUY, TXN = _T.BROKERAGE, _T.GST, _T.SEBI, _T.STT_SELL, _T.STAMP_BUY, _T.TXN
    IPFT = getattr(_T, "IPFT", {})
    charges = _T.charges
except Exception:
    IPFT = {}
    def charges(seg, side, value):
        b = BROKERAGE; t = value * TXN.get(seg, TXN["NFO"]); se = value * SEBI; ip = value * IPFT.get(seg, 0.0)
        g = GST * (b + t + se + ip); stt = value * STT_SELL if side == "SELL" else 0.0; st = value * STAMP_BUY if side == "BUY" else 0.0
        return {"total": round(b + t + se + ip + g + stt + st, 2)}


def tick(x, up=False):
    f = math.ceil if up else math.floor
    return round(f(round(x / 0.05, 6)) * 0.05, 2)


def hm(t):
    return t.strftime("%H:%M")


# ───────────── data ─────────────
raw = pd.read_csv(os.path.join(ARCH, DAY, "candles_1m.csv.gz"))
raw["t"] = pd.to_datetime(raw["t"])
raw = raw[(raw.t.dt.time >= pd.Timestamp("09:15").time()) & (raw.t.dt.time < pd.Timestamp("15:30").time())]
spot = raw[raw.sym.str.endswith("-SPOT")].copy()
opt = raw[~raw.sym.str.endswith("-SPOT")].copy()
opt["m"] = opt.sym.str.startswith("NIFTY").map({True: "NIFTY", False: "SENSEX"})
near = opt.groupby("m").expiry.min().to_dict()
opt = opt[opt.expiry == opt.m.map(near)]
OP = {s: g.set_index("t").sort_index()[["o", "h", "l", "c"]] for s, g in opt.groupby("sym")}
META = {s: (g.m.iloc[0], g.cp.iloc[0], float(g.strike.iloc[0])) for s, g in opt.groupby("sym")}
spot["m"] = spot.sym.str.replace("-SPOT", "", regex=False)
spot = spot.sort_values("t")
spot["avg"] = spot.groupby("m")["c"].transform(lambda x: x.expanding().mean())
SP = {m: g.set_index("t")[["o", "c", "avg"]] for m, g in spot.groupby("m")}


def sim(sym, t0, fill, sl_pct=0.18, lock=3.0, trail=1.0, level_tgt=None, end="15:20", slip_out=0.0):
    """1-minute path par exit. Stop pehle (ek minute me dono = stop). lock=None -> level target par exit."""
    g = OP[sym]
    nx = g[g.index >= t0]
    sl = tick(fill * (1 - sl_pct)); tg = fill + lock if lock else None
    peak, hit, low = fill, False, fill
    for t, b in nx.iterrows():
        if t.time() >= pd.Timestamp(end).time():
            return dict(px=max(0.05, b.o - 1.0), why=end, tout=t, peak=peak, low=low, hit=hit)
        stop = max(tg - 1.0, peak - trail) if hit else sl
        if b.l <= stop:
            px = (stop if b.o >= stop else b.o) - slip_out
            low = min(low, b.l)
            return dict(px=max(0.05, px), why="TRAIL" if hit else "SL", tout=t, peak=peak, low=low, hit=hit)
        low = min(low, b.l)
        if b.h > peak:
            peak = b.h
        if lock is None and level_tgt and b.h >= level_tgt:
            return dict(px=level_tgt, why="TARGET", tout=t, peak=peak, low=low, hit=True)
        if lock and not hit and b.h >= tg:
            hit = True
    last = nx.iloc[-1] if len(nx) else None
    return dict(px=float(last.c) if last is not None else fill, why="END", tout=nx.index[-1] if len(nx) else t0, peak=peak, low=low, hit=hit)


def net_of(m, fill, px):
    q = LOT[m]
    c = charges(SEG[m], "BUY", fill * q)["total"] + charges(SEG[m], "SELL", px * q)["total"]
    return round((px - fill) * q - c, 2), round(c, 2)


# ───────────── saare signal (filter se pehle) ─────────────
sigs = []
for sym, g in OP.items():
    m, cp, k = META[sym]
    if len(g) < 30:
        continue
    c5 = g.resample("5min", origin="start_day", offset="9h15min").agg({"o": "first", "h": "max", "l": "min", "c": "last"}).dropna()
    for i in range(1, len(c5)):
        bar, prev = c5.iloc[i], c5.iloc[i - 1].c
        tclose = c5.index[i] + pd.Timedelta(minutes=5)
        if not (pd.Timestamp("09:20").time() <= tclose.time() <= pd.Timestamp("09:50").time()):
            continue
        for trig, tgt in LEVELS:
            if not (bar.c > trig and prev <= trig and bar.c < tgt):
                continue
            nx = g[g.index >= tclose]
            if nx.empty:
                continue
            ltp = float(nx.o.iloc[0])
            sp = SP.get(m)
            row = sp[sp.index <= tclose - pd.Timedelta(minutes=1)] if sp is not None else None
            spv, avg = (float(row.c.iloc[-1]), float(row.avg.iloc[-1])) if row is not None and len(row) else (None, None)
            up = None if spv is None else spv > avg
            dir_ok = None if up is None else ((cp == "CE") == up)
            late = None
            if ltp >= tgt:
                late = f"LTP {ltp:.2f} target {tgt} ke upar"
            elif ltp > bar.c + 5:
                late = f"LTP {ltp:.2f} close {bar.c:.2f} se {ltp - bar.c:.2f} point upar"
            elif ltp < trig:
                late = f"LTP {ltp:.2f} level {trig} ke neeche aa gaya"
            sigs.append(dict(t=tclose, sym=sym, m=m, cp=cp, k=k, trig=trig, tgt=tgt, close=float(bar.c), prev=float(prev),
                             ltp=ltp, spot=spv, avg=avg, dir_ok=dir_ok, late=late))
S = pd.DataFrame(sigs).sort_values(["t", "sym"]).reset_index(drop=True) if sigs else pd.DataFrame()


def spot_move(m, t, mins, cp):
    """Entry ke baad index kitna chala (trade ki disha me + / ulta -)."""
    sp = SP.get(m)
    if sp is None:
        return None
    a = sp[sp.index >= t]
    b = sp[sp.index >= t + pd.Timedelta(minutes=mins)]
    if a.empty or b.empty:
        return None
    d = float(b.c.iloc[0]) - float(a.o.iloc[0])
    return round(d if cp == "CE" else -d, 2)


def spot_during(m, t0, t1, cp):
    """Trade khule rehne tak index kitna chala (trade ki disha me +)."""
    sp = SP.get(m)
    if sp is None:
        return None
    a = sp[sp.index >= t0]; b = sp[sp.index <= t1]
    if a.empty or b.empty:
        return None
    d = float(b.c.iloc[-1]) - float(a.o.iloc[0])
    return round(d if cp == "CE" else -d, 2)


def run(sl_pct=0.18, lock=3.0, trail=1.0, end="15:20", use_dir=True, slip_in=0.5, slip_out=0.0):
    """Fund sim: Rs 15,000, 1 lot, ek option+level ka ek trade, din seema Rs 2,000."""
    out, skip = [], []
    if S.empty:
        return pd.DataFrame(), skip
    openp, real, halt = [], 0.0, False
    for _, s in S.iterrows():
        nm = f"{s.m} {int(s.k)} {s.cp} {s.trig}->{s.tgt}"
        if isinstance(s.late, str):
            skip.append((hm(s.t), nm, "der/level bahar: " + s.late)); continue
        if use_dir and s.dir_ok is not True:
            skip.append((hm(s.t), nm, "disha ulti" if s.dir_ok is False else "disha data nahi")); continue
        openp = [p for p in openp if p["tout"] > s.t]
        if halt:
            skip.append((hm(s.t), nm, "din ki seema")); continue
        if any(p["sym"] == s.sym and p["trig"] == s.trig for p in openp):
            skip.append((hm(s.t), nm, "isi option+level ka trade khula")); continue
        fill = tick(s.ltp + slip_in, up=True)
        q = LOT[s.m]
        cost = fill * q + charges(SEG[s.m], "BUY", fill * q)["total"]
        avail = CAP + min(0.0, real) - sum(p["cost"] for p in openp)
        if cost > avail:
            skip.append((hm(s.t), nm, f"fund kam (chahiye Rs {cost:,.2f}, bacha Rs {avail:,.2f})")); continue
        r = sim(s.sym, s.t, fill, sl_pct, lock, trail, s.tgt, end, slip_out)
        net, chg = net_of(s.m, fill, r["px"])
        real += net
        if real <= -DAY_LOSS:
            halt = True
        openp.append(dict(sym=s.sym, trig=s.trig, tout=r["tout"], cost=cost))
        out.append(dict(t=s.t, sig=hm(s.t), m=s.m, cp=s.cp, k=int(s.k), sym=s.sym, lvl=f"{s.trig}->{s.tgt}", close=s.close, ltp=s.ltp,
                        fill=fill, sl=tick(fill * (1 - sl_pct)), peak=round(r["peak"], 2), low=round(r["low"], 2), px=round(r["px"], 2),
                        why=r["why"], tout=hm(r["tout"]), mins=int((r["tout"] - s.t).total_seconds() // 60), hit=r["hit"],
                        pts=round(r["px"] - fill, 2), chg=chg, net=net, spot=s.spot, avg=s.avg,
                        mvt=spot_during(s.m, s.t, r["tout"], s.cp), mv5=spot_move(s.m, s.t, 5, s.cp), mv15=spot_move(s.m, s.t, 15, s.cp)))
    return pd.DataFrame(out), skip


def summ(X):
    if X is None or X.empty:
        return dict(n=0, win=0, net=0.0, wr=0.0)
    w = int((X.net > 0).sum())
    return dict(n=len(X), win=w, net=round(X.net.sum(), 2), wr=round(100 * w / len(X), 2))


def why_loss(r):
    """Ek trade ka ghata/munafa kyun — saaf shabdon me."""
    mfe = round(r.peak - r.fill, 2)
    if r.net > 0:
        return f"+3 lock chhua (sabse ooncha {r.peak:.2f}, +{mfe:.2f}) aur trail se bika"
    if r.why == "SL":
        if mfe >= 2.0:
            return f"+{mfe:.2f} tak gaya, +3 lock se {3 - mfe:.2f} point pehle palta — phir SL 18%"
        return f"entry ke baad upar gaya hi nahi (max +{mfe:.2f}); seedha SL 18% ({r.mins} min me)"
    if r.why == "TRAIL":
        if r.pts < 2.0:
            return (f"+3 lock chhua (sabse ooncha {r.peak:.2f}) par bhaav ek dum gira — stop {r.fill + 2:.2f} ke neeche {r.px:.2f} par bika "
                    f"({r.mins} min). 1-min candle me tez girawat; asli SL-LIMIT order bhi aise me neeche bharta hai")
        return f"lock ke baad bika par charges ({r.chg:.2f}) points ({r.pts:+.2f} x {LOT[r.m]}) se zyada — SENSEX 1 lot me +2 kam padta hai" \
            if r.m == "SENSEX" else f"lock ke baad trail se bika, charges {r.chg:.2f}"
    return f"{r.why} par band ({r.pts:+.2f} point)"


# ───────────── chalaao ─────────────
X, SKIP = run()
base = summ(X)
X_l, _ = run(end="14:50")
X_s, _ = run(slip_in=1.0, slip_out=0.5)
X_nd, _ = run(use_dir=False)
variants = [("Abhi ka niyam (SL 18%, +3 lock)", X)]
for nm, kw in (("+5 lock", dict(lock=5.0)), ("+8 lock", dict(lock=8.0)), ("SL 25%", dict(sl_pct=0.25)), ("SL 35%", dict(sl_pct=0.35)),
               ("level target par exit (lock nahi)", dict(lock=None)), ("disha filter band", dict(use_dir=False))):
    variants.append((nm, run(**kw)[0]))

# disha filter ne kya kiya: ulti disha wale signal agar le lete
rej = S[(S.late.isna()) & (S.dir_ok == False)] if not S.empty else pd.DataFrame()
rej_rows = []
for _, s in rej.iterrows():
    fill = tick(s.ltp + 0.5, up=True)
    r = sim(s.sym, s.t, fill)
    net, _ = net_of(s.m, fill, r["px"])
    rej_rows.append((hm(s.t), f"{s.m} {int(s.k)} {s.cp} {s.trig}->{s.tgt}", s.spot, s.avg, fill, round(r["px"], 2), r["why"], net))
late_rows = []
for _, s in (S[S.late.notna()] if not S.empty else pd.DataFrame()).iterrows():
    if s.ltp >= s.tgt or s.ltp < s.trig:
        late_rows.append((hm(s.t), f"{s.m} {int(s.k)} {s.cp} {s.trig}->{s.tgt}", s.late, None)); continue
    fill = tick(s.ltp + 0.5, up=True)
    r = sim(s.sym, s.t, fill)
    late_rows.append((hm(s.t), f"{s.m} {int(s.k)} {s.cp} {s.trig}->{s.tgt}", s.late, net_of(s.m, fill, r["px"])[0]))

# GitHub PAPER bot ki asli state (cache se)
def load_state(name):
    for p in (f"live/morning_{name}_state.json", os.path.join(ARCH, DAY, f"morning_{name}_state.json")):
        if os.path.exists(p):
            try:
                s = json.load(open(p))
                if s.get("day") == DAY:
                    return s
            except Exception:
                pass
    return None
P85 = load_state("P85"); S75 = load_state("S75")
LAP = None
for p in (os.path.join(ARCH, DAY, "laptop_nifty_p85_state_live.json"), "live/laptop/nifty_p85_state_live.json"):
    if os.path.exists(p):
        try:
            s = json.load(open(p)); LAP = s if s.get("day") == DAY else None
        except Exception:
            pass


# ───────────── report ─────────────
L = []
A = L.append
A(f"# P85 din ki jaanch — {DAY}\n")
A("Niyam: 5m option candle level ke upar band, level 85->95 / 95->103, candle 09:20-09:50 me band, disha filter (index aaj ke 1-min ausat ke upar = sirf CE, neeche = sirf PE), "
  "SL 18%, +3 par stop +2 phir 1 point trail, 1 lot, Rs 15,000, din seema Rs 2,000. Entry = agle minute ka open + 0.50.\n")
A("## 1. Bazaar ka mizaaj\n")
for m in ("NIFTY", "SENSEX"):
    sp = SP.get(m)
    if sp is None or sp.empty:
        A(f"- {m}: spot data nahi"); continue
    o = float(sp.o.iloc[0]); c950 = float(sp[sp.index <= pd.Timestamp(f"{DAY} 09:49")].c.iloc[-1]); cl = float(sp.c.iloc[-1])
    ws = sp[(sp.index >= pd.Timestamp(f"{DAY} 09:19")) & (sp.index <= pd.Timestamp(f"{DAY} 09:49"))]
    upm = int((ws.c > ws.avg).sum())
    A(f"- **{m}**: open {o:,.2f} → 09:50 {c950:,.2f} ({c950 - o:+,.2f}) → band {cl:,.2f} ({cl - o:+,.2f}). "
      f"09:20-09:50 me {upm}/{len(ws)} minute index ausat ke upar (CE ka mahaul), {len(ws) - upm} neeche (PE ka mahaul). "
      f"Din ka rukh: {'upar' if cl > c950 else 'neeche'} ({cl - c950:+,.2f} point, 09:50 ke baad).")
A("")
A(f"## 2. Signal (filter se pehle): {len(S)}\n")
if not S.empty:
    A("| Samay | Option | Level | 5m close | Agla LTP | Index / ausat | Disha | Nateeja |")
    A("|---|---|---|---|---|---|---|---|")
    taken = set(zip(X.sig, X.sym, X.lvl)) if not X.empty else set()
    sk = {(a, b): c for a, b, c in SKIP}
    for _, s in S.iterrows():
        nm = f"{s.m} {int(s.k)} {s.cp} {s.trig}->{s.tgt}"
        lvl = f"{s.trig}->{s.tgt}"
        res = "TRADE" if (hm(s.t), s.sym, lvl) in taken else "chhoda: " + sk.get((hm(s.t), nm), "?")
        d = "—" if s.dir_ok is None else ("sahi" if s.dir_ok else "ulti")
        A(f"| {hm(s.t)} | {s.m} {int(s.k)} {s.cp} | {lvl} | {s.close:.2f} | {s.ltp:.2f} | "
          f"{'' if s.spot is None else f'{s.spot:,.2f} / {s.avg:,.2f}'} | {d} | {res} |")
A("")
A(f"## 3. Niyam ke trade: {base['n']} | jeet {base['win']} ({base['wr']:.2f}%) | NET Rs {base['net']:+,.2f}\n")
if not X.empty:
    for m in ("NIFTY", "SENSEX"):
        y = summ(X[X.m == m]); A(f"- {m}: {y['n']} trade, jeet {y['win']}, NET Rs {y['net']:+,.2f}")
    A("")
    A("| Signal | Option | Entry | SL | Sabse ooncha | Sabse neeche | Exit | Kab | Wajah | Point | Charges | NET | Index trade ke dauran | Index 15 min baad |")
    A("|---|---|---|---|---|---|---|---|---|---|---|---|---|---|")
    for _, r in X.iterrows():
        A(f"| {r.sig} | {r.m} {r.k} {r.cp} {r.lvl} | {r.fill:.2f} | {r.sl:.2f} | {r.peak:.2f} | {r.low:.2f} | {r.px:.2f} | {r.tout} ({r.mins} min) | {r.why} | "
          f"{r.pts:+.2f} | {r.chg:.2f} | {r.net:+,.2f} | {'' if r.mvt is None else f'{r.mvt:+.2f}'} | {'' if r.mv15 is None else f'{r.mv15:+.2f}'} |")
    A("")
    A("**Har trade kyun aisa hua:**\n")
    for _, r in X.iterrows():
        dd = "" if r.mvt is None else (f" Trade ke dauran index trade ki disha me {r.mvt:+.2f} chala — disha {'SAHI' if r.mvt > 0 else 'GALAT'} thi" + ("" if r.mv15 is None else f"; 15 min baad tak {r.mv15:+.2f}") + ".")
        A(f"- {r.sig} {r.m} {r.k} {r.cp}: NET Rs {r.net:+,.2f} — {why_loss(r)}.{dd}")
    A("")
A("## 4. Disha ki jaanch\n")
if not X.empty:
    ok5 = X.mvt.dropna(); A(f"- Liye gaye {len(X)} trade me se {int((ok5 > 0).sum())} me index trade ke dauran sahi disha me gaya, {int((ok5 <= 0).sum())} me ulta.")
    bad = X[(X.mvt.notna()) & (X.mvt <= 0)]
    if len(bad):
        A(f"- Galat disha wale trade ka NET: Rs {bad.net.sum():+,.2f} ({len(bad)} trade).")
if rej_rows:
    s_rej = round(sum(r[-1] for r in rej_rows), 2)
    A(f"- Disha filter ne {len(rej_rows)} signal roke. Agar le lete to NET Rs {s_rej:+,.2f} → filter ne "
      f"{'Rs %s BACHAYE' % f'{-s_rej:,.2f}' if s_rej < 0 else 'Rs %s ka MUNAFA chhudwaya' % f'{s_rej:,.2f}'}.")
    for t, nm, spv, av, f, px, w, n in rej_rows:
        A(f"  - {t} {nm}: index {spv:,.2f} ausat {av:,.2f} | {f:.2f} → {px:.2f} ({w}) = Rs {n:+,.2f}")
else:
    A("- Disha filter ne aaj koi signal nahi roka.")
A("")
A("## 5. Der se chhoote signal (laptop LIVE me candle band hone ke 20 sec baad dekhta hai)\n")
if late_rows:
    for t, nm, why, n in late_rows:
        A(f"- {t} {nm}: {why}" + ("" if n is None else f" | agar usi bhaav par lete: Rs {n:+,.2f}"))
else:
    A("- Koi nahi.")
A("")
A("## 6. Badlaav aazma kar (aaj ke hi signal par)\n")
A("| Niyam | Trade | Jeet | Jeet % | NET Rs |")
A("|---|---|---|---|---|")
for nm, Y in variants:
    y = summ(Y); A(f"| {nm} | {y['n']} | {y['win']} | {y['wr']:.2f}% | {y['net']:+,.2f} |")
y = summ(X_l); A(f"| Laptop LIVE jaisa (14:50 band) | {y['n']} | {y['win']} | {y['wr']:.2f}% | {y['net']:+,.2f} |")
y = summ(X_s); A(f"| Zyada fisalan (entry +1.0, stop -0.5) | {y['n']} | {y['win']} | {y['wr']:.2f}% | {y['net']:+,.2f} |")
A("\n*Ek din ka nateeja sirf ishara hai — niyam badalne ka faisla kam se kam 10-15 din ke aise reports se karein.*\n")
A("## 7. Asli bot ne kya kiya\n")
for nm, st in (("GitHub PAPER P85", P85), ("GitHub PAPER S75 (75% 1m, sirf dekhne ke liye)", S75), ("Laptop LIVE P85", LAP)):
    if not st:
        A(f"- {nm}: aaj ki state nahi mili" + (" (laptop ki file GitHub par nahi aati — report me jodni ho to laptop se upload chalu karna hoga)" if "Laptop" in nm else ""))
        continue
    c = st.get("closed", [])
    w = sum(1 for x in c if x.get("net", 0) > 0)
    A(f"- **{nm}**: {len(c)} trade band, jeet {w}, NET Rs {st.get('realized', 0):+,.2f}, khule {len(st.get('positions', []))}")
    for x in c:
        A(f"  - {x.get('e_t', '')} {x.get('s')} {x.get('lv', '')}: {x.get('in')} → {x.get('out')} ({x.get('why')}) = Rs {x.get('net', 0):+,.2f}")
def match(st):
    """Niyam ke har trade ka asli bot me joda: wahi option, entry signal ke 3 min ke andar."""
    rows = [dict(x, _open=False) for x in st.get("closed", [])] + \
           [dict(s=p["o"]["s"], e_t=p.get("entry_t", ""), _open=True, **{"in": p.get("fill")}) for p in st.get("positions", [])]
    used, pairs = set(), []
    for _, r in X.iterrows():
        best = None
        for i, x in enumerate(rows):
            if i in used or x.get("s") != r.sym or not x.get("e_t"):
                continue
            try:
                et = pd.Timestamp(f"{DAY} {x['e_t']}")
            except Exception:
                continue
            gap = abs((et - r.t).total_seconds())
            if gap <= 180 and (best is None or gap < best[0]):
                best = (gap, i)
        if best:
            used.add(best[1])
        pairs.append((r, rows[best[1]] if best else None))
    extra = [x for i, x in enumerate(rows) if i not in used]
    return pairs, extra


for bn, st in (("PAPER", P85), ("Laptop LIVE", LAP)):
    if not st or X.empty:
        continue
    pairs, extra = match(st)
    miss = [r for r, x in pairs if x is None]
    A(f"- Niyam vs {bn}: niyam ke {len(X)} me se {len(X) - len(miss)} {bn} ne bhi liye."
      + (f" {bn} ne ye chhode: {', '.join(r.sig + ' ' + r.sym for r in miss)}." if miss else "")
      + (f" {bn} ne ye alag liye: {', '.join(str(x.get('e_t')) + ' ' + str(x.get('s')) for x in extra)}." if extra else ""))
    for r, x in pairs:
        if x is None or x.get("_open"):
            continue
        A(f"  - {r.sig} {r.sym}: niyam entry {r.fill:.2f} / exit {r.px:.2f} vs asli {x.get('in')} / {x.get('out')} → fark "
          f"{float(x.get('in') or 0) - r.fill:+.2f} entry, {float(x.get('out') or 0) - r.px:+.2f} exit; NET niyam {r.net:+,.2f} vs asli {float(x.get('net') or 0):+,.2f}")
A("")
A("## 8. Sudhar ke ishare\n")
tips = []
if not X.empty:
    near_lock = X[(X.why == "SL") & (X.peak - X.fill >= 2.0)]
    if len(near_lock):
        tips.append(f"{len(near_lock)} trade +2 se +3 ke beech jaakar palte aur SL tak gaye (NET Rs {near_lock.net.sum():+,.2f}). Inke liye +2 par breakeven ka niyam dekhna chahiye.")
    sx = X[(X.m == "SENSEX") & (X.why == "TRAIL") & (X.net <= 0)]
    if len(sx):
        tips.append(f"SENSEX ke {len(sx)} trade lock ke baad bhi charges ki wajah se minus (Rs {sx.net.sum():+,.2f}). SENSEX me +3 lock 1 lot par kaam ka nahi — SENSEX me lock +5 ya sirf NIFTY.")
    bad = X[(X.mvt.notna()) & (X.mvt <= 0)]
    if len(bad) and bad.net.sum() < 0:
        gap = lambda Z: (100 * (Z.spot - Z.avg).abs() / Z.avg).mean()
        good = X[(X.mvt.notna()) & (X.mvt > 0)]
        tips.append(f"{len(bad)} trade me trade ke dauran disha ulti nikli (Rs {bad.net.sum():+,.2f}). Galat wale me index ausat se ausatan "
                    f"{gap(bad):.3f}% door tha, sahi wale me {gap(good) if len(good) else 0:.3f}%. Kuch din ka data jod kar dekhenge ki 'kitna door' wala niyam madad karta hai ya nahi.")
best = max(variants, key=lambda v: summ(v[1])["net"])
if best[0] != variants[0][0] and summ(best[1])["net"] > base["net"]:
    tips.append(f"Aaj sabse achha: '{best[0]}' (NET Rs {summ(best[1])['net']:+,.2f} vs abhi Rs {base['net']:+,.2f}). Ek din par mat badlein — kuch din ise dekhte rahein.")
if late_rows:
    tips.append(f"{len(late_rows)} signal der/level bahar ki wajah se chhoote. Laptop par live feed (websocket) lagane se entry jaldi hogi.")
A("\n".join(f"- {t}" for t in tips) if tips else "- Aaj koi khaas galti nahi dikhi.")
report = "\n".join(L)
os.makedirs(os.path.join(ARCH, DAY), exist_ok=True)
rp = os.path.join(ARCH, DAY, "review.md")
open(rp, "w", encoding="utf-8").write(report)
X.assign(t=X.t.astype(str)).to_csv(os.path.join(ARCH, DAY, "review_trades.csv"), index=False) if not X.empty else None
print(report)

# ───────────── Telegram: chhota saar + poori report file ─────────────
tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
if tok and chat:
    msg = [f"📋 P85 DIN KI JAANCH {DAY}",
           f"Signal {len(S)} | trade {base['n']} | jeet {base['win']} ({base['wr']:.2f}%) | NET Rs {base['net']:+,.2f}"]
    if not X.empty:
        for m in ("NIFTY", "SENSEX"):
            y = summ(X[X.m == m])
            if y["n"]:
                msg.append(f"  {m}: {y['n']} trade, jeet {y['win']}, NET Rs {y['net']:+,.2f}")
        for _, r in X.iterrows():
            msg.append(f"{'✅' if r.net > 0 else '🔻'} {r.sig} {r.m} {r.k} {r.cp} {r.fill:.2f}→{r.px:.2f} {r.why} Rs {r.net:+,.2f} | {why_loss(r)}")
    if rej_rows:
        s_rej = round(sum(r[-1] for r in rej_rows), 2)
        msg.append(f"Disha filter: {len(rej_rows)} roke, unka NET hota Rs {s_rej:+,.2f}")
    if LAP:
        msg.append(f"Laptop LIVE asli: {len(LAP.get('closed', []))} trade, NET Rs {LAP.get('realized', 0):+,.2f}")
    if P85:
        msg.append(f"GitHub PAPER P85 asli: {len(P85.get('closed', []))} trade, NET Rs {P85.get('realized', 0):+,.2f}")
    msg.append("Badlaav: " + " | ".join(f"{nm} Rs {summ(Y)['net']:+,.0f}" for nm, Y in variants[1:]))
    if tips:
        msg.append("Sudhar: " + tips[0])
    msg.append("Poori report neeche file me 👇")
    try:
        ss = requests.Session(); ss.trust_env = False
        ss.post(f"https://api.telegram.org/bot{tok}/sendMessage", data={"chat_id": chat, "text": "\n".join(msg)[:4000]}, timeout=20)
        with open(rp, "rb") as f:
            ss.post(f"https://api.telegram.org/bot{tok}/sendDocument", data={"chat_id": chat, "caption": f"P85 jaanch {DAY}"},
                    files={"document": (f"P85_jaanch_{DAY}.md", f)}, timeout=30)
        print("TG bheja")
    except Exception as e:
        print("TG fail", type(e).__name__)
