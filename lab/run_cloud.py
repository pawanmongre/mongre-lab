#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
MONGRE LAB — kabhi na rukne wali khoj (MISSION.md dekho). GitHub Actions har ghante chalata hai.
  BRAHMA (AI)      — khud naya logic sochta hai (4 roop baari-baari), kabhi repeat nahi
  PARASHURAM       — har logic ko har market condition me galat sabit karne ki koshish (numbers)
  SHUKRA (AI)      — haar ki wajah dhundta hai, BRAHMA ko agla kadam batata hai
  KUBER            — CHAMPION logic ko roz ke naye data par paper me chala kar P&L Telegram par
  YAMA             — forward test me fail CHAMPION ko hata deta hai
Speed: mahine ke budget (MONTHLY_BUDGET_USD) ko bache hue ghanto me baant kar har run ke rounds khud tay hote hain.
"""
import json, math, os, sys, traceback
from datetime import datetime, timedelta

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import strategy_lab as lab
import fetch_angel
import global_data
import kuber
import oi_collector

ROOT = lab.ROOT
RES = os.path.join(ROOT, "results")
META = os.path.join(RES, "cloud_meta.json")
HEARTBEAT = os.path.join(ROOT, "status", "HEARTBEAT.md")
PROVIDER = os.getenv("LAB_PROVIDER", "anthropic")
TIME_BUDGET = int(os.getenv("LAB_TIME_BUDGET_S", "1200"))
MAX_ROUNDS_PER_RUN = int(os.getenv("MAX_ROUNDS_PER_RUN", "40"))
DEFAULT_ROUND_COST = 0.0015


def now_ist():
    return datetime.now(lab.IST)


def tg(text):
    tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
    if not tok or not chat:
        print("[telegram skip]", text[:200]); return
    try:
        r = requests.post(f"https://api.telegram.org/bot{tok}/sendMessage",
                          data={"chat_id": chat, "text": text[:4000]}, timeout=20)
        print("telegram:", r.status_code, "ok" if r.status_code == 200 else r.text[:150])
    except Exception as e:
        print("telegram error:", e)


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


def on_event(kind, market, r):
    if kind == "EXHAUSTED":
        tg(f"🧱 {market}: BRAHMA lagatar {r['streak']} baar purane/band idea de raha hai "
           f"({r['families']} idea-family aazmayi ja chuki). Feature-bhasha badhane ka samay — Claude se kaho.")
        return
    if kind == "SURVIVOR":
        tg(f"🟡 {market} SURVIVOR — R{r['round']}: {r['brahma_hindi']}\n"
           f"PARASHURAM ke saare {r['attacks_total']} hamle jhele (train+val). Lekin holdout par "
           f"{r['hold_passed']}/{r['hold_total']} — anjaan data par toot gaya, isliye CHAMPION nahi.\n"
           f"Khoj jaari hai.")
        return
    added = kuber.consider(RES, market, r, now_ist().strftime("%Y-%m-%d"))
    tg(f"🏆🏆 {market} CHAMPION MILA — R{r['round']}\n{r['brahma_hindi']}\n"
       f"Har condition me profit: {r['attacks_passed']}/{r['attacks_total']} hamle (train+val) + "
       f"holdout {r['hold_passed']}/{r['hold_total']} (agents ne ye data kabhi nahi dekha)\n"
       f"Validation: {r['val_trades']} trade, {r['val_net_pts']} pts | Holdout: {r['hold_trades']} trade, {r['hold_net_pts']} pts\n"
       f"Logic: {r['neuralese_spec'][:600]}\n"
       + ("KUBER ne paper forward-test shuru kiya (kal se roz P&L).\n" if added else "")
       + "⚠ Backtest ka CHAMPION bhi asli market me fail ho sakta hai. KUBER ka forward test hi asli imtihaan hai. "
         "Khoj jaari hai — aur CHAMPION dhunde ja rahe hain.")


def rounds_this_run(market):
    """Bache budget ko mahine ke bache ghanton me baraabar baanto."""
    if PROVIDER == "mock":
        return 3
    n = now_ist()
    month = n.strftime("%Y-%m")
    spent, costs = 0.0, []
    for m in ("NIFTY", "SENSEX"):
        sp = os.path.join(RES, m, lab.STATE_FILE)
        if os.path.exists(sp):
            spent += json.load(open(sp, encoding="utf-8")).get("spend", {}).get(month, 0.0)
        csv = os.path.join(RES, m, lab.RESULTS_FILE)
        if os.path.exists(csv):
            import pandas as pd
            costs += pd.read_csv(csv, encoding="utf-8-sig", usecols=["cost_usd"])["cost_usd"].tail(50).tolist()
    avg = (sum(costs) / len(costs)) if costs else DEFAULT_ROUND_COST
    avg = max(avg, 0.0003)
    nxt = (n.replace(day=1) + timedelta(days=32)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    hours_left = max(1.0, (nxt - n).total_seconds() / 3600)
    remaining = lab.MONTHLY_BUDGET_USD - spent
    r = math.floor(remaining / hours_left / avg)
    r = max(0, min(MAX_ROUNDS_PER_RUN, r))
    if r == 0 and remaining > avg:
        r = 1
    print(f"pacing: kharch ${spent:.4f}/{lab.MONTHLY_BUDGET_USD} | avg ${avg:.6f}/round | {hours_left:.1f} ghante baaki -> {r} round")
    return r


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
    if os.getenv("HUNT_DAILY_REPORT", "0") != "1" or n.hour < 21 or meta.get("last_summary") == today:
        return
    import pandas as pd
    lines = [f"📊 MONGRE HUNT — roz ki report {today}"]
    for m in ("NIFTY", "SENSEX"):
        csv = os.path.join(RES, m, lab.RESULTS_FILE)
        if not os.path.exists(csv):
            continue
        lab.write_xlsx(csv, os.path.join(RES, m, "hunt_results.xlsx"))
        a = pd.read_csv(csv, encoding="utf-8-sig")
        t = a[a["time_ist"].astype(str).str.startswith(today)]
        vc = a["verdict"].value_counts().to_dict()
        best = a.assign(p=a["attacks_passed"] / a["attacks_total"]).sort_values(["p", "val_net_pts"], ascending=False).head(1)
        lines.append(f"\n{m}: aaj {len(t)} logic, kul {len(a)} | idea-family {a['family'].nunique()} | "
                     f"CHAMPION {vc.get('CHAMPION', 0)}, SURVIVOR {vc.get('SURVIVOR', 0)}, WEAK {vc.get('WEAK', 0)}, "
                     f"REJECT {vc.get('REJECT', 0)}")
        if len(best):
            b = best.iloc[0]
            lines.append(f"  Sabse kareeb: R{b['round']} {b['brahma_hindi']} — {b['attacks_passed']}/{b['attacks_total']} "
                         f"hamle jhele | fail: {str(b['failed_conditions'])[:120]}")
        allf = " ".join(a["failed_conditions"].dropna().astype(str)).split()
        if allf:
            top = pd.Series(allf).value_counts().head(5)
            lines.append("  Sabse zyada kahan haarte hain: " + ", ".join(f"{k} ({v})" for k, v in top.items()))
        lines.append(f"  AI kharcha aaj ${t['cost_usd'].sum():.4f}, kul ${a['cost_usd'].sum():.4f}")
    lines.append(f"\nOption-chain recorder: {oi_collector.days_collected()} din ka OI/PCR jama "
                 f"(BRAHMA ko {lab.OI_MIN_DAYS} din par milega)")
    pf = kuber.load_portfolio(RES)
    lines.append(f"\nKUBER portfolio: NIFTY {len(pf.get('NIFTY', []))}, SENSEX {len(pf.get('SENSEX', []))} CHAMPION")
    tg("\n".join(lines))
    for m in ("NIFTY", "SENSEX"):
        tg_doc(os.path.join(RES, m, "hunt_results.xlsx"), f"{m} — BRAHMA / PARASHURAM / SHUKRA table ({today})")
    meta["last_summary"] = today


def status_text():
    import pandas as pd
    n = now_ist()
    today = n.strftime("%Y-%m-%d")
    lines = [f"🔎 MONGRE HUNT status — {n.strftime('%d %b %H:%M')} IST"]
    spent = 0.0
    for m in ("NIFTY", "SENSEX"):
        csv = os.path.join(RES, m, lab.RESULTS_FILE)
        sp = os.path.join(RES, m, lab.STATE_FILE)
        if os.path.exists(sp):
            spent += json.load(open(sp, encoding="utf-8")).get("spend", {}).get(n.strftime("%Y-%m"), 0.0)
        if not os.path.exists(csv):
            continue
        a = pd.read_csv(csv, encoding="utf-8-sig")
        t = a[a["time_ist"].astype(str).str.startswith(today)]
        vc = a["verdict"].value_counts().to_dict()
        best = a.assign(p=a["attacks_passed"] / a["attacks_total"]).sort_values("p", ascending=False).head(1)
        bp = f"{int(best.iloc[0]['attacks_passed'])}/{int(best.iloc[0]['attacks_total'])}" if len(best) else "-"
        last = str(a["time_ist"].iloc[-1])[11:16] if len(a) else "-"
        lines.append(f"\n{m}: aaj {len(t)} logic | kul {len(a)} | aakhri {last}\n"
                     f"  CHAMPION {vc.get('CHAMPION', 0)}, SURVIVOR {vc.get('SURVIVOR', 0)}, WEAK {vc.get('WEAK', 0)}, "
                     f"REJECT {vc.get('REJECT', 0)} | sabse kareeb {bp} check paar")
    lines.append(f"\nAI kharcha is mahine: ${spent:.4f} / ${lab.MONTHLY_BUDGET_USD}")
    lines.append(f"Option-chain recorder: {oi_collector.days_collected()} din jama")
    pf = kuber.load_portfolio(RES)
    lines.append(f"KUBER portfolio: NIFTY {len(pf.get('NIFTY', []))}, SENSEX {len(pf.get('SENSEX', []))}")
    return "\n".join(lines)


def best_text(k=5):
    import pandas as pd
    out = ["🏅 Sabse kareeb pahunche logic (har market ke top)"]
    for m in ("NIFTY", "SENSEX"):
        csv = os.path.join(RES, m, lab.RESULTS_FILE)
        if not os.path.exists(csv):
            continue
        a = pd.read_csv(csv, encoding="utf-8-sig")
        a = a.assign(p=a["attacks_passed"] / a["attacks_total"]).sort_values(["p", "val_net_pts"], ascending=False).head(k)
        out.append(f"\n{m}:")
        for _, r in a.iterrows():
            out.append(f"• R{r['round']} {str(r['brahma_hindi'])[:55]}\n  {r['verdict']} | {int(r['attacks_passed'])}/{int(r['attacks_total'])} check | "
                       f"val {r['val_net_pts']} pts | haara: {str(r['failed_conditions'])[:70]}")
    return "\n".join(out)


def status_ping(meta):
    """Har 3 ghante chhota status — taaki pata rahe khoj chal rahi hai."""
    import time as _t
    n = now_ist()
    if not (n.weekday() < 5 and (9, 15) <= (n.hour, n.minute) <= (15, 30)):
        return          # market band ke baad sirf maangne par (/hunt)
    if _t.time() - meta.get("last_status_ts", 0) < 3 * 3600 - 600:
        return
    tg(status_text())
    meta["last_status_ts"] = _t.time()


def heartbeat(meta):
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
    for name, fn in (("global", lambda: global_data.update()),
                     ("oi", lambda: oi_collector.snapshot(fetch_angel.login()) if oi_collector.market_open(now_ist()) else "market band")):
        try:
            print(f"{name}:", fn())
        except Exception as e:
            print(f"{name} fail:", e)
    lab.load_aux(os.path.join(ROOT, "data"))
    try:
        kuber_yama()
    except Exception:
        traceback.print_exc()

    total = rounds_this_run(None)
    half = {"NIFTY": (total + 1) // 2, "SENSEX": total // 2}
    if meta["runs"] % 2 == 0:
        half = {"NIFTY": total // 2, "SENSEX": (total + 1) // 2}
    tb = TIME_BUDGET // 2
    for m in ("NIFTY", "SENSEX"):
        data = os.path.join(ROOT, "data", f"{m}_5m.csv")
        if half[m] <= 0 or not os.path.exists(data):
            continue
        try:
            lab.run_rounds(m, data, os.path.join(RES, m), PROVIDER, half[m], tb, on_event)
        except Exception:
            traceback.print_exc()
    for fn in (daily_summary, status_ping, heartbeat):
        try:
            fn(meta)
        except Exception:
            traceback.print_exc()
    json.dump(meta, open(META, "w"))


if __name__ == "__main__":
    main()
