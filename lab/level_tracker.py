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
import json, os, sys, threading, time, traceback
from collections import deque
from datetime import datetime, timedelta, timezone

import pandas as pd
import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import angel_pool
import fetch_angel
import instruments

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
LVL = os.path.join(ROOT, "lvl")
CCACHE = os.path.join(ROOT, "live", "candle_cache")          # trader ke saath candles share — Angel rate limit bachao
TRADER_LEVELS = [(85, 95), (95, 103), (110, 120), (130, 145), (145, 165)]


def share_candles(token, rows):
    try:
        os.makedirs(CCACHE, exist_ok=True)
        f = os.path.join(CCACHE, f"{token}.json"); tmp = f + ".tmp"
        n = now()   # sirf POORI band ho chuki candles share karo (adhuri candle se galat signal aata tha)
        done = [r for r in rows if datetime.strptime(r["t"], "%Y-%m-%d %H:%M").replace(tzinfo=n.tzinfo)
                + timedelta(minutes=5) <= n - timedelta(seconds=2)]
        json.dump({"at": time.time(), "c": done[-4:]}, open(tmp, "w")); os.replace(tmp, f)
    except Exception:
        pass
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
                        sig["outcome"] = "JUMP"; sig["exit_px"] = None; sig["exit_t"] = None
                        out.append(sig); sig = None
                continue
            # entry ke baad wali candles
            sig["min_after"] = min(sig["min_after"], k["l"])
            if k["h"] >= tgt:
                sig["outcome"] = "B" if sig["breached"] else "A"
                sig["hit_t"] = k["t"]
                sig["candles_to_hit"] = i - [x["t"] for x in candles].index(sig["entry_t"])
                sig["exit_px"] = float(tgt); sig["exit_t"] = k["t"]
                out.append(sig); sig = None
                continue
            if k["c"] < trig and not sig["breached"]:
                sig["breached"] = True
                sig["first_breach_t"] = k["t"]
        if sig is not None:
            if final:
                sig["outcome"] = "C"
            sig["exit_px"] = candles[-1]["c"]          # C: din ka aakhri close | OPEN: abhi ka aakhri close
            sig["exit_t"] = candles[-1]["t"]
            out.append(sig)
    return out


# ───────────────────────── Angel data ─────────────────────────
def sc():
    return fetch_angel.login()


# ── DATA HUB: candle ka kaam do account (TRACKER_POOL) me bata — dono saath chalte, ek ruke to dusra le leta ──
_POOL = {"p": None}
HUB = os.path.join(CCACHE, "_hub.json")
STATS = {"late": 0}


def pool():
    if _POOL["p"] is None:
        names = [x.strip() for x in os.getenv("TRACKER_POOL", "ANGEL_RO_1,ANGEL_RO_2").split(",") if x.strip()]
        names = [n for n in names if fetch_angel.creds(n)]
        _POOL["p"] = angel_pool.Pool(names, fetch_angel.session_for, log=lambda m: print(m, flush=True))
    return _POOL["p"]


def hub_beat(close_ts, done):
    try:
        os.makedirs(CCACHE, exist_ok=True)
        tmp = HUB + ".tmp"
        json.dump({"at": time.time(), "close": close_ts, "done": done}, open(tmp, "w")); os.replace(tmp, HUB)
    except Exception:
        pass


def _rows(data):
    return [{"t": str(x[0])[:16].replace("T", " "), "o": float(x[1]), "h": float(x[2]),
             "l": float(x[3]), "c": float(x[4])} for x in (data or [])]


