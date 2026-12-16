# -*- coding: utf-8 -*-
"""EK TEST ORDER: fund check + NIFTY ATM CE, LIMIT BUY Rs0.05, 1 lot, NORMAL/INTRADAY (kabhi bharega nahi).
Khula reh jaaye to turant cancel. Sab detail sirf Telegram par (repo public hai, log me kuch nahi)."""
import json, os, sys, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import requests
import fetch_angel, instruments
import level_tracker as L

out = []
def note(x): out.append(str(x))
sc = fetch_angel.login()
try:
    rms = sc.rmsLimit()
    d = (rms or {}).get("data") or {}
    note(f"FUND (getRMS): available cash Rs {d.get('availablecash')} | net Rs {d.get('net')} | utilised {d.get('utiliseddebits')}")
except Exception as e:
    note(f"FUND check fail: {e}")
spot, exp, ch = L.chain("NIFTY")
atm = min({o['k'] for o in ch}, key=lambda k: abs(k - spot))
o = [x for x in ch if x["k"] == atm and x["cp"] == "CE"][0]
params = {"variety": "NORMAL", "tradingsymbol": o["s"], "symboltoken": str(o["t"]), "transactiontype": "BUY",
          "exchange": "NFO", "ordertype": "LIMIT", "producttype": "INTRADAY", "duration": "DAY",
          "price": "0.05", "squareoff": "0", "stoploss": "0", "quantity": str(o["lot"] or 65)}
note(f"ORDER: {o['s']} | LIMIT BUY 0.05 | qty {params['quantity']} | spot {spot:.2f}")
oid = None
try:
    r = sc.placeOrderFullResponse(params)
    note(f"placeOrder jawab: {json.dumps(r)[:600]}")
    oid = ((r or {}).get("data") or {}).get("orderid")
except Exception as e:
    note(f"placeOrder exception: {str(e)[:600]}")
time.sleep(3)
if oid:
    try:
        ob = sc.orderBook()
        for x in (ob.get("data") or []):
            if str(x.get("orderid")) == str(oid):
                note(f"ORDERBOOK: status {x.get('status')} | {x.get('orderstatus')} | text: {x.get('text')}")
                if str(x.get("status")).lower() in ("open", "open pending", "trigger pending", "after market order req received", "modified"):
                    c = sc.cancelOrder(oid, "NORMAL")
                    note(f"CANCEL: {json.dumps(c)[:300]}")
    except Exception as e:
        note(f"orderBook/cancel exception: {str(e)[:400]}")
msg = "🧪 TEST ORDER (GitHub se)\n" + "\n".join(out)
tok, chat = os.getenv("TELEGRAM_BOT_TOKEN"), os.getenv("TELEGRAM_CHAT_ID")
requests.post(f"https://api.telegram.org/bot{tok}/sendMessage", data={"chat_id": chat, "text": msg[:4000]}, timeout=20)
print("done — detail Telegram par bheji")
