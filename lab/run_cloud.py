#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
GitHub Actions har 2 ghante me ise chalata hai. 4 agents:
  BRAHMA (AI)   — naya logic banata hai (3 roop: trend / mean-reversion / levels, baari-baari)
  SHUKRA (AI)   — logic ki kamiyan dhundta hai
  KUBER         — pass hui strategies ko roz ke naye data par paper me chala kar P&L Telegram par bhejta hai
  YAMA          — forward test me fail strategy ko portfolio se hatata hai
Data aur results GitHub ke private cache me rehte hain (public repo me sirf code).
"""
import json, os, sys, traceback
from datetime import datetime

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategy_lab as lab
import fetch_angel
import kuber

ROOT = lab.ROOT
RES = os.path.join(ROOT, "results")
META = os.path.join(RES, "cloud_meta.json")
HEARTBEAT = os.path.join(ROOT, "status", "HEARTBEAT.md")
PROVIDER = os.getenv("LAB_PROVIDER", "anthropic")
ROUNDS = int(os.getenv("ROUNDS_PER_RUN", "1"))
TIME_BUDGET = int(os.getenv("LAB_TIME_BUDGET_S", "150"))


def now_ist():
    return datetime.now(lab.IST)


def tg(text):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("[telegram skip]", text[:200]); return
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "text": text[:4000]}, timeout=20)
        print("telegram:", r.status_code, r.text[:120] if r.status_code != 200 else "ok")
    except Exception as e:
        print("telegram error:", e)


def tg_doc(path, caption=""):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat or not os.path.exists(path):
        return
    try:
        with open(path, "rb") as f:
            requests.post(f"https://api.telegram.org/bot{tok}/sendDocument",
                          data={"chat_id": chat, "caption": caption[:1000]}, files={"document": f}, timeout=60)
    except Exception as e:
        print("telegram doc error:", e)


def on_promising(market, r):
    added = kuber.consider(RES, market, r, now_ist().strftime("%Y-%m-%d"))
    tg(f"🟢 MONGRE LAB — PROMISING ({market})\n"
       f"Round {r['round']} | {r['brahma_hindi']}\n"
       f"Validation: {r['val_trades']} trade, net {r['val_net_pts']} pts, PF {r['val_pf']}, win {r['val_win%']}%\n"
       f"Holdout (agents ne kabhi nahi dekha): {r['hold_trades']} trade, net {r['hold_net_pts']} pts\n"
       f"SHUKRA: {r['shukra_hindi']}\n"
       + ("✅ KUBER portfolio me jodi gayi — kal se paper forward test.\n" if added else
          "KUBER: portfolio me nahi li (holdout/validation shart poori nahi ya behtar strategy pehle se hai).\n")
       + "⚠ Sirf research. Paper test ke bina live mat karo.")


def kuber_yama():
    reports = []
    for m in ("NIFTY", "SENSEX"):
        try:
            reports += kuber.run_paper(RES, m, os.path.join(ROOT, "data", f"{m}_5m.csv"))
        except Exception:
            traceback.print_exc()
    removed = kuber.yama(RES)
    txt = kuber.report_text(RES, reports)
    if removed:
        txt = (txt or "") + "\n\n☠ YAMA — portfolio se hatayi gayi:\n" + "\n".join(
            f"  {m}: {s['hi'][:50]} — {why}" for m, s, why in removed)
    if txt:
        tg(txt)


def daily_summary(meta):
    n = now_ist()
    today = n.strftime("%Y-%m-%d")
    if n.hour < 20 or meta.get("last_summary") == today:
        return
    import pandas as pd
    lines = [f"📊 MONGRE LAB — roz ki report {today}"]
    for m in ("NIFTY", "SENSEX"):
        csv = os.path.join(RES, m, "lab_results.csv")
        if not os.path.exists(csv):
            continue
        xlsx = os.path.join(RES, m, "lab_results.xlsx")
        lb = lab.write_xlsx(csv, xlsx)
        allr = pd.read_csv(csv, encoding="utf-8-sig")
        t = allr[allr["time_ist"].astype(str).str.startswith(today)]
        lines.append(f"\n{m}: aaj {len(t)} round, kul {len(allr)} | PROMISING kul "
                     f"{int((allr['verdict'] == 'PROMISING').sum())} | AI kharcha aaj ${t['cost_usd'].sum():.4f}, "
                     f"kul ${allr['cost_usd'].sum():.4f}")
        if len(lb):
            b = lb.iloc[0]
            lines.append(f"  Best: R{b['round']} {b['brahma_hindi']} | val {b['val_net_pts']} pts "
                         f"({b['val_trades']}t) | holdout {b['hold_net_pts']} pts")
    pf = kuber.load_portfolio(RES)
    lines.append(f"\nKUBER portfolio: NIFTY {len(pf.get('NIFTY', []))}, SENSEX {len(pf.get('SENSEX', []))} strategy")
    tg("\n".join(lines))
    for m in ("NIFTY", "SENSEX"):
        tg_doc(os.path.join(RES, m, "lab_results.xlsx"), f"{m} — BRAHMA + SHUKRA table ({today})")
    tg_doc(os.path.join(RES, "kuber_paper_trades.csv"), f"KUBER paper trades ({today})")
    meta["last_summary"] = today


def heartbeat(meta):
    """Din me ek baar chhoti public file — repo 'active' rahe (60-din wala niyam). Koi strategy detail nahi."""
    today = now_ist().strftime("%Y-%m-%d")
    if meta.get("last_heartbeat") == today:
        return
    os.makedirs(os.path.dirname(HEARTBEAT), exist_ok=True)
    open(HEARTBEAT, "w", encoding="utf-8").write(f"# MONGRE LAB heartbeat\n\nLast active day (IST): {today}\n"
                                                 f"Runs so far: {meta.get('runs', 0)}\n")
    meta["last_heartbeat"] = today


def main():
    os.makedirs(RES, exist_ok=True)
    meta = json.load(open(META)) if os.path.exists(META) else {"runs": 0}
    meta["runs"] = meta.get("runs", 0) + 1

    try:
        fetch_angel.update_all()
    except Exception as e:
        print("Angel fetch fail:", e)
        d = now_ist().strftime("%Y-%m-%d")
        if meta.get("last_fetch_error_day") != d:
            tg(f"⚠ MONGRE LAB: Angel data fetch fail — purane data se kaam chal raha hai.\n{str(e)[:300]}")
            meta["last_fetch_error_day"] = d

    try:
        kuber_yama()
    except Exception:
        traceback.print_exc()

    market = "NIFTY" if meta["runs"] % 2 == 1 else "SENSEX"
    data = os.path.join(ROOT, "data", f"{market}_5m.csv")
    if not os.path.exists(data):
        other = "SENSEX" if market == "NIFTY" else "NIFTY"
        market, data = other, os.path.join(ROOT, "data", f"{other}_5m.csv")
    if os.path.exists(data):
        try:
            lab.run_rounds(market, data, os.path.join(RES, market), PROVIDER, ROUNDS, TIME_BUDGET, on_promising)
        except Exception:
            traceback.print_exc()
    else:
        print("koi data file nahi — pehle Angel fetch theek karo")

    for fn in (daily_summary, heartbeat):
        try:
            fn(meta)
        except Exception:
            traceback.print_exc()
    json.dump(meta, open(META, "w"))


if __name__ == "__main__":
    main()