def fetch_parallel(jobs, deadline, want_s=None):
    """jobs: [(o, seg, day0, n)] (trader wale pehle). Har account ka ek worker; rate-limit par wo account thanda,
    kaam wapas line me — dusra account utha leta. Har option ki candle milte hi trader ke liye share.
    want_s: abhi band hui candle ("YYYY-MM-DD HH:MM"). Angel ne wo abhi tak na di ho to 3 sec baad dobara maango."""
    P = pool()
    q, lock, got, tries = deque([(j, 0.0) for j in jobs]), threading.Lock(), {}, {}
    STATS["late"] = 0

    def worker(a):
        while time.time() < deadline:
            with lock:
                if not q:
                    return                                      # kaam khatam — thanda ho to bhi ruko mat
            t = time.time()
            if a.cool_until > t and any(b.cool_until <= t for b in P.accts if b is not a):
                time.sleep(0.3); continue                       # ye thanda — kaam dusre ko lene do
            with lock:
                if not q:
                    return
                job, nb = q.popleft()
                if nb > t:                                      # abhi dobara maangne ka samay nahi
                    q.append((job, nb))
                    job = None
            if job is None:
                time.sleep(0.2); continue
            o, seg, day0, n = job
            k = str(o["t"])
            p = {"exchange": seg, "symboltoken": k, "interval": "FIVE_MINUTE",
                 "fromdate": day0.strftime("%Y-%m-%d %H:%M"), "todate": now().strftime("%Y-%m-%d %H:%M")}
            try:
                r = P.call_on(a, "getCandleData", p)
                if r and r.get("status"):
                    rows = _rows(r.get("data"))
                    share_candles(o["t"], rows)
                    got[k] = rows
                    a.ok()
                    if want_s and not any(x["t"] == want_s for x in rows):
                        tries[k] = tries.get(k, 0) + 1          # Angel ne taazi candle abhi nahi di
                        if tries[k] < 8:
                            with lock:
                                q.append((job, time.time() + 3.0))
                        else:
                            STATS["late"] += 1
                    continue
                msg = str((r or {}).get("message", "")) or "khaali jawab"
                if angel_pool.is_token(msg):
                    P.relogin(a)
                raise RuntimeError(msg)
            except Exception as e:
                if angel_pool.is_rate(e):
                    a.cool()
                else:
                    a.errs += 1
                    print(f"[hub] {a.name} candle err {str(e)[:100]}", flush=True)
                tries[k] = tries.get(k, 0) + 1
                if tries[k] < 8:
                    with lock:
                        q.appendleft((job, 0.0))

    th = [threading.Thread(target=worker, args=(a,), daemon=True) for a in P.accts]
    for x in th:
        x.start()
    for x in th:
        x.join(max(0.0, deadline - time.time()))
    return got


def prepare(market, st, prefer):
    """Spot + chain + LTP (us market ke mukhya account se) -> kin option ki candle chahiye."""
    get = lambda *a: pool().call("getMarketData", *a, prefer=prefer)
    spot, exp, ch = chain(market, get)
    if not ch:
        return None
    seg = ch[0]["x"]
    n = now()
    day0 = n.replace(hour=9, minute=15, second=0, microsecond=0)
    lt = ltps(seg, [o["t"] for o in ch], get)
    open_toks = {k.split("|")[1] for k, v in st["alerted"].items() if k.startswith(market + "|") and v == "OPEN"}
    cand = [o for o in ch if BAND[0] <= lt.get(str(o["t"]), -1) <= BAND[1] or str(o["t"]) in open_toks]
    cand.sort(key=lambda o: 0 if any(a <= lt.get(str(o["t"]), -1) < b for a, b in TRADER_LEVELS) else 1)
    return {"spot": spot, "exp": exp, "ch": ch, "seg": seg, "n": n, "day0": day0, "cand": cand,
            "pri": sum(1 for o in cand if any(a <= lt.get(str(o["t"]), -1) < b for a, b in TRADER_LEVELS))}


def hub_scan(st, close_ts):
    """5m candle band hone ke baad: dono market ki candles do account se saath-saath, phir signal hisaab."""
    t0 = time.time()
    hub_beat(close_ts, False)
    preps = {}
    for i, m in enumerate(MARKETS):
        try:
            x = prepare(m, st, i)
            if x:
                preps[m] = x
        except Exception:
            traceback.print_exc()
    # trader wale option pehle, NIFTY/SENSEX baari-baari
    lists = [[(o, p["seg"], p["day0"], p["n"]) for o in p["cand"]] for p in preps.values()]
    pri = [l[:p["pri"]] for l, p in zip(lists, preps.values())]
    rest = [l[p["pri"]:] for l, p in zip(lists, preps.values())]
    jobs = []
    for grp in (pri, rest):
        for i in range(max([len(g) for g in grp] or [0])):
            for g in grp:
                if i < len(g):
                    jobs.append(g[i])
    want_s = datetime.fromtimestamp(close_ts - 300, IST).strftime("%Y-%m-%d %H:%M")
    got = fetch_parallel(jobs, time.time() + 90, want_s) if jobs else {}
    t1 = time.time()
    hub_beat(close_ts, True)
    res = []
    for m, p in preps.items():
        try:
            r = process(m, st, prep=p, got=got)
            if r:
                res.append(r)
        except Exception:
            traceback.print_exc()
    print(f"[hub] candle {len(got)}/{len(jobs)} in {t1 - t0:.1f}s | taazi na mili {STATS['late']} | {pool().stats()}", flush=True)
    return res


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
            print("candle err:", str(e)[:120])
            if "access rate" not in str(e).lower():     # rate-limit par dobara login nahi
                fetch_angel._SESSION["sc"] = None
        time.sleep(2.5 * (a + 1))
    return []


