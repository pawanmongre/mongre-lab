#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Angel accounts ka smart bantwara (rate limit se bachaav).

* Har account ka apna faasla: getCandleData 0.75s (Angel limit 3/sec, hum ~1.3/sec), LTP/market 0.35s.
* Account par "access rate" aaya -> wo account kuch der thanda (6s, 12s, 24s ... max 60s),
  kaam turant BACKUP account par. Thanda hone ke baad wapas.
* Rate-limit par dobara login nahi (usse rok aur badhti hai). "Invalid Token" par sirf usi account ka login.
"""
import threading
import time

GAP = {"getCandleData": 0.75, "getMarketData": 0.35, "ltpData": 0.35}


def is_rate(e):
    return "access rate" in str(e).lower()


def is_token(e):
    s = str(e).lower()
    return "invalid token" in s or "token expired" in s or "ag8001" in s


class Acct:
    def __init__(self, name, sc):
        self.name, self.sc = name, sc
        self.lock = threading.Lock()
        self.last = {}
        self.cool_until = 0.0
        self.strikes = 0
        self.calls = self.rate_errs = self.errs = 0

    def wait(self, fn):
        g = GAP.get(fn, 0.0)
        with self.lock:
            t = time.time()
            w = max(self.cool_until - t, self.last.get(fn, 0.0) + g - t, 0.0)
            if w > 0:
                time.sleep(w)
            self.last[fn] = time.time()
            self.calls += 1

    def cool(self):
        self.strikes += 1
        self.rate_errs += 1
        self.cool_until = time.time() + min(60.0, 6.0 * 2 ** (self.strikes - 1))

    def ok(self):
        self.strikes = 0


class Pool:
    """names: primary pehle, baaki backup. login(name) -> SmartConnect."""

    def __init__(self, names, login, log=print):
        self.log = log
        self._login = login
        self.accts = []
        for i, n in enumerate(names):
            if i:
                time.sleep(1.2)            # login limit 1/sec
            try:
                self.accts.append(Acct(n, login(n)))
                log(f"[pool] login ok {n}")
            except Exception as e:
                log(f"[pool] login fail {n}: {str(e)[:80]}")

    def __bool__(self):
        return bool(self.accts)

    def order(self, prefer=0):
        """prefer wale account se shuru; thande account peeche."""
        a = self.accts[prefer % len(self.accts):] + self.accts[:prefer % len(self.accts)]
        t = time.time()
        return sorted(a, key=lambda x: (x.cool_until > t, x.cool_until if x.cool_until > t else 0))

    def relogin(self, a):
        try:
            a.sc = self._login(a.name)
            self.log(f"[pool] dobara login {a.name}")
        except Exception as e:
            self.log(f"[pool] dobara login fail {a.name}: {str(e)[:80]}")

    def call_on(self, a, fn, *args, **kw):
        a.wait(fn)
        return getattr(a.sc, fn)(*args, **kw)

    def call(self, fn, *args, prefer=0, tries=4, **kw):
        last = None
        for i in range(tries):
            a = self.order(prefer + i)[0] if i else self.order(prefer)[0]
            try:
                r = self.call_on(a, fn, *args, **kw)
                if isinstance(r, dict) and is_token(r.get("message", "")):
                    self.relogin(a); continue
                a.ok()
                return r
            except Exception as e:
                last = e
                if is_rate(e):
                    a.cool()
                    self.log(f"[pool] {a.name} {fn} rate-limit -> {min(60, 6 * 2 ** (a.strikes - 1)):.0f}s thanda, backup par")
                else:
                    a.errs += 1
                    self.log(f"[pool] {a.name} {fn} error {str(e)[:100]}")
                    if is_token(e):
                        self.relogin(a)
                    time.sleep(1.0)
        raise RuntimeError(f"{fn} sab account fail: {str(last)[:120]}")

    def stats(self):
        return " | ".join(f"{a.name}: call {a.calls} rate {a.rate_errs} err {a.errs}" for a in self.accts)
