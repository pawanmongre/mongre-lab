# -*- coding: utf-8 -*-
"""
OPTION CHAIN / OI / PCR RECORDER — market time me har run par NIFTY aur SENSEX ki nazdeeki expiry ka
ATM +-10 strike option chain snapshot (OI, LTP) record karta hai -> data/OI_snapshots.csv
Purana (2 saal ka) option-chain data Angel se nahi milta, isliye ye ABHI se jama ho raha hai.
Kaafi din jama hone par (OI_MIN_DAYS) ye features BRAHMA ko khul jaate hain.
Columns: time_ist, market, expiry, spot, atm, pcr_oi, ce_oi, pe_oi, maxpain, ce_wall, pe_wall, straddle
"""
import os
from datetime import datetime, timedelta, timezone

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "data", "OI_snapshots.csv")


def market_open(now):
    return now.weekday() < 5 and (9, 15) <= (now.hour, now.minute) <= (15, 30)


def _max_pain(df):
    ks = sorted(df["k"].unique())
    best, bk = None, None
    for s in ks:
        ce = df[df["cp"] == "CE"]; pe = df[df["cp"] == "PE"]
        pain = float(((s - ce["k"]).clip(lower=0) * ce["oi"]).sum() + ((pe["k"] - s).clip(lower=0) * pe["oi"]).sum())
        if best is None or pain < best:
            best, bk = pain, s
    return bk


def snapshot(sc):
    import instruments
    now = datetime.now(IST)
    if not market_open(now):
        return "market band"
    rows = []
    for name, idxname in (("NIFTY", "NIFTY"), ("SENSEX", "SENSEX")):
        spot_path = os.path.join(ROOT, "data", f"{idxname}_5m.csv")
        try:
            ex, tok = instruments.index_token(idxname)
            q = sc.getMarketData("LTP", {ex: [tok]})
            spot = float(q["data"]["fetched"][0]["ltp"])
        except Exception:
            if not os.path.exists(spot_path):
                continue
            spot = float(pd.read_csv(spot_path).tail(1)["close"].iloc[0])
        exp, chain = instruments.nearest_chain(name, spot)
        if not chain:
            print("OI: chain nahi mili", name); continue
        seg = chain[0]["x"]
        data = []
        toks = [o["t"] for o in chain]
        for i in range(0, len(toks), 50):
            try:
                r = sc.getMarketData("FULL", {seg: toks[i:i + 50]})
                data += (r.get("data") or {}).get("fetched") or []
            except Exception as e:
                print("OI fetch error:", e)
        by = {str(d.get("symbolToken")): d for d in data}
        recs = []
        for o in chain:
            d = by.get(str(o["t"]))
            if d:
                recs.append({"k": o["k"], "cp": o["cp"], "oi": float(d.get("opnInterest") or 0), "ltp": float(d.get("ltp") or 0)})
        if not recs:
            continue
        df = pd.DataFrame(recs)
        ce, pe = df[df["cp"] == "CE"], df[df["cp"] == "PE"]
        atm = min(df["k"].unique(), key=lambda k: abs(k - spot))
        stl = float(ce[ce["k"] == atm]["ltp"].sum() + pe[pe["k"] == atm]["ltp"].sum())
        rows.append({"time_ist": now.strftime("%Y-%m-%d %H:%M"), "market": name, "expiry": str(exp), "spot": spot,
                     "atm": atm, "pcr_oi": round(pe["oi"].sum() / ce["oi"].sum(), 4) if ce["oi"].sum() else None,
                     "ce_oi": ce["oi"].sum(), "pe_oi": pe["oi"].sum(), "maxpain": _max_pain(df),
                     "ce_wall": float(ce.loc[ce["oi"].idxmax(), "k"]) if len(ce) else None,
                     "pe_wall": float(pe.loc[pe["oi"].idxmax(), "k"]) if len(pe) else None, "straddle": round(stl, 2)})
    if rows:
        pd.DataFrame(rows).to_csv(PATH, mode="a", header=not os.path.exists(PATH), index=False)
    return f"{len(rows)} snapshot"


def days_collected():
    if not os.path.exists(PATH):
        return 0
    return pd.read_csv(PATH, usecols=["time_ist"])["time_ist"].str[:10].nunique()
