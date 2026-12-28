# -*- coding: utf-8 -*-
"""Angel One scrip master se tokens dhundta hai (din me 1 baar download, sirf kaam ka hissa save)."""
import json, os
from datetime import datetime, timedelta, timezone

import requests

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CACHE = os.path.join(ROOT, "data", "instruments_subset.json")
URL = "https://margincalculator.angelbroking.com/OpenAPI_File/files/OpenAPIScripMaster.json"

# agar master na mile to ye known tokens (Angel index tokens)
FALLBACK_INDEX = {"NIFTY": ("NSE", "99926000"), "SENSEX": ("BSE", "99919000"),
                  "BANKNIFTY": ("NSE", "99926009"), "INDIAVIX": ("NSE", "99926017")}


def load(force=False):
    today = datetime.now(IST).strftime("%Y-%m-%d")
    if not force and os.path.exists(CACHE):
        c = {}
        for _ in range(3):                    # dusra process isi waqt likh raha ho to dobara padho
            try:
                c = json.load(open(CACHE)); break
            except Exception:
                import time as _t; _t.sleep(1)
        if c.get("date") == today:
            return c
    try:
        rows = requests.get(URL, timeout=120).json()
    except Exception as e:
        print("scrip master download fail:", e)
        return json.load(open(CACHE)) if os.path.exists(CACHE) else {"date": None, "index": {}, "options": []}
    idx, opts = {}, []
    want_idx = {"NIFTY": ("NSE", ["NIFTY", "NIFTY 50", "Nifty 50"]), "SENSEX": ("BSE", ["SENSEX"]),
                "BANKNIFTY": ("NSE", ["BANKNIFTY", "NIFTY BANK", "Nifty Bank"]),
                "INDIAVIX": ("NSE", ["INDIA VIX", "India VIX", "INDIAVIX"])}
    for r in rows:
        it, ex = r.get("instrumenttype"), r.get("exch_seg")
        if it == "AMXIDX":
            for k, (e, names) in want_idx.items():
                if ex == e and (r.get("name") in names or r.get("symbol") in names) and k not in idx:
                    idx[k] = (ex, r["token"])
        elif it == "OPTIDX" and ((ex == "NFO" and r.get("name") == "NIFTY") or (ex == "BFO" and r.get("name") == "SENSEX")):
            opts.append({"t": r["token"], "s": r["symbol"], "n": r["name"], "x": ex, "e": r["expiry"],
                         "k": float(r["strike"]) / 100.0, "lot": int(float(r.get("lotsize") or 0)),
                         "cp": "CE" if r["symbol"].endswith("CE") else "PE"})
    for k, v in FALLBACK_INDEX.items():
        idx.setdefault(k, v)
    c = {"date": today, "index": idx, "options": opts}
    os.makedirs(os.path.dirname(CACHE), exist_ok=True)
    tmp = f"{CACHE}.{os.getpid()}.tmp"            # poora likh kar hi badlo (adhuri file koi na padhe)
    json.dump(c, open(tmp, "w")); os.replace(tmp, CACHE)
    print(f"instruments: {len(idx)} index, {len(opts)} NIFTY/SENSEX options")
    return c


def index_token(name):
    c = load()
    ex, tok = c["index"].get(name, FALLBACK_INDEX[name])
    return ex, tok


def nearest_chain(name, spot, n_strikes=10):
    """Sabse nazdeeki expiry ke ATM +-n strikes ke CE/PE."""
    c = load()
    opts = [o for o in c["options"] if o["n"] == name]
    today = datetime.now(IST).date()
    exps = sorted({datetime.strptime(o["e"], "%d%b%Y").date() for o in opts
                   if datetime.strptime(o["e"], "%d%b%Y").date() >= today})
    if not exps:
        return None, []
    e = exps[0]
    es = e.strftime("%d%b%Y").upper()
    chain = [o for o in opts if o["e"].upper() == es]
    strikes = sorted({o["k"] for o in chain})
    if not strikes:
        return e, []
    atm = min(strikes, key=lambda k: abs(k - spot))
    i = strikes.index(atm)
    keep = set(strikes[max(0, i - n_strikes): i + n_strikes + 1])
    return e, [o for o in chain if o["k"] in keep]