def chain(market, get=None):
    get = get or (lambda *a: sc().getMarketData(*a))
    ex, tok = instruments.index_token(market)
    spot = float(get("LTP", {ex: [tok]})["data"]["fetched"][0]["ltp"])
    exp, ch = instruments.nearest_chain(market, spot, 10)
    return spot, exp, ch


def ltps(seg, toks, get=None):
    out = {}
    for i in range(0, len(toks), 50):
        try:
            r = get("LTP", {seg: toks[i:i + 50]}) if get else sc().getMarketData("LTP", {seg: toks[i:i + 50]})
            for d in (r.get("data") or {}).get("fetched") or []:
                out[str(d["symbolToken"])] = float(d["ltp"])
        except Exception as e:
            print("ltp err:", e)
        if not get:
            time.sleep(1.1)                       # pool apna faasla khud rakhta hai
    return out


# ───────────────────────── stats ─────────────────────────
def stats():
    if not os.path.exists(SIGNALS):
        return {}
    s = pd.read_csv(SIGNALS)
    s = s[s["outcome"].isin(["A", "B", "C"]) & (s["day"].astype(str) < now().strftime("%Y-%m-%d"))]   # aaj ka adhoora din nahi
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
                                                           "candles_to_hit", "breached", "first_breach_t", "min_after", "exit_px", "exit_t")}}
            for s in sigs]


# ───────────────────────── live loop ─────────────────────────
def process(market, st, final=False, full=False, silent=False, prep=None, got=None):
    if prep is not None:
        spot, exp, ch, seg, n, day0, cand = (prep[k] for k in ("spot", "exp", "ch", "seg", "n", "day0", "cand"))
    else:
        spot, exp, ch = chain(market)
        if not ch:
            print(market, "chain nahi"); return
        seg = ch[0]["x"]
        n = now()
        day0 = n.replace(hour=9, minute=15, second=0, microsecond=0)
    if prep is not None:
        pass
    elif full:
        cand = ch
    else:
        lt = ltps(seg, [o["t"] for o in ch])
        open_toks = {k.split("|")[1] for k, v in st["alerted"].items() if k.startswith(market + "|") and v == "OPEN"}
        cand = [o for o in ch if BAND[0] <= lt.get(str(o["t"]), -1) <= BAND[1] or str(o["t"]) in open_toks]
        # trader ke kaam wale option pehle (LTP kisi trader level ke andar)
        cand.sort(key=lambda o: 0 if any(a <= lt.get(str(o["t"]), -1) < b for a, b in TRADER_LEVELS) else 1)
    hist = stats()
    evs, rows = [], []
    for o in cand:
        if got is not None:
            cs = got.get(str(o["t"])) or []           # hub ne pehle hi laa kar share kar di
        else:
            cs = candles_today(o["t"], seg, day0, n)
            if cs and not full:
                share_candles(o["t"], cs)
        cs = [k for k in cs if datetime.strptime(k["t"], "%Y-%m-%d %H:%M").replace(tzinfo=IST) + timedelta(minutes=5)
              <= n - timedelta(seconds=5) and k["t"][:10] == n.strftime("%Y-%m-%d")]
        if got is None:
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
            if prev == cur or silent:
                continue
            # evt time: kab hua? 15 min se purana ho to chupchaap darj karo (restart par poora din dobara na aaye)
            evt_t = {"A": s.get("hit_t"), "B": s.get("hit_t"), "OPEN_BREACH": s.get("first_breach_t")}.get(cur) or s["entry_t"]
            if not final and evt_t and datetime.strptime(str(evt_t), "%Y-%m-%d %H:%M").replace(tzinfo=IST) < n - timedelta(minutes=15):
                st["alerted"][key] = cur
                continue
            x = hist.get(s["level"])
            hh = f"{100 * (x['A'] + x['B']) / x['n']:.0f}% ({x['n']})" if x else "-"
            base = {"mkt": market, "strike": name, "level": s["level"], "entry_t": s["entry_t"][11:16],
                    "entry": f"{s['entry']:.2f}", "hist": hh}
            if prev is None and cur in ("OPEN", "OPEN_BREACH"):
                evs.append({**base, "cat": "ENTRY", "evt": s["entry_t"][11:16], "res": f"target {s['tgt']}", "cn": "-"})
            if cur == "OPEN_BREACH" and prev in (None, "OPEN"):
                evs.append({**base, "cat": "NEECHE CLOSE", "evt": s["first_breach_t"][11:16], "res": f"{s['trig']} ke neeche", "cn": "-"})
            if cur in ("A", "B"):
                evs.append({**base, "cat": f"TARGET {cur}", "evt": s["hit_t"][11:16],
                            "res": "seedha" if cur == "A" else "neeche close ke baad", "cn": str(s["candles_to_hit"])})
            if cur == "C":
                evs.append({**base, "cat": "FAIL", "evt": "15:30", "res": f"low {s['min_after']:.2f}", "cn": "-"})
            if cur == "JUMP" and prev is None:
                evs.append({**base, "cat": "JUMP", "evt": s["entry_t"][11:16], "res": "seedha target ke upar", "cn": "-"})
            st["alerted"][key] = cur
    save_signals(rows)
    print(market, "cand", len(cand), "events", len(evs))
    return {"market": market, "spot": spot, "exp": str(exp), "events": evs}


