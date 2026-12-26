# -*- coding: utf-8 -*-
"""Upstox API jaanch: 1-2 request, status aur error saaf print (token kabhi print nahi)."""
import json, os, time, urllib.request, urllib.parse, urllib.error
TOKEN = os.getenv("UPSTOX_ANALYTICS_TOKEN") or ""
print("OPT probe token present:", bool(TOKEN), "len", len(TOKEN), flush=True)
UA = "Mozilla/5.0 (X11; Linux x86_64) mongre-lab/1.0"
def hit(name, path, auth, ua):
    url = "https://api.upstox.com" + path
    h = {"Accept": "application/json"}
    if ua: h["User-Agent"] = UA
    if auth and TOKEN: h["Authorization"] = "Bearer " + TOKEN
    t0 = time.time()
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=25) as r:
            b = r.read().decode()
            j = json.loads(b)
            d = j.get("data")
            n = len(d.get("candles", [])) if isinstance(d, dict) else (len(d) if isinstance(d, list) else None)
            print(f"OPT probe {name}: HTTP {r.status} {time.time()-t0:.1f}s status={j.get('status')} items={n} sample={str(d if not isinstance(d, dict) else d.get('candles', [])[:1])[:160]}", flush=True)
    except urllib.error.HTTPError as e:
        print(f"OPT probe {name}: HTTPError {e.code} {time.time()-t0:.1f}s {e.read().decode()[:200]}", flush=True)
    except Exception as e:
        print(f"OPT probe {name}: EXC {time.time()-t0:.1f}s {type(e).__name__} {str(e)[:150]}", flush=True)
k = urllib.parse.quote("NSE_INDEX|Nifty 50", safe="")
s = urllib.parse.quote("BSE_INDEX|SENSEX", safe="")
hit("spot-noauth-noUA", f"/v3/historical-candle/{k}/minutes/1/2026-12-24/2026-12-24", False, False)
hit("spot-noauth-UA", f"/v3/historical-candle/{k}/minutes/1/2026-12-24/2026-12-24", False, True)
hit("spot-auth-UA", f"/v3/historical-candle/{k}/minutes/1/2026-12-24/2026-12-24", True, True)
hit("sensex-auth", f"/v3/historical-candle/{s}/minutes/1/2026-12-24/2026-12-24", True, True)
hit("spot-month", f"/v3/historical-candle/{k}/minutes/1/2026-11-30/2026-11-01", True, True)
hit("expiries-nifty", "/v2/expired-instruments/expiries?instrument_key=" + k, True, True)
hit("expiries-sensex", "/v2/expired-instruments/expiries?instrument_key=" + s, True, True)
hit("contracts", "/v2/expired-instruments/option/contract?instrument_key=" + k + "&expiry_date=2026-12-22", True, True)
print("DONE probe", flush=True)
