#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Telegram se COMMAND sunta hai (do runs ke beech ke intezaar me) aur turant jawab deta hai.
Sirf aapke TELEGRAM_CHAT_ID se aaye message maane jaate hain — koi aur bheje to ignore.
Commands:  /status  /best  /report  /help
"""
import json, os, sys, time

import requests

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import run_cloud as rc

TOK, CHAT = os.getenv("TELEGRAM_BOT_TOKEN"), str(os.getenv("TELEGRAM_CHAT_ID") or "")
OFFSET = os.path.join(rc.RES, "tg_offset.json")
HELP = ("🤖 MONGRE HUNT commands:\n"
        "/status — abhi ka haal (kitne logic, verdict, kharcha)\n"
        "/best — sabse kareeb pahunche top logic\n"
        "/report — Excel table abhi bhejo\n"
        "/help — ye list\n"
        "(jawab kuch second me; agar agents us waqt kaam kar rahe hon to 5 min tak)")


def handle(text):
    cmd = text.strip().split()[0].split("@")[0].lower() if text.strip() else ""
    if cmd in ("/status", "status"):
        rc.tg(rc.status_text())
    elif cmd in ("/best", "best"):
        rc.tg(rc.best_text())
    elif cmd in ("/report", "report"):
        for m in ("NIFTY", "SENSEX"):
            csv = os.path.join(rc.RES, m, rc.lab.RESULTS_FILE)
            if os.path.exists(csv):
                x = os.path.join(rc.RES, m, "hunt_results.xlsx")
                rc.lab.write_xlsx(csv, x)
                rc.tg_doc(x, f"{m} — hunt table (abhi tak)")
    else:
        rc.tg(HELP)


def main(seconds):
    if not TOK or not CHAT:
        time.sleep(seconds); return
    off = json.load(open(OFFSET)).get("offset", 0) if os.path.exists(OFFSET) else 0
    end = time.time() + seconds
    while time.time() < end:
        try:
            to = int(max(1, min(25, end - time.time())))
            r = requests.get(f"https://api.telegram.org/bot{TOK}/getUpdates",
                             params={"offset": off, "timeout": to}, timeout=to + 10).json()
            for u in r.get("result", []):
                off = u["update_id"] + 1
                msg = u.get("message") or u.get("edited_message") or {}
                if str((msg.get("chat") or {}).get("id")) != CHAT:
                    continue
                print("command:", msg.get("text"))
                try:
                    handle(msg.get("text") or "")
                except Exception as e:
                    rc.tg(f"⚠ command fail: {e}")
            os.makedirs(rc.RES, exist_ok=True)
            json.dump({"offset": off}, open(OFFSET, "w"))
        except Exception as e:
            print("listener error:", e)
            time.sleep(5)


if __name__ == "__main__":
    main(int(sys.argv[1]) if len(sys.argv) > 1 else 60)
