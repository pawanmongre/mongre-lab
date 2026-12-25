# -*- coding: utf-8 -*-
"""Har Angel account ka login + ek LTP call jaancho. Sirf account ka role-naam aur ok/fail print hota hai."""
import os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_angel
try:
    import logging, logzero
    logzero.loglevel(logging.CRITICAL); logging.getLogger().setLevel(logging.CRITICAL)
except Exception:
    pass
ROLE = {"ANGEL": "MAIN (sirf LIVE orders)", "ANGEL_RO_1": "RO_1 tracker data", "ANGEL_RO_2": "RO_2 paper trader data",
        "ANGEL_RO_3": "RO_3 research/archive/HUNT", "ANGEL_RO_4": "RO_4 backup"}
for p, role in ROLE.items():
    if not fetch_angel.creds(p):
        print(f"HEALTH {p:11s} | {role:28s} | SECRET NAHI MILA"); continue
    try:
        sc = fetch_angel.session_for(p)
        r = sc.ltpData("NSE", "Nifty 50", "99926000")
        ok = bool(r and r.get("status"))
        print(f"HEALTH {p:11s} | {role:28s} | login OK | data {'OK' if ok else 'FAIL'}")
    except Exception as e:
        print(f"HEALTH {p:11s} | {role:28s} | FAIL: {str(e)[:70]}")
    time.sleep(2)