CAT_ORDER = ["TARGET A", "TARGET B", "ENTRY", "NEECHE CLOSE", "FAIL", "JUMP"]
CAT_COLOR = {"TARGET A": "#c8ecd0", "TARGET B": "#e4f5d2", "ENTRY": "#d6e6fb", "NEECHE CLOSE": "#fde9c4",
             "FAIL": "#f7d0d0", "JUMP": "#e6e6e6"}


def events_jpg(results, when):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    evs = [e for r in results for e in r["events"]]
    evs.sort(key=lambda e: (CAT_ORDER.index(e["cat"]), e["mkt"], e["evt"]))
    cols = ["Category", "Mkt", "Strike", "Level", "Entry", "Entry px", "Event time", "Result", "Candles", "Level history"]
    rows = [[e["cat"], e["mkt"], e["strike"], e["level"], e["entry_t"], e["entry"], e["evt"], e["res"], e["cn"], e["hist"]] for e in evs]
    sub = " | ".join(f"{r['market']} spot {r['spot']:.2f} (exp {r['exp']})" for r in results)
    cnt = " | ".join(f"{c}: {sum(1 for e in evs if e['cat'] == c)}" for c in CAT_ORDER if any(e["cat"] == c for e in evs))
    h = 1.3 + 0.30 * (len(rows) + 1)
    fig = plt.figure(figsize=(14, h))
    fig.text(0.5, 1 - 0.35 / h, f"MONGRE LEVELS - 5m update {when} IST", ha="center", fontsize=14, fontweight="bold")
    fig.text(0.5, 1 - 0.68 / h, sub, ha="center", fontsize=9.5)
    fig.text(0.5, 1 - 0.95 / h, cnt, ha="center", fontsize=9.5, fontweight="bold")
    ax = fig.add_axes([0.01, 0.01, 0.98, (0.30 * (len(rows) + 1)) / h]); ax.axis("off")
    tb = ax.table(cellText=rows, colLabels=cols, cellLoc="center", bbox=[0, 0, 1, 1])
    tb.auto_set_font_size(False); tb.set_fontsize(9)
    for (i, j), cell in tb.get_celld().items():
        if i == 0:
            cell.set_facecolor("#1f3b57"); cell.set_text_props(color="white", fontweight="bold")
        else:
            cell.set_facecolor(CAT_COLOR.get(rows[i - 1][0], "white"))
            if j == 0:
                cell.set_text_props(fontweight="bold")
    out = os.path.join(LVL, "update.jpg")
    fig.savefig(out, dpi=130, bbox_inches="tight", pil_kwargs={"quality": 92})
    plt.close(fig)
    return out


def send_updates(results):
    # 5m update Telegram par tabhi jab repo variable TRACKER_5M_TG=1 ho (data har haal me record hota rehta hai)
    if os.getenv("TRACKER_5M_TG", "0") != "1":
        return
    evs = [e for r in results for e in r["events"]]
    if not evs:
        return
    when = now().strftime("%H:%M")
    CH = 45                       # ek photo me max 45 row
    chunks = [evs[i:i + CH] for i in range(0, len(evs), CH)]
    for k, ch in enumerate(chunks):
        res = [{**r, "events": [e for e in ch if e["mkt"] == r["market"]]} for r in results]
        tag = f" ({k + 1}/{len(chunks)})" if len(chunks) > 1 else ""
        cap = " | ".join(f"{c} {sum(1 for e in ch if e['cat'] == c)}" for c in CAT_ORDER if any(e["cat"] == c for e in ch))
        tg_photo(events_jpg(res, when + tag), f"5m update {when}{tag}: {cap}")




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


