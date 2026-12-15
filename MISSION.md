# MISSION

Build a never-ending, self-running research system in which AI agents invent trading logic on their own,
and other agents attack that logic and try to prove it wrong. The cycle must never stop: keep generating new
logic and keep trying to break it, never repeating a logic that has already been tried, until the idea space
is exhausted. The final goal is to find a logic that stays profitable under **every** market condition —
trending up, trending down, sideways, high and low volatility, every weekday/expiry day, every period, and
even with higher trading costs. Until such a logic is found, the search continues.
This is not a one-off test; it is a permanent, automatic hunt.

## "Every condition" — measurable definition (CHAMPION)
After costs, net profit > 0 with at least 5 trades in EACH of:
- every calendar quarter
- every weekday (MON..FRI — expiry days included)
- trend-up / trend-down / sideways days (day close vs open beyond ±0.30%)
- low / mid / high volatility days (day range terciles)
- DOUBLE trading cost
- every ±20% parameter neighbour (thresholds ±5%)

…first on TRAIN+VALIDATION (seen data), then on HOLDOUT (data the agents never see).
Only then: CHAMPION → KUBER forward-tests it on new days → YAMA removes it if it fails live-forward.

## Agents
| Agent | Role |
|---|---|
| BRAHMA (AI) | invents logic; 4 thinking styles in rotation; must pick untried idea families |
| PARASHURAM (code) | attacks every logic in every condition above |
| SHUKRA (AI) | prosecutor: explains why it failed, what it can never handle, tells BRAHMA the next move |
| KUBER (code) | paper-trades CHAMPIONs on new days, sends P&L to Telegram |
| YAMA (code) | retires CHAMPIONs that fail the forward test |

## No repeats
- exact repeat (same logic, any order of conditions) → DUPLICATE, skipped
- an idea family (same features + operators, any numbers) is closed after 12 variants
- if BRAHMA keeps hitting closed families → "idea space exhausted" alert on Telegram

## Data the agents can use
- NIFTY / SENSEX 5-min (2 years, Angel One) + price/volatility/trend indicators:
  EMA, SMA, RSI, ATR, MACD, Bollinger, ADX, Stochastic, CCI, Williams %R, Supertrend, Z-score, VWAP,
  opening range, previous-day H/L/C, gap, day position, candle body/wicks, time of day, weekday,
  15-minute timeframe EMA/RSI, multi-day SMA/high/low
- INDIA VIX 5-min, BANKNIFTY 5-min (relative strength)
- Global previous-day moves: S&P 500, Nasdaq, Dow, US 10Y yield, Dollar index, WTI crude, Gold, USD-INR, Nikkei, Hang Seng, BTC
- Option chain (PCR, max-pain distance, CE/PE OI walls, ATM straddle): recorded hourly from now on;
  unlocked for BRAHMA after 60 days of history (old option-chain history is not available from Angel)
