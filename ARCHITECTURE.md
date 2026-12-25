# MONGRE — Account Architecture (5 Angel accounts)

Har Angel account (alag client code) ki apni rate limit hoti hai
(getCandleData: 3/sec, 180/min, 5000/hour). Isliye har kaam ko apna account diya gaya hai,
taaki ek kaam doosre ki limit na khaye. Har kaam ke paas failover list hai.

| Account (GitHub secret prefix) | Kaam | Kab | Failover |
|---|---|---|---|
| `ANGEL_` (MAIN) | Sirf LIVE orders (order, order book, fund). Data ka koi kaam nahi | Market (LIVE mode me) | koi nahi |
| `ANGEL_RO_1_` | Level tracker — option chain + candles | Market | RO_4 → MAIN |
| `ANGEL_RO_2_` | Paper trader — LTP poll, apni candle | Market | RO_4 → MAIN |
| `ANGEL_RO_3_` | MONGRE HUNT, roz ka archive (15:47), backfill, backtest, diag | Kabhi bhi | RO_4 → MAIN |
| `ANGEL_RO_4_` | Backup — upar kisi ka login fail ho to | Zaroorat par | — |

## Kaise kaam karta hai
- `lab/fetch_angel.py` → `login()` env `ANGEL_PROFILES` ki list me se pehla chalne wala account leta hai.
  Secret na ho ya login fail ho to agla account.
- `lab/live_trader.py` → PAPER me `MONGRE_TRADER_PROFILES` list; **LIVE me hamesha sirf MAIN** (orders).
- Workflow → role:
  - `level_tracker.yml`: tracker `ANGEL_RO_1,ANGEL_RO_4,ANGEL` · trader `ANGEL_RO_2,ANGEL_RO_4,ANGEL`
  - `mongre_lab.yml` (HUNT), `archive_day.yml`, `exit_lab.yml`, `rule_sim.yml`: `ANGEL_RO_3,ANGEL_RO_4,ANGEL`
- `angel_health.yml` (manual): har account ka login + data test, sirf ok/fail print.

## Suraksha
- Secrets sirf GitHub Secrets me. Repo public hai — kuch bhi print/commit nahi hota.
- RO accounts se kabhi order nahi. Orders sirf MAIN se, LIMIT/SL-LIMIT.
- RO accounts kisi aur ke naam par hon to unki anumati zaroori; sirf data ke liye.

## Aage
- WebSocket (SmartWebSocketV2): live tick se khud 1m/5m candle — candle API ka load lagbhag khatam.
- Har account ka din ka API-use count log me.