# ───────────────────────── /status photo table ─────────────────────────
def table_png(day=None):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    n = now()
    day = day or n.strftime("%Y-%m-%d")
    allr = pd.read_csv(SIGNALS) if os.path.exists(SIGNALS) else pd.DataFrame(
        columns=["market", "strike", "cp", "day", "level", "entry_t", "entry", "outcome", "hit_t", "candles_to_hit", "breached", "min_after"])
    td = allr[allr["day"] == day].copy()
    done_all = allr[allr["outcome"].isin(["A", "B", "C"]) & (allr["day"].astype(str) < day)]   # pichhle poore din
    # summary rows
    srows = []
    for trig, tgt in LEVELS:
        lv = f"{trig}->{tgt}"
        t = td[td["level"] == lv]
        a, b, c = (int((t["outcome"] == x).sum()) for x in ("A", "B", "C"))
        op = int(t["outcome"].eq("OPEN").sum())
        fin = a + b + c
        h = done_all[done_all["level"] == lv]
        ha, hb, hc = (int((h["outcome"] == x).sum()) for x in ("A", "B", "C"))
        hn = ha + hb + hc
        srows.append([lv, int((t["market"] == "NIFTY").sum()), int((t["market"] == "SENSEX").sum()), len(t) - int(t["outcome"].eq("JUMP").sum()),
                      a, b, c, op,
                      f"{100 * (a + b) / fin:.1f}%" if fin else "-",
                      f"{100 * b / (b + c):.1f}%" if (b + c) else "-",
                      f"{hn}" if hn else "0",
                      f"{100 * (ha + hb) / hn:.1f}%" if hn else "-"])
    tot = [sum(r[i] for r in srows) for i in range(1, 8)]
    ft = tot[3] + tot[4] + tot[5]
    srows.append(["TOTAL", *tot, f"{100 * (tot[3] + tot[4]) / ft:.1f}%" if ft else "-",
                  f"{100 * tot[4] / (tot[4] + tot[5]):.1f}%" if (tot[4] + tot[5]) else "-",
                  str(sum(int(r[10]) for r in srows)), "-"])
    scols = ["Level", "NIFTY", "SENSEX", "Signals", "A clean", "B recover", "C fail", "Open", "Hit% (A+B)", "B/(B+C)", "Total history", "History hit%"]
    # detail rows
    lab_map = {"A": "A clean", "B": "B recover", "C": "C fail", "JUMP": "JUMP", "OPEN": "OPEN"}
    drows = []
    for _, r in td.sort_values("entry_t").iterrows():
        o = r["outcome"]
        if o == "OPEN" and str(r.get("breached")) == "True":
            o_s = "OPEN (below trig)"
        else:
            o_s = lab_map.get(o, o)
        hit = str(r["hit_t"])[11:16] if isinstance(r["hit_t"], str) else "-"
        cth = int(r["candles_to_hit"]) if pd.notna(r["candles_to_hit"]) else "-"
        drows.append([str(r["entry_t"])[11:16], r["market"], f"{int(r['strike'])} {r['cp']}", r["level"],
                      f"{float(r['entry']):.2f}", o_s, hit, cth, f"{float(r['min_after']):.2f}"])
    dcols = ["Entry", "Mkt", "Strike", "Level", "Entry px", "Status", "Target time", "Candles", "Low after"]
    h = 1.6 + 0.32 * (len(srows) + 1) + (0.6 + 0.30 * (len(drows) + 1) if drows else 0.5)
    fig = plt.figure(figsize=(13, h))
    fig.suptitle(f"MONGRE LEVEL TRACKER - {day} (till {n.strftime('%H:%M')} IST)", fontsize=14, fontweight="bold", y=0.995)
    top = 1 - 0.75 / h
    sh = 0.32 * (len(srows) + 1) / h
    ax = fig.add_axes([0.01, top - sh, 0.98, sh]); ax.axis("off")
    tb = ax.table(cellText=srows, colLabels=scols, cellLoc="center", bbox=[0, 0, 1, 1])
    tb.auto_set_font_size(False); tb.set_fontsize(9)
    for (i, j), cell in tb.get_celld().items():
        if i == 0:
            cell.set_facecolor("#1f3b57"); cell.set_text_props(color="white", fontweight="bold")
        elif i == len(srows):
            cell.set_facecolor("#e8eef5"); cell.set_text_props(fontweight="bold")
        elif j in (4, 5) and srows[i - 1][j]:
            cell.set_facecolor("#dff3e3")
        elif j == 6 and srows[i - 1][j]:
            cell.set_facecolor("#f9e0e0")
    if drows:
        dh = 0.30 * (len(drows) + 1) / h
        ax2 = fig.add_axes([0.01, max(0.005, top - sh - 0.55 / h - dh), 0.98, dh]); ax2.axis("off")
        ax2.set_title("Aaj ke saare signal", fontsize=11, loc="left", fontweight="bold")
        t2 = ax2.table(cellText=drows, colLabels=dcols, cellLoc="center", bbox=[0, 0, 1, 1])
        t2.auto_set_font_size(False); t2.set_fontsize(8.5)
        for (i, j), cell in t2.get_celld().items():
            if i == 0:
                cell.set_facecolor("#1f3b57"); cell.set_text_props(color="white", fontweight="bold")
            elif j == 5:
                v = drows[i - 1][5]
                cell.set_facecolor("#dff3e3" if v.startswith(("A", "B")) else "#f9e0e0" if v.startswith("C") else "#fff6d6" if v.startswith("OPEN") else "white")
    else:
        fig.text(0.02, 0.02, "Aaj abhi tak koi signal nahi.", fontsize=11)
    out = os.path.join(LVL, "status.png")
    fig.savefig(out, dpi=140, bbox_inches="tight")
    plt.close(fig)
    return out


