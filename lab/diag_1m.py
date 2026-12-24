"""Diagnostic: kuch option ke 1-minute aur 5-minute candles print karo (public data, koi secret nahi)."""
import sys, os, time
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fetch_angel, instruments
CHECK = [("SENSEX26D2482400CE", "13:18", "13:30"), ("SENSEX26D2482200PE", "13:28", "13:38"),
         ("SENSEX26D2482200CE", "13:33", "13:43"), ("NIFTY29DEC2625250PE", "13:28", "13:38")]
c = instruments.load(force=True)
bysym = {o["s"]: o for o in c["options"]}
sc = None
for k in range(8):
    try:
        fetch_angel._SESSION["sc"] = None
        sc = fetch_angel.login(); break
    except Exception as e:
        print("login retry", k, str(e)[:60]); time.sleep(5 + 5 * k)
if sc is None:
    sys.exit("login fail")
day = time.strftime("%Y-%m-%d")
for sym, a, b in CHECK:
    o = bysym.get(sym)
    if not o:
        print("NOT FOUND", sym); continue
    print(f"\n=== {sym} token {o['t']} seg {o['x']} ===")
    for iv in ("ONE_MINUTE", "FIVE_MINUTE"):
        r = None
        for k in range(6):
            try:
                r = sc.getCandleData({"exchange": o["x"], "symboltoken": o["t"], "interval": iv,
                                      "fromdate": f"{day} {a}", "todate": f"{day} {b}"}); break
            except Exception as e:
                print("retry", k, str(e)[:60]); time.sleep(3 + 2 * k)
        for x in (r or {}).get("data") or []:
            print(iv[:4], str(x[0])[11:16], "O", x[1], "H", x[2], "L", x[3], "C", x[4])
        time.sleep(1.2)
