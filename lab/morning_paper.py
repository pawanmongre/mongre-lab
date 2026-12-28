# -*- coding: utf-8 -*-
"""
SUBAH NIYAM — sirf PAPER (is file me asli order ka koi raasta nahi).

  P85 (PRIMARY)   : 5-minute candle level ke upar close · sirf 85->95, 95->103 · entry 09:20-09:50
  S75 (SECONDARY) : 1-minute candle level ke upar close · saare level        · entry 09:20-09:50 (sirf dekhne ke liye)

Dono me:
  Signal : candle close > level, pichhla close <= level, close < target. Entry taaze LTP + 0.50 par (1 lot).
           LTP target ya level se bahar, ya close se 5 point se zyada upar -> entry nahi.
  Disha  : CE sirf jab index din ke ausat (09:15 se 1-min close) ke upar, PE sirf neeche.
  Exit   : SL (P85 18%, S75 35%) · premium entry se +3 chadhe to stop +2 par, phir 1 point peeche trail · 15:20 sab band.
           Level target par exit nahi, LEVEL FAIL nahi.
  Paisa  : Rs 15,000 roz subah naya; din ka munafa naye trade me nahi lagta; ek option+level ka ek hi trade khula.
  Seema  : din ka ghata (band + khule) Rs 2,000 -> sab band, us din aur entry nahi.
  Hisaab : NIFTY aur SENSEX ka P&L alag (SENSEX 1 lot = 20 qty: +2 lock charges ke baad ~Rs -11 ho sakta hai).
  LIVE gate (P85): 30+ PAPER trade, jeet 84%+ aur NET plus — tab bhi LIVE sirf aapki manzoori se.

Chalana: MORNING_NAME=P85 python lab/morning_paper.py     (ya S75)
"""
import os, sys, json, time, traceback
from datetime import datetime, timedelta

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
os.environ["MONGRE_LEVEL_MODE"] = "PAPER"                  # kabhi LIVE nahi
os.environ.pop("MONGRE_LEVEL_CONFIRM", None)
os.environ.pop("ANGEL_PROXY", None)
import live_trader as T
from live_trader import now, tick, log, charges, IST, FEXT

NAME = os.getenv("MORNING_NAME", "P85").upper()
CFGS = {
    "P85": dict(label="PAPER·85% 5m", tf=5, levels=[(85, 95), (95, 103)], sl=0.18, quiet=False),
    "S75": dict(label="PAPER·75% 1m", tf=1, levels=list(T.LEVELS), sl=0.35, quiet=True),
}
CFG = CFGS[NAME]
TF = CFG["tf"]
LOCK_AT, LOCK_TO, TRAIL = 3.0, 2.0, 1.0
WIN_FROM, WIN_TILL = (9, 20), (9, 50)                      # candle BAND hone ka samay (dono shamil)
CAP = float(os.getenv("MORNING_CAP", "15000"))
DAY_LOSS = float(os.getenv("MORNING_DAY_LOSS", "2000"))
GATE_N, GATE_WIN = 30, 84.0
T.STATE_FILE = os.path.join(T.HERE, f"morning_{NAME}_state.json")
T.BAL_FILE = os.path.join(T.HERE, f"morning_{NAME}_bal.json")
T.LOG_FILE = os.path.join(T.HERE, f"morning_{NAME}_log.txt")
IDX = {"NIFTY": f"{FEXT['NSE']}:99926000", "SENSEX": f"{FEXT['BSE']}:99919000"}


def signal_levels(levels, prev, close):
    """Kaunse level ka signal: close > level, pichhla close <= level, close < target."""
    return [(tr, tg) for tr, tg in levels if prev is not None and close > tr and prev <= tr and close < tg]


def entry_check(trig, tgt, close, ltp):
    """None = entry theek; warna chhodne ki wajah."""
    if ltp is None:
        return "LTP nahi"
    if ltp >= tgt:
        return f"LTP {ltp:.2f} target {tgt} par/upar"
    if ltp > close + T.MAX_CHASE:
        return f"LTP {ltp:.2f} close {close:.2f} se {ltp - close:.2f} point upar"
    if ltp < trig:
        return f"LTP {ltp:.2f} level {trig} ke neeche"
    return None


def step(p, ltp, sl_pct):
    """Ek naya bhaav: peak, lock aur stop update. True = exit karo."""
    if ltp > p["peak"]:
        p["peak"] = ltp; p["peak_t"] = now().strftime("%H:%M:%S")
    if not p["hit"] and ltp >= p["fill"] + LOCK_AT:
        p["hit"] = True
    if p["hit"]:
        stop = max(p["fill"] + LOCK_TO, p["peak"] - TRAIL)
        if stop > p["sl"]:
            p["sl"] = round(stop, 2)
    return ltp <= p["sl"]