def tg_photo(path, caption=""):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("[photo skip]", path); return
    with open(path, "rb") as f:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendPhoto",
                          data={"chat_id": chat, "caption": caption[:1000]}, files={"photo": f}, timeout=60)
    print("telegram photo:", r.status_code)


HELP = ("🤖 Commands:\n/trade — aaj ke trader (Niyam A) ke saare trade + NET (photo)\n/status — aaj ka level record (photo table, abhi tak ka)\n"
        "/pnl — har signal par trade: 1 lot P&L, 2 lot P&L, ek saath max fund (3 photo)\n"
        "/report_din — level tracker ka poora din ka summary\n/hunt — MONGRE HUNT (logic khoj) ka haal\n/best — khoj ke top logic\n/report — khoj ki Excel\n/help — ye list")


def trade_report():
    """LIVE (asli) aur PAPER — dono khaate ki alag table."""
    today = now().strftime("%Y-%m-%d")
    sent = 0
    for label, fn in (("LIVE", "mongre_level_state_live.json"), ("PAPER", "mongre_level_state.json")):
        sp = os.path.join(ROOT, "live", fn)
        try:
            if os.path.exists(sp) and json.load(open(sp, encoding="utf-8")).get("day") == today:
                _trade_report_one(sp, label); sent += 1
        except Exception as e:
            tg(f"⚠ {label} table nahi bani: {e}")
    if not sent:
        tg("Aaj abhi tak trader ka koi record nahi.")


def _trade_report_one(sp, label):
    st = json.load(open(sp, encoding="utf-8"))
    c, op = st.get("closed", []), st.get("positions", [])
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    rows = [[x.get("e_t", "")[:5] + "-" + x["t"][:5], x["s"], x["lv"], x["qty"], f"{x['in']:.2f}", f"{x['out']:.2f}", x["why"],
             f"{x.get('gross', x['net']):+,.2f}", f"{x.get('chg', 0):,.2f}", f"{x['net']:+,.2f}"] for x in c]
    rows += [[p["entry_t"][:5], p["o"]["s"], f"{p['trig']}->{p['tgt']}", p["qty"], f"{p['fill']:.2f}", "-", "KHULA", "-", "-", "-"] for p in op]
    net = sum(x["net"] for x in c)
    gsum = sum(x.get("gross", x["net"]) for x in c); csum = sum(x.get("chg", 0) for x in c)
    rows.append(["TOTAL", f"{len(c)} band, {len(op)} khule", "", "", "", "", f"jeet {sum(1 for x in c if x['net'] > 0)}/haar {sum(1 for x in c if x['net'] <= 0)}",
                 f"{gsum:+,.2f}", f"{csum:,.2f}", f"{net:+,.2f}"])
    cols = ["Entry-Exit", "Option", "Level", "Qty", "Entry", "Exit", "Kaise", "Gross Rs", "Charges Rs", "Net Rs"]
    h = 1.3 + 0.3 * (len(rows) + 1)
    fig = plt.figure(figsize=(14, h))
    fig.text(.5, 1 - .35 / h, f"MONGRE TRADER [{label}] - {st.get('day')} | fund Rs {st.get('cap') or 0:,.0f} | NET Rs {net:,.2f} (charges shamil)",
             ha="center", fontsize=13, fontweight="bold")
    fig.text(.5, 1 - .7 / h, "Niyam: pehle 2 lot, fund kam to 1 lot | SL 18% | target ke baad 1pt trail | charges Angel ke hisaab se", ha="center", fontsize=9.5, color="#444")
    ax = fig.add_axes([.01, .01, .98, .3 * (len(rows) + 1) / h]); ax.axis("off")
    tb = ax.table(cellText=rows, colLabels=cols, cellLoc="center", bbox=[0, 0, 1, 1]); tb.auto_set_font_size(False); tb.set_fontsize(9)
    for (i, j), cell in tb.get_celld().items():
        if i == 0:
            cell.set_facecolor("#1f3b57"); cell.set_text_props(color="white", fontweight="bold")
        elif rows[i - 1][0] == "TOTAL":
            cell.set_facecolor("#e8eef5"); cell.set_text_props(fontweight="bold")
        elif j in (7, 9) and rows[i - 1][j] not in ("-",):
            cell.set_facecolor("#dff3e3" if not rows[i - 1][j].startswith("-") else "#f9e0e0")
    out = os.path.join(LVL, f"trades_{label.lower()}.jpg")
    fig.savefig(out, dpi=130, bbox_inches="tight", pil_kwargs={"quality": 92}); plt.close(fig)
    tg_photo(out, f"[{label}] Trader aaj: {len(c)} band, {len(op)} khule | gross Rs {gsum:+,.2f} | charges Rs {csum:,.2f} | realised NET Rs {net:+,.2f}")


