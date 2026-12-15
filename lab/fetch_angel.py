#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Angel One SmartAPI se NIFTY 50 aur SENSEX ka 5-minute spot data laata hai.
  * Pehli baar: pichhle BACKFILL_DAYS (default 730 = 2 saal) ka data, 90-90 din ke tukdon me.
  * Baad me: sirf naye din (incremental) — file me jo aakhri candle hai uske baad ka.
  * Ye script SIRF data padhti hai. Order ka koi function call nahi hota.

Secrets (GitHub Secrets / environment): ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PASSWORD (PIN), ANGEL_TOTP_SECRET
"""
import os, sys, time
from datetime import datetime, timedelta, timezone

import pandas as pd

IST = timezone(timedelta(hours=5, minutes=30))
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA = os.path.join(ROOT, "data")

# 5-min history: trade wale index + saathi data (VIX, BANKNIFTY). Tokens scrip master se (instruments.py)
INDICES = ["NIFTY", "SENSEX", "BANKNIFTY", "INDIAVIX"]
_SESSION = {"sc": None}
CHUNK_DAYS = 90
BACKFILL_DAYS = int(os.getenv("BACKFILL_DAYS", "730"))


def expected_last_day(now):
    """Aaj 15:45 IST ke baad weekday hai to aaj, warna pichhla weekday (holiday ko alag nahi ginte)."""
    d = now.date()
    if not (now.weekday() < 5 and (now.hour, now.minute) >= (15, 45)):
        d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def need_fetch(path, now):
    if not os.path.exists(path):
        return True
    last = pd.read_csv(path, usecols=["datetime"]).tail(1)["datetime"]
    if last.empty:
        return True
    return pd.to_datetime(last.iloc[0]).date() < expected_last_day(now)


def login():
    if _SESSION["sc"] is not None:
        return _SESSION["sc"]
    import pyotp
    from SmartApi import SmartConnect
    k = {v: os.getenv(v) for v in ("ANGEL_API_KEY", "ANGEL_CLIENT_CODE", "ANGEL_PASSWORD", "ANGEL_TOTP_SECRET")}
    miss = [n for n, v in k.items() if not v]
    if miss:
        raise RuntimeError("ye secrets missing hain: " + ", ".join(miss))
    sc = SmartConnect(api_key=k["ANGEL_API_KEY"])
    r = sc.generateSession(k["ANGEL_CLIENT_CODE"], k["ANGEL_PASSWORD"], pyotp.TOTP(k["ANGEL_TOTP_SECRET"]).now())
    if not r or not r.get("status"):
        raise RuntimeError(f"Angel login fail: {r}")
    _SESSION["sc"] = sc
    return sc


def fetch_range(sc, ex, token, start, end):
    rows, cur = [], start
    while cur < end:
        nxt = min(cur + timedelta(days=CHUNK_DAYS), end)
        p = {"exchange": ex, "symboltoken": token, "interval": "FIVE_MINUTE",
             "fromdate": cur.strftime("%Y-%m-%d %H:%M"), "todate": nxt.strftime("%Y-%m-%d %H:%M")}
        for attempt in range(4):
            try:
                r = sc.getCandleData(p)
                if r and r.get("status"):
                    rows += r.get("data") or []
                    break
                print("  candle error:", r)
            except Exception as e:
                print("  candle exception:", e)
            time.sleep(5 * (attempt + 1))
        time.sleep(1.5)       # Angel historical rate-limit ke liye
        cur = nxt
    df = pd.DataFrame(rows, columns=["datetime", "open", "high", "low", "close", "volume"])
    if df.empty:
        return df
    df["datetime"] = pd.to_datetime(df["datetime"]).dt.tz_localize(None) if pd.to_datetime(df["datetime"]).dt.tz is None \
        else pd.to_datetime(df["datetime"]).dt.tz_convert("Asia/Kolkata").dt.tz_localize(None)
    return df


def update_all():
    """returns dict market -> (new_rows, total_rows) ; error par exception nahi, message deta hai."""
    os.makedirs(DATA, exist_ok=True)
    now = datetime.now(IST).replace(tzinfo=None)
    todo = [m for m in INDICES if need_fetch(os.path.join(DATA, f"{m}_5m.csv"), datetime.now(IST))]
    report = {}
    if not todo:
        print("data up-to-date, Angel login ki zaroorat nahi")
        return report
    sc = login()
    import instruments
    for m in todo:
        path = os.path.join(DATA, f"{m}_5m.csv")
        old = pd.read_csv(path, parse_dates=["datetime"]) if os.path.exists(path) else pd.DataFrame()
        start = (old["datetime"].max() + timedelta(minutes=5)) if len(old) else now - timedelta(days=BACKFILL_DAYS)
        ex, tok = instruments.index_token(m)
        new = fetch_range(sc, ex, tok, start, now)
        allr = pd.concat([old, new]).drop_duplicates("datetime").sort_values("datetime") if len(new) else old
        if len(allr):
            allr.to_csv(path, index=False)
        report[m] = (len(new), len(allr))
        print(f"{m}: +{len(new)} candles, total {len(allr)}")
    return report


if __name__ == "__main__":
    try:
        update_all()
    except Exception as e:
        print("FETCH FAIL:", e)
        sys.exit(1)