class Morning(T.Bot):
    def __init__(self, env_path=None):
        super().__init__(env_path)
        self.mode = CFG["label"]                    # sirf naam; asli order ka code is class me nahi
        self.cap_limit = CAP

    def load_state(self):
        s = super().load_state()
        s.setdefault("by_m", {m: {"n": 0, "win": 0, "net": 0.0} for m in ("NIFTY", "SENSEX")})
        s.setdefault("halt", False)
        return s

    def place(self, *a, **k):                        # suraksha: kabhi bhi broker ko order nahi
        return f"PAPER-{int(time.time() * 1000)}"

    def modify_sl(self, p, trigger):
        p["sl"] = max(p["sl"], trigger)

    def avail(self):
        return self.st["cap"] + min(0.0, self.st["realized"]) - self.locked()

    def usable(self):
        return max(0.0, self.avail())

    def say(self, text, force=False):
        if CFG["quiet"] and not force:
            log("(chup) " + text.replace("\n", " | ")[:300])
        else:
            self.tg(text)

    # ───────── candles ─────────
    def closed_1m(self, o, want):
        f = self.feed()
        if not f:
            return None
        k = self.fkey(o)
        since = (f.get("sub") or {}).get(k)
        v = (f.get("ltp") or {}).get(k)
        close_ts = (want + timedelta(minutes=1)).timestamp()
        if since is None or since > want.timestamp() - 60 or v is None or len(v) < 3 or v[2] < since - 1:
            return None
        if float((f.get("ex_hi") or {}).get(str(FEXT.get(o["seg"], 2)), 0)) < close_ts:
            return None
        return [{"t": datetime.fromtimestamp(b, IST), "o": op, "h": hi, "l": lo, "c": cl}
                for b, op, hi, lo, cl in (f.get("c1") or {}).get(k) or [] if b + 60 <= close_ts]

    def closed(self, o, want, rest_ok):
        if TF == 1:
            return self.closed_1m(o, want)
        cs = self.feed_candles(o, want)
        if cs is None and rest_ok:
            cs = self.candles(o, direct=True, want=want)
        return cs

    # ───────── scan ─────────
    def scan(self, want):
        close_ts = (want + timedelta(minutes=TF)).timestamp()
        self.load_chain()
        allo = [o for m in self.chain for o in self.chain[m]]
        lt = self.ltps(allo)
        lo = min(tr for tr, _ in CFG["levels"]) - 10; hi = max(tg for _, tg in CFG["levels"]) + 5
        pend = [o for o in allo if lo <= (lt.get(o["t"]) or 0) <= hi]
        n_sig = 0
        last_m = time.time()
        while pend and time.time() < close_ts + 40:
            for o in list(pend):
                cs = self.closed(o, want, rest_ok=time.time() >= close_ts + T.REST_AFTER)
                if cs is None:
                    continue
                pend.remove(o)
                if len(cs) < 2 or cs[-1]["t"] != want:
                    continue
                k, prev = cs[-1], cs[-2]["c"]
                for trig, tgt in signal_levels(CFG["levels"], prev, k["c"]):
                    n_sig += 1
                    self.enter(o, trig, tgt, k, prev)
            if time.time() - last_m >= 1:
                self.manage(); last_m = time.time()
            if pend:
                time.sleep(0.25)
        self.save()
        log(f"SCAN {want + timedelta(minutes=TF):%H:%M} [{NAME}] option {len(allo)} | signal {n_sig} | bina candle {len(pend)} | API {self.api_stats()}")

    def enter(self, o, trig, tgt, k, prev):
        key = f"{o['t']}|{trig}|{k['t']:%H:%M}"
        if key in self.st["seen"]:
            return
        self.st["seen"].append(key)
        nm = f"{o['m']} {int(o['k'])} {o['cp']} {trig}->{tgt}"
        if self.st.get("halt"):
            log(f"chhoda (din ki seema) {nm}"); return
        if any(p["o"]["t"] == o["t"] and p["trig"] == trig for p in self.st["positions"]):
            log(f"chhoda (isi option+level ka trade khula) {nm}"); return
        ltp = self.ltps([o], fresh=5).get(o["t"])
        why = entry_check(trig, tgt, k["c"], ltp)
        if why:
            log(f"chhoda {nm} | {why}"); return
        f = self.feed() or {}
        sa = (f.get("spot_avg") or {}).get(o["m"])
        sp = ((f.get("ltp") or {}).get(IDX[o["m"]]) or [None])[0]
        if not sa or not sa[2] or sp is None:
            log(f"chhoda (disha ka data nahi) {nm}"); return
        up = sp > sa[0]
        if (o["cp"] == "CE") != up:
            log(f"chhoda (disha ulti: {o['m']} {sp:.2f} ausat {sa[0]:.2f}) {nm}"); return
        price = tick(ltp + T.ENTRY_BUF, up=True)
        qty = o["lot"]
        val = price * qty
        bc = charges(o["seg"], "BUY", val)
        cost = val + bc["total"]
        if cost > self.avail():
            log(f"chhoda (fund kam: chahiye {cost:,.2f}, bacha {self.avail():,.2f}) {nm}"); return
        sl = tick(price * (1 - CFG["sl"]))
        pos = {"o": o, "trig": trig, "tgt": tgt, "qty": qty, "lots": 1, "fill": price, "val": round(val, 2),
               "buy_chg": bc["total"], "buy_bd": bc, "cost": round(cost, 2), "sl": sl, "sl0": sl, "sl_oid": None,
               "peak": price, "hit": False, "entry_t": now().strftime("%H:%M:%S"),
               "conf_t": f"{k['t']:%H:%M}-{k['t'] + timedelta(minutes=TF):%H:%M}", "conf_close": k["c"], "prev_close": prev, "sig_ltp": ltp}
        self.st["positions"].append(pos)
        self.save()
        log(f"ENTRY {o['s']} {trig}->{tgt} @ {price:.2f} (close {k['c']:.2f}, LTP {ltp:.2f})")
        self.say(f"🟢 [{self.mode}] ENTRY {nm} | 1 lot ({qty}) @ {price:.2f} | {TF}m close {k['c']:.2f}\n"
                 f"SL {sl:.2f} ({CFG['sl'] * 100:.0f}%) | +{LOCK_AT:.0f} point ({price + LOCK_AT:.2f}) par stop +{LOCK_TO:.0f}, phir {TRAIL:.0f} point trail\n"
                 f"Fund laga Rs {cost:,.2f} | bacha Rs {self.avail():,.2f}")

    # ───────── manage ─────────
    def manage(self):
        if not self.st["positions"]:
            return
        lt = self.ltps([p["o"] for p in self.st["positions"]], fresh=15)
        mtm = self.st["realized"]
        for p in list(self.st["positions"]):
            ltp = lt.get(p["o"]["t"])
            if ltp is None:
                continue
            if step(p, ltp, CFG["sl"]):
                self.close(p, ltp, "TRAIL" if p["hit"] else "SL")
                continue
            mtm += (ltp - p["fill"]) * p["qty"] - p["buy_chg"]
        if mtm <= -DAY_LOSS and not self.st.get("halt"):
            self.st["halt"] = True
            for p in list(self.st["positions"]):
                ltp = lt.get(p["o"]["t"], p["sl"])
                self.close(p, ltp, "DIN SEEMA")
            self.say(f"⛔ [{self.mode}] din ka ghata Rs {DAY_LOSS:,.0f} tak pahuncha — sab band, aaj aur entry nahi", force=True)
        self.save()

    def close(self, p, px, why):
        m = p["o"]["m"]
        if CFG["quiet"]:
            o = p["o"]
            gross = (px - p["fill"]) * p["qty"]
            sc = charges(o["seg"], "SELL", px * p["qty"])
            chg = p["buy_chg"] + sc["total"]
            net = gross - chg
            self.st["realized"] += net
            self.st["gross"] = self.st.get("gross", 0.0) + gross
            self.st["charges"] = self.st.get("charges", 0.0) + chg
            self.st["positions"].remove(p)
            self.st["closed"].append({"s": o["s"], "lv": f"{p['trig']}->{p['tgt']}", "qty": p["qty"], "in": p["fill"], "out": px,
                                      "gross": round(gross, 2), "chg": round(chg, 2), "net": round(net, 2), "why": why,
                                      "t": now().strftime("%H:%M:%S"), "e_t": p.get("entry_t", "")})
            self.save()
            self.tg(f"{'✅' if net > 0 else '🔻'} [{self.mode}] {m} {int(o['k'])} {o['cp']} {p['trig']}->{p['tgt']} | "
                    f"{p['fill']:.2f} → {px:.2f} ({why}) | NET Rs {net:+,.2f} | aaj Rs {self.st['realized']:+,.2f}")
        else:
            super().close(p, px, why)
        x = self.st["closed"][-1]
        x["m"] = m
        b = self.st["by_m"].setdefault(m, {"n": 0, "win": 0, "net": 0.0})
        b["n"] += 1; b["win"] += 1 if x["net"] > 0 else 0; b["net"] = round(b["net"] + x["net"], 2)
        self.save()

    # ───────── din ka ant ─────────
    def day_end(self):
        lt = self.ltps([p["o"] for p in self.st["positions"]], fresh=5) if self.st["positions"] else {}
        for p in list(self.st["positions"]):
            self.close(p, lt.get(p["o"]["t"], p["sl"]), "15:20")
        c = self.st["closed"]
        if not any(d.get("day") == self.day for d in self.bal["days"]):
            self.bal["pnl_account"] = round(self.bal.get("pnl_account", 0.0) + self.st["realized"], 2)
            self.bal["days"].append({"day": self.day, "net": round(self.st["realized"], 2), "trades": len(c),
                                     "win": sum(1 for x in c if x["net"] > 0), "by_m": self.st["by_m"],
                                     "pnl_account": self.bal["pnl_account"]})
            json.dump(self.bal, open(T.BAL_FILE, "w"), indent=1)
        D = self.bal["days"]
        tn = sum(d.get("trades", 0) for d in D); tw = sum(d.get("win", 0) for d in D); tnet = sum(d.get("net", 0) for d in D)
        mk = {}
        for d in D:
            for m, v in (d.get("by_m") or {}).items():
                a = mk.setdefault(m, [0, 0, 0.0]); a[0] += v["n"]; a[1] += v["win"]; a[2] += v["net"]
        def line(m, v):
            return f"{m}: {v['n']} trade, jeet {v['win']}, NET Rs {v['net']:+,.2f}"
        msg = (f"🏁 [{self.mode}] DIN KHATAM {self.day}\n"
               f"Aaj: {len(c)} trade | jeet {sum(1 for x in c if x['net'] > 0)} | NET Rs {self.st['realized']:+,.2f}\n"
               + "\n".join("  " + line(m, v) for m, v in self.st["by_m"].items()) +
               f"\nAb tak ({len(D)} din): {tn} trade | jeet {100 * tw / tn if tn else 0:.2f}% | NET Rs {tnet:+,.2f}\n"
               + "\n".join(f"  {m}: {a[0]} trade, jeet {100 * a[1] / a[0] if a[0] else 0:.2f}%, NET Rs {a[2]:+,.2f}" for m, a in mk.items()))
        if NAME == "P85":
            ok = tn >= GATE_N and tn and 100 * tw / tn >= GATE_WIN and tnet > 0
            msg += (f"\nLIVE shart: {tn}/{GATE_N} trade, jeet {100 * tw / tn if tn else 0:.2f}% (chahiye {GATE_WIN:.0f}%+), NET plus {'haan' if tnet > 0 else 'nahi'} → "
                    + ("PASS — LIVE sirf aapki manzoori se" if ok else "abhi nahi"))
        self.tg(msg)
        self.st["done"] = True
        self.save()

    def run(self):
        if not self.wait_for_market():
            return
        self.day = now().strftime("%Y-%m-%d")
        self.st = self.load_state()
        if self.st.get("done"):
            return
        self.login()
        self.bal = self.load_bal()
        self.st["cap"] = CAP
        if not self.st.get("start_msg"):
            self.st["start_msg"] = True
            self.tg(f"▶ [{self.mode}] shuru | fund Rs {CAP:,.0f}, 1 lot | entry {WIN_FROM[0]:02d}:{WIN_FROM[1]:02d}-{WIN_TILL[0]:02d}:{WIN_TILL[1]:02d} "
                    f"({TF}m candle close) | level {', '.join(f'{a}->{b}' for a, b in CFG['levels'])} | SL {CFG['sl'] * 100:.0f}% | "
                    f"+{LOCK_AT:.0f} par stop +{LOCK_TO:.0f}, phir {TRAIL:.0f}pt trail | din ki seema Rs {DAY_LOSS:,.0f} | koi asli order nahi")
        self.save()
        last = None
        while True:
            n = now()
            if time.time() - T.T0 > T.JOB_BUDGET_S:
                self.save(); log("job budget khatam — agla job aage chalayega"); return
            if (n.hour, n.minute) >= T.SQUARE_OFF:
                self.day_end(); return
            cm = n.hour * 60 + n.minute
            close_m = cm - cm % TF                      # abhi band hui candle ka samay
            ct = (close_m // 60, close_m % 60)
            if WIN_FROM <= ct <= WIN_TILL and close_m != last and n.second >= 3 and not self.st.get("halt"):
                last = close_m
                want = n.replace(hour=ct[0], minute=ct[1], second=0, microsecond=0) - timedelta(minutes=TF)
                try:
                    self.scan(want)
                except Exception:
                    log(traceback.format_exc())
            try:
                self.manage()
            except Exception:
                log(traceback.format_exc())
            time.sleep(1)


if __name__ == "__main__":
    try:
        Morning().run()
    except KeyboardInterrupt:
        log("band")