def handle_cmd(text):
    cmd = text.strip().split()[0].split("@")[0].lower().lstrip("/") if text.strip() else ""
    if cmd in ("tlog", "log", "check"):
        try:
            import re as _re
            for label, fn in (("LIVE", "mongre_level_log_live.txt"), ("PAPER", "mongre_level_log.txt")):
                fp = os.path.join(ROOT, "live", fn)
                if not os.path.exists(fp):
                    continue
                lines = open(fp, encoding="utf-8").read().splitlines()[-20:]
                txt = "\n".join(_re.sub(r"bot\d+:[\w-]+", "bot***", l)[:180] for l in lines) or "(log khaali)"
                tg(f"🩺 {label} TRADER LOG (aakhri 20 line):\n" + txt[-3900:])
            fl = []
            for nm in ("A", "B"):                          # live feed (WebSocket) ki haalat
                try:
                    st = json.load(open(os.path.join(ROOT, "live", f"feed_{nm}", "state.json")))
                    age = time.time() - st.get("at", 0)
                    fl.append(f"FEED {nm}: {'✅ chalu' if st.get('ok') and age < 3 else '❌ band'} | likha {age:.0f}s pehle | "
                              f"token {len(st.get('sub') or {})} | tick {st.get('ticks', 0)} | dobara jode {st.get('reconnects', 0)} | samay-farq {st.get('off')}")
                except Exception as e:
                    fl.append(f"FEED {nm}: ❌ padh nahi paaya ({type(e).__name__})")
                lp = os.path.join(ROOT, "live", f"feed_{nm}", "log.txt")
                if os.path.exists(lp):
                    fl += ["  " + l[:160] for l in open(lp, encoding="utf-8").read().splitlines()[-3:]]
            tg("📡 LIVE FEED (WebSocket):\n" + "\n".join(fl)[-3900:])
        except Exception as e:
            tg(f"trader log nahi mila: {type(e).__name__}")
        return
    if cmd in ("trade", "trades", "trader", "update"):
        trade_report()
    elif cmd in ("pnl", "p&l", "profit"):
        import pnl_report
        tg("⏳ P&L bana raha hoon — poore din ka data dobara padh raha hoon (lagbhag 1 minute)...")
        for m in MARKETS:
            try:
                process(m, CUR_STATE, full=True, silent=True)
            except Exception:
                traceback.print_exc()
        for f, cap in pnl_report.make_all(SIGNALS, LVL, now()):
            tg_photo(f, cap)
    elif cmd in ("report_din", "din"):
        eod_report({})
    elif cmd in ("status", "levels", "level"):
        tg_photo(table_png(), "A = seedha target | B = trigger ke neeche close ke baad target | C = fail | Open = abhi chalu")
    elif cmd in ("hunt", "best", "report"):
        try:
            import run_cloud as rc
            asof = f"(khoj ka data {HUNT_ASOF} tak ka)"
            if cmd == "hunt":
                rc.tg(rc.status_text() + "\n" + asof)
            elif cmd == "best":
                rc.tg(rc.best_text() + "\n" + asof)
            else:
                for m in ("NIFTY", "SENSEX"):
                    csv = os.path.join(rc.RES, m, rc.lab.RESULTS_FILE)
                    if os.path.exists(csv):
                        x = os.path.join(rc.RES, m, "hunt_results.xlsx")
                        rc.lab.write_xlsx(csv, x)
                        rc.tg_doc(x, f"{m} hunt table {asof}")
        except Exception as e:
            tg(f"⚠ {cmd} fail: {e}")
    else:
        tg(HELP)


