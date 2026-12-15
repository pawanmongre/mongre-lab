# -*- coding: utf-8 -*-
"""
Global market ka DAILY data (Yahoo Finance, free) — din me 1 baar update.
Feature me hamesha PICHHLE din ka badlaav (%) use hota hai — Indian market khulne se pehle jo pata ho
(US ka close raat me ho jaata hai). Isse look-ahead nahi hota.
"""
import os
from datetime import datetime, timedelta, timezone

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PATH = os.path.join(ROOT, "data", "GLOBAL_daily.csv")

# feature naam -> Yahoo ticker
TICKERS = {
    "gspx": "^GSPC",      # S&P 500
    "gndx": "^IXIC",      # Nasdaq
    "gdji": "^DJI",       # Dow Jones
    "gtnx": "^TNX",       # US 10 saal yield
    "gdxy": "DX-Y.NYB",   # Dollar index
    "gcrude": "CL=F",     # WTI crude
    "ggold": "GC=F",      # Gold
    "ginr": "INR=X",      # USD-INR
    "gnikkei": "^N225",   # Japan
    "ghsi": "^HSI",       # Hong Kong
    "gbtc": "BTC-USD",    # Bitcoin
}


def update(years=3):
    today = datetime.now(IST).strftime("%Y-%m-%d")
    stamp = PATH + ".updated"
    if os.path.exists(PATH) and os.path.exists(stamp) and open(stamp).read().strip() == today:
        return "fresh"
    try:
        import yfinance as yf
    except ImportError:
        print("yfinance nahi"); return "no-yf"
    frames = {}
    for name, tk in TICKERS.items():
        try:
            h = yf.download(tk, period=f"{years}y", interval="1d", progress=False, auto_adjust=False, threads=False)
            if h is None or h.empty:
                print("global empty:", tk); continue
            c = h["Close"]
            if isinstance(c, pd.DataFrame):
                c = c.iloc[:, 0]
            c.index = pd.to_datetime(c.index).tz_localize(None).normalize()
            frames[name] = c
        except Exception as e:
            print("global fail:", tk, e)
    if not frames:
        return "fail"
    df = pd.DataFrame(frames).sort_index()
    df.index.name = "date"
    df.to_csv(PATH)
    open(PATH + ".updated", "w").write(today)
    print(f"global: {len(frames)}/{len(TICKERS)} markets, {len(df)} din ({today})")
    return "ok"


def prev_day_returns(indian_days):
    """har Indian din d ke liye: har global market ka us din se PEHLE ka aakhri 1-din % badlaav."""
    if not os.path.exists(PATH):
        return None
    g = pd.read_csv(PATH, parse_dates=["date"]).set_index("date").sort_index()
    out = {}
    for col in g.columns:
        s = g[col].dropna()
        r = (s.pct_change() * 100).dropna()
        days = pd.to_datetime(pd.Series(sorted(set(indian_days))))
        # strictly before d
        idx = r.index.searchsorted(days, side="left") - 1
        vals = [float(r.iloc[i]) if i >= 0 else float("nan") for i in idx]
        out[col] = dict(zip([d.date() for d in days], vals))
    return out
