#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MONGRE LEVEL TRACKER — option premium levels: 5m CLOSE trigger ke upar -> target tak jaata hai ya nahi.

Jodiyan (trigger -> target): 60->65, 68->72, 78->85, 85->95, 95->103, 110->120, 130->145, 145->165, 165->190
Signal : 5m candle ka CLOSE trigger ke upar, aur pichhli candle ka close trigger ya uske neeche (cross).
Nateeja: A = target chhua (high >= target), beech me koi 5m close trigger ke neeche NAHI
         B = pehle kam se kam ek 5m close trigger ke neeche, phir bhi target chhua
         C = din (15:30) khatam, target nahi aaya
         JUMP = entry candle ka close hi target ke upar (stats me nahi gina jaata)
Data   : NIFTY (NFO) + SENSEX (BFO), nazdeeki expiry, ATM +-10 strike, CE + PE (Angel One).
Telegram: har 5m candle close ke baad — naye ENTRY aur target/breach/fail updates (sirf jab kuch ho).
Koi order nahi. Sirf record + report.
"""
import json, os, sys, time, traceback
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_angel
import instruments

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LVL = os.path.join(ROOT, "lvl")
SIGNALS = os.path.join(LVL, "level_signals.csv")
STATE = os.path.join(LVL, "tracker_state.json")
LEVELS = [(60, 65), (68, 72), (78, 85), (85, 95), (95, 103), (110, 120), (130, 145), (145, 165), (165, 190)]
MARKETS = ("NIFTY", "SENSEX")
BAND = (40.0, 260.0)          # live me sirf in premium wale strike dekhe jaate hain (API bachane ke liye)
JOB_BUDGET_S = int(os.getenv("JOB_BUDGET_S", str(5 * 3600 + 40 * 60)))
T0 = time.time()


def now():
    return datetime.now(IST)


def tg(text):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("[tg skip]", text[:300]); return
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "text": text[:4000]}, timeout=20)
        print("telegram:", r.status_code)
    except Exception as e:
        print("telegram error:", e)


def load_state():
    return json.load(open(STATE)) if os.path.exists(STATE) else {"alerted": {}, "backfilled": [], "eod": None}


def save_state(st):
    os.makedirs(LVL, exist_ok=True)
    json.dump(st, open(STATE, "w"))


# ───────────────────────── state machine (ek token, ek din) ─────────────────────────
def signals_for_day(candles, final=False):
    """candles: list of dict(t, o, h, l, c) ek din ke, sirf CLOSED. returns list of signal dicts."""
    out = []
    for trig, tgt in LEVELS:
        sig = None
        for i, k in enumerate(candles):
            prev_c = candles[i - 1]["c"] if i > 0 else k["o"]
            if sig is None:
                if k["c"] > trig and prev_c <= trig:
                    sig = {"level": f"{trig}->{tgt}", "trig": trig, "tgt": tgt, "entry_t": k["t"], "entry": k["c"],
                           "breached": False, "first_breach_t": None, "min_after": k["c"], "outcome": "OPEN",
                           "hit_t": None, "candles_to_hit": None}
                    if k["c"] >= tgt:
                        sig["outcome"] = "JUMP"; out.append(sig); sig = None
                continue
            # entry ke baad wali candles
            sig["min_after"] = min(sig["min_after"], k["l"])
            if k["h"] >= tgt:
                sig["outcome"] = "B" if sig["breached"] else "A"
                sig["hit_t"] = k["t"]
                sig["candles_to_hit"] = i - [x["t"] for x in candles].index(sig["entry_t"])
                out.append(sig); sig = None
                continue
            if k["c"] < trig and not sig["breached"]:
                sig["breached"] = True
                sig["first_breach_t"] = k["t"]
        if sig is not None:
            if final:
                sig["outcome"] = "C"
            out.append(sig)
    return out


# ───────────────────────── Angel data ─────────────────────────
def sc():
    return fetch_angel.login()


def candles_today(token, seg, day_start, upto):
    p = {"exchange": seg, "symboltoken": str(token), "interval": "FIVE_MINUTE",
         "fromdate": day_start.strftime("%Y-%m-%d %H:%M"), "todate": upto.strftime("%Y-%m-%d %H:%M")}
    for a in range(3):
        try:
            r = sc().getCandleData(p)
            if r and r.get("status"):
                rows = r.get("data") or []
                return [{"t": str(x[0])[:16].replace("T", " "), "o": float(x[1]), "h": float(x[2]),
                         "l": float(x[3]), "c": float(x[4])} for x in rows]
            if r and "Invalid Token" in str(r):
                fetch_angel._SESSION["sc"] = None
        except Exception as e:
            print("candle err:", e)
            fetch_angel._SESSION["sc"] = None
        time.sleep(2 * (a + 1))
    return []


def chain(market):
    ex, tok = instruments.index_token(market)
    spot = float(sc().getMarketData("LTP", {ex: [tok]})["data"]["fetched"][0]["ltp"])
    exp, ch = instruments.nearest_chain(market, spot, 10)
    return spot, exp, ch


def ltps(seg, toks):
    out = {}
    for i in range(0, len(toks), 50):
        try:
            r = sc().getMarketData("LTP", {seg: toks[i:i + 50]})
            for d in (r.get("data") or {}).get("fetched") or []:
                out[str(d["symbolToken"])] = float(d["ltp"])
        except Exception as e:
            print("ltp err:", e)
        time.sleep(1.1)
    return out


# ───────────────────────── stats ─────────────────────────
def stats():
    if not os.path.exists(SIGNALS):
        return {}
    s = pd.read_csv(SIGNALS)
    s = s[s["outcome"].isin(["A", "B", "C"])]
    res = {}
    for lv, g in s.groupby("level"):
        n = len(g); a = int((g["outcome"] == "A").sum()); b = int((g["outcome"] == "B").sum()); c = int((g["outcome"] == "C").sum())
        hits = g[g["outcome"].isin(["A", "B"])]["candles_to_hit"]
        res[lv] = {"n": n, "A": a, "B": b, "C": c,
                   "rec": round(100 * b / (b + c), 1) if (b + c) else None,
                   "med": float(hits.median()) if len(hits) else None}
    return res


def stat_line(lv, st):
    x = st.get(lv)
    if not x:
        return "history: abhi data nahi"
    p = lambda k: f"{100 * x[k] / x['n']:.1f}%"
    return (f"history {x['n']}: A {x['A']} ({p('A')}) | B {x['B']} ({p('B')}) | C {x['C']} ({p('C')})"
            + (f" | neeche close ke baad bhi target {x['rec']}%" if x["rec"] is not None else ""))


def save_signals(rows):
    if not rows:
        return
    df = pd.DataFrame(rows)
    if os.path.exists(SIGNALS):
        old = pd.read_csv(SIGNALS)
        df = pd.concat([old, df])
    df = df.drop_duplicates(["market", "token", "level", "entry_t"], keep="last").sort_values(["entry_t", "market"])
    os.makedirs(LVL, exist_ok=True)
    df.to_csv(SIGNALS, index=False)


def rows_from(market, o, exp, sigs):
    return [{"market": market, "symbol": o["s"], "token": str(o["t"]), "strike": o["k"], "cp": o["cp"], "expiry": str(exp),
             "day": s["entry_t"][:10], **{k: s[k] for k in ("level", "entry_t", "entry", "outcome", "hit_t",
                                                           "candles_to_hit", "breached", "first_breach_t", "min_after")}}
            for s in sigs]


# ───────────────────────── live loop ─────────────────────────
def process(market, st, final=False, full=False):
    spot, exp, ch = chain(market)
    if not ch:
        print(market, "chain nahi"); return
    seg = ch[0]["x"]
    n = now()
    day0 = n.replace(hour=9, minute=15, second=0, microsecond=0)
    if full:
        cand = ch
    else:
        lt = ltps(seg, [o["t"] for o in ch])
        open_toks = {k.split("|")[1] for k, v in st["alerted"].items() if k.startswith(market + "|") and v == "OPEN"}
        cand = [o for o in ch if BAND[0] <= lt.get(str(o["t"]), -1) <= BAND[1] or str(o["t"]) in open_toks]
    hist = stats()
    msgs, rows = [], []
    for o in cand:
        cs = candles_today(o["t"], seg, day0, n)
        cs = [k for k in cs if datetime.strptime(k["t"], "%Y-%m-%d %H:%M").replace(tzinfo=IST) + timedelta(minutes=5)
              <= n - timedelta(seconds=5) and k["t"][:10] == n.strftime("%Y-%m-%d")]
        time.sleep(0.4)
        if not cs:
            continue
        sigs = signals_for_day(cs, final=final)
        rows += rows_from(market, o, exp, sigs)
        name = f"{int(o['k'])} {o['cp']}"
        for s in sigs:
            key = f"{market}|{o['t']}|{s['level']}|{s['entry_t']}"
            prev = st["alerted"].get(key)
            cur = s["outcome"] if s["outcome"] != "OPEN" else ("OPEN_BREACH" if s["breached"] else "OPEN")
            if prev == cur:
                continue
            tm = s["entry_t"][11:16]
            if prev is None and cur in ("OPEN", "OPEN_BREACH"):
                msgs.append(f"🟢 ENTRY {name} | {s['level']} | {tm} close {s['entry']:.2f} > {s['trig']} → target {s['tgt']}\n   {stat_line(s['level'], hist)}")
            if cur == "OPEN_BREACH" and prev in (None, "OPEN"):
                msgs.append(f"⚠ {name} {s['level']} (entry {tm}): {s['first_breach_t'][11:16]} par close {s['trig']} ke NEECHE — ab B ya C")
            if cur in ("A", "B"):
                msgs.append(f"✅ TARGET {name} {s['level']} (entry {tm}) → {s['hit_t'][11:16]} par {s['tgt']} chhua | "
                            f"{'A: seedha' if cur == 'A' else 'B: neeche close ke baad'} | {s['candles_to_hit']} candle")
            if cur == "C":
                msgs.append(f"❌ FAIL {name} {s['level']} (entry {tm}) — din khatam, {s['tgt']} nahi aaya (sabse neeche {s['min_after']:.2f})")
            if cur == "JUMP" and prev is None:
                msgs.append(f"⏫ {name} {s['level']}: {tm} candle seedha target ke upar band ({s['entry']:.2f}) — gina nahi gaya")
            st["alerted"][key] = cur
    save_signals(rows)
    if msgs:
        head = f"📈 {market} levels — {n.strftime('%H:%M')} IST (spot {spot:.2f}, expiry {exp})"
        for i in range(0, len(msgs), 12):
            tg(head + "\n\n" + "\n".join(msgs[i:i + 12]))
    print(market, "cand", len(cand), "msgs", len(msgs))


def tg_doc(path, caption=""):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat or not os.path.exists(path):
        return
    try:
        with open(path, "rb") as f:
            r = requests.post(f"https://api.telegram.org/bot{tok}/sendDocument",
                              data={"chat_id": chat, "caption": caption[:1000]}, files={"document": f}, timeout=60)
        print("telegram doc:", r.status_code)
    except Exception as e:
        print("telegram doc error:", e)


def _abc(t):
    a, b, c = (int((t["outcome"] == x).sum()) for x in ("A", "B", "C"))
    n = a + b + c
    if not n:
        return "0"
    rec = f", neeche ke baad {100 * b / (b + c):.1f}%" if (b + c) else ""
    return f"{n}: A {a} ({100 * a / n:.1f}%) B {b} ({100 * b / n:.1f}%) C {c} ({100 * c / n:.1f}%){rec}"


def eod_report(st):
    """15:30 ke baad poora din ka summary."""
    today = now().strftime("%Y-%m-%d")
    allr = pd.read_csv(SIGNALS) if os.path.exists(SIGNALS) else pd.DataFrame(
        columns=["market", "symbol", "strike", "cp", "day", "level", "entry_t", "entry", "outcome", "hit_t", "candles_to_hit", "min_after"])
    done = allr[allr["outcome"].isin(["A", "B", "C"])]
    td = done[done["day"] == today]
    jumps = int(((allr["day"] == today) & (allr["outcome"] == "JUMP")).sum())
    # 1) level-wise: aaj + kul, market aur CE/PE ke saath
    lines = [f"📊 LEVEL TRACKER — {today} ka poora summary",
             "A = seedha target | B = trigger ke neeche close ke baad target | C = fail (15:30 tak nahi)",
             f"Aaj kul signal: {len(td)} ({_abc(td)}) | JUMP (gina nahi): {jumps}"]
    for trig, tgt in LEVELS:
        lv = f"{trig}->{tgt}"
        t, h = td[td["level"] == lv], done[done["level"] == lv]
        if not len(t) and not len(h):
            lines.append(f"\n{lv}: koi signal nahi")
            continue
        lines.append(f"\n{lv}")
        for m in MARKETS:
            for cp in ("CE", "PE"):
                tt = t[(t["market"] == m) & (t["cp"] == cp)]
                if len(tt):
                    lines.append(f"  aaj {m} {cp}: {_abc(tt)}")
        hits = h[h["outcome"].isin(["A", "B"])]["candles_to_hit"]
        med = f" | target tak median {hits.median():.0f} candle ({hits.median() * 5:.0f} min)" if len(hits) else ""
        lines.append(f"  KUL itihaas {_abc(h)}{med}")
    msg = "\n".join(lines)
    for i in range(0, len(msg), 3900):
        tg(msg[i:i + 3900])
    # 2) aaj ke har signal ki list
    if len(td):
        det = [f"🧾 {today} ke saare signal (entry → nateeja)"]
        for _, r in td.sort_values("entry_t").iterrows():
            res = {"A": "✅A", "B": "✅B", "C": "❌C"}[r["outcome"]]
            hit = f" {str(r['hit_t'])[11:16]} ({int(r['candles_to_hit'])} candle)" if r["outcome"] in ("A", "B") else f" low {r['min_after']:.2f}"
            det.append(f"{r['market']} {int(r['strike'])} {r['cp']} {r['level']} | {str(r['entry_t'])[11:16]} @ {r['entry']:.2f} → {res}{hit}")
        txt = "\n".join(det)
        for i in range(0, len(txt), 3900):
            tg(txt[i:i + 3900])
    # 3) CSV file
    if len(allr):
        out = os.path.join(LVL, f"level_signals_{today}.csv")
        allr[allr["day"] == today].to_csv(out, index=False)
        tg_doc(out, f"Aaj ke saare signal ({today})")
        tg_doc(SIGNALS, "Shuru se ab tak ke saare signal")


def backfill(st):
    """Chalu contracts ka pichhla data (contract jitna purana hai) — har din alag se gina jaata hai."""
    rows = []
    for market in MARKETS:
        try:
            spot, exp, ch = chain(market)
        except Exception as e:
            print("backfill chain err", e); continue
        if not ch:
            continue
        seg = ch[0]["x"]
        end = now().replace(hour=15, minute=30)
        start = end - timedelta(days=60)
        for o in ch:
            cs = candles_today(o["t"], seg, start, end)
            time.sleep(0.5)
            byday = {}
            for k in cs:
                byday.setdefault(k["t"][:10], []).append(k)
            for d, lst in byday.items():
                if d >= now().strftime("%Y-%m-%d"):
                    continue
                rows += rows_from(market, o, exp, signals_for_day(lst, final=True))
    save_signals(rows)
    st["backfilled"].append(now().strftime("%Y-%m-%d"))
    print("backfill rows", len(rows))
    return len(rows)


def main():
    os.makedirs(LVL, exist_ok=True)
    st = load_state()
    while time.time() - T0 < JOB_BUDGET_S:
        n = now()
        wd, hm = n.weekday(), (n.hour, n.minute)
        today = n.strftime("%Y-%m-%d")
        if wd < 5 and (9, 15) <= hm < (15, 31):
            # agli 5m candle close + 20 sec tak ruko
            nxt = n.replace(second=0, microsecond=0) + timedelta(minutes=5 - n.minute % 5)
            wait = (nxt - n).total_seconds() + 20
            if time.time() - T0 + wait > JOB_BUDGET_S:
                break
            time.sleep(max(1, wait))
            for m in MARKETS:
                try:
                    process(m, st)
                except Exception:
                    traceback.print_exc()
                    fetch_angel._SESSION["sc"] = None
            save_state(st)
            continue
        if wd < 5 and hm >= (15, 31) and st.get("eod") != today:
            for m in MARKETS:
                try:
                    process(m, st, final=True, full=True)
                except Exception:
                    traceback.print_exc()
            if today not in st.get("backfilled", []) and not st.get("backfilled"):
                try:
                    k = backfill(st)
                    tg(f"🗂 LEVEL TRACKER: chalu contracts ka pichhla data jod diya — {k} signal record hue.")
                except Exception:
                    traceback.print_exc()
            eod_report(st)
            st["eod"] = today
            # purane alert keys saaf (sirf aaj ke rakho)
            st["alerted"] = {k: v for k, v in st["alerted"].items() if today in k}
            save_state(st)
            break          # din khatam — job band, log dekhne layak; chain agla run (intezaar wala) bulayega
        # market band: agle khulne tak ya budget tak ruko, phir job khatam (chain agla run bulayega)
        nxt = n.replace(hour=9, minute=13, second=0, microsecond=0)
        if n >= nxt:
            nxt += timedelta(days=1)
        while nxt.weekday() >= 5:
            nxt += timedelta(days=1)
        left = JOB_BUDGET_S - (time.time() - T0)
        wait = (nxt - n).total_seconds()
        print(f"market band — {min(wait, left) / 60:.0f} min ruk rahe hain")
        time.sleep(max(1, min(wait, left)))
    save_state(st)


if __name__ == "__main__":
    main()