HUNT_ASOF = now().strftime("%d %b %H:%M")
CUR_STATE = {"alerted": {}}
OFFSET = os.path.join(LVL, "tg_offset.json")


def listen(seconds):
    """seconds tak Telegram commands suno (sleep ki jagah)."""
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), str(os.getenv("TELEGRAM_CHAT_ID") or "")
    end = time.time() + max(1, seconds)
    if not tok or not chat:
        time.sleep(max(1, seconds)); return
    off = json.load(open(OFFSET)).get("offset", 0) if os.path.exists(OFFSET) else 0
    while time.time() < end:
        try:
            to = int(max(1, min(20, end - time.time())))
            r = requests.get(f"https://api.telegram.org/bot{tok}/getUpdates",
                             params={"offset": off, "timeout": to}, timeout=to + 10).json()
            for u in r.get("result", []):
                off = u["update_id"] + 1
                msg = u.get("message") or u.get("edited_message") or {}
                if str((msg.get("chat") or {}).get("id")) != chat:
                    continue
                print("command:", msg.get("text"))
                try:
                    handle_cmd(msg.get("text") or "")
                except Exception as e:
                    traceback.print_exc()
                    tg(f"⚠ command fail: {e}")
            os.makedirs(LVL, exist_ok=True)
            json.dump({"offset": off}, open(OFFSET, "w"))
        except Exception as e:
            print("listen err:", e)
            time.sleep(3)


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
    # 3) P&L photos
    try:
        import pnl_report
        for f, cap in pnl_report.make_all(SIGNALS, LVL, now()):
            tg_photo(f, "DIN KA " + cap)
    except Exception:
        traceback.print_exc()
    # 4) CSV file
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
    global CUR_STATE
    os.makedirs(LVL, exist_ok=True)
    st = load_state()
    CUR_STATE = st
    while time.time() - T0 < JOB_BUDGET_S:
        n = now()
        wd, hm = n.weekday(), (n.hour, n.minute)
        today = n.strftime("%Y-%m-%d")
        if wd < 5 and (9, 15) <= hm < (15, 31):
            # agli 5m candle close + 20 sec tak ruko
            nxt = n.replace(second=0, microsecond=0) + timedelta(minutes=5 - n.minute % 5)
            wait = (nxt - n).total_seconds() + 45     # trader (+20s) pehle apni candle le le; tracker sirf record ke liye, baad me
            if time.time() - T0 + wait > JOB_BUDGET_S:
                break
            listen(wait)
            res = []
            try:
                use_hub = bool(pool())
            except Exception:
                traceback.print_exc(); use_hub = False
            if use_hub:
                res = hub_scan(st, nxt.timestamp())
            else:                                   # pool ka koi account nahi chala — purana tareeka (ek account)
                for m in MARKETS:
                    try:
                        r = process(m, st)
                        if r:
                            res.append(r)
                    except Exception:
                        traceback.print_exc()
                        fetch_angel._SESSION["sc"] = None
            try:
                send_updates(res)
            except Exception:
                traceback.print_exc()
            save_state(st)
            continue
        if wd < 5 and hm >= (15, 31) and st.get("eod") != today:
            res = []
            for m in MARKETS:
                try:
                    r = process(m, st, final=True, full=True)
                    if r:
                        res.append(r)
                except Exception:
                    traceback.print_exc()
            try:
                send_updates(res)
            except Exception:
                traceback.print_exc()
            if today not in st.get("backfilled", []) and not st.get("backfilled"):
                try:
                    k = backfill(st)
                    if os.getenv("TRACKER_5M_TG", "0") == "1":
                        tg(f"🗂 LEVEL TRACKER: chalu contracts ka pichhla data jod diya — {k} signal record hue.")
                except Exception:
                    traceback.print_exc()
            if os.getenv("EOD_AUTO_REPORT", "0") == "1":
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
        listen(min(wait, left))
    save_state(st)


if __name__ == "__main__":
    main()
