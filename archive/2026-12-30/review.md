# P85 din ki jaanch — 2026-12-30

Niyam: 5m option candle level ke upar band, level 85->95 / 95->103, candle 09:20-09:50 me band, disha filter (index aaj ke 1-min ausat ke upar = sirf CE, neeche = sirf PE), SL 18%, +3 par stop +2 phir 1 point trail, 1 lot, Rs 15,000, din seema Rs 2,000. Entry = agle minute ka open + 0.50.

## 1. Bazaar ka mizaaj

- **NIFTY**: open 25,322.30 → 09:50 25,470.40 (+148.10) → band 25,149.35 (-172.95). 09:20-09:50 me 31/31 minute index ausat ke upar (CE ka mahaul), 0 neeche (PE ka mahaul). Din ka rukh: neeche (-321.05 point, 09:50 ke baad).
- **SENSEX**: open 82,376.35 → 09:50 82,854.39 (+478.04) → band 81,870.86 (-505.49). 09:20-09:50 me 30/31 minute index ausat ke upar (CE ka mahaul), 1 neeche (PE ka mahaul). Din ka rukh: neeche (-983.53 point, 09:50 ke baad).

## 2. Signal (filter se pehle): 3

| Samay | Option | Level | 5m close | Agla LTP | Index / ausat | Disha | Nateeja |
|---|---|---|---|---|---|---|---|
| 09:25 | NIFTY 25650 CE | 85->95 | 86.75 | 86.45 | 25,436.70 / 25,410.42 | sahi | TRADE |
| 09:35 | NIFTY 25650 CE | 95->103 | 100.00 | 100.10 | 25,472.25 / 25,428.66 | sahi | TRADE |
| 09:40 | SENSEX 82300 PE | 85->95 | 87.75 | 87.05 | 82,855.65 / 82,751.57 | ulti | chhoda: disha ulti |

## 3. Niyam ke trade: 2 | jeet 1 (50.00%) | NET Rs +538.42

- NIFTY: 2 trade, jeet 1, NET Rs +538.42
- SENSEX: 0 trade, jeet 0, NET Rs +0.00

| Signal | Option | Entry | SL | Sabse ooncha | Sabse neeche | Exit | Kab | Wajah | Point | Charges | NET | Index trade ke dauran | Index 15 min baad |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 09:25 | NIFTY 25650 CE 85->95 | 86.95 | 71.25 | 98.95 | 85.60 | 97.90 | 09:26 (1 min) | TRAIL | +10.95 | 61.97 | +649.78 | +17.70 | +34.75 |
| 09:35 | NIFTY 25650 CE 95->103 | 100.60 | 82.45 | 103.90 | 95.60 | 99.85 | 09:36 (1 min) | TRAIL | -0.75 | 62.61 | -111.36 | -6.60 | -14.80 |

**Har trade kyun aisa hua:**

- 09:25 NIFTY 25650 CE: NET Rs +649.78 — +3 lock chhua (sabse ooncha 98.95, +12.00) aur trail se bika. Trade ke dauran index trade ki disha me +17.70 chala — disha SAHI thi; 15 min baad tak +34.75.
- 09:35 NIFTY 25650 CE: NET Rs -111.36 — +3 lock chhua (sabse ooncha 103.90) par bhaav ek dum gira — stop 102.60 ke neeche 99.85 par bika (1 min). 1-min candle me tez girawat; asli SL-LIMIT order bhi aise me neeche bharta hai. Trade ke dauran index trade ki disha me -6.60 chala — disha GALAT thi; 15 min baad tak -14.80.

## 4. Disha ki jaanch

- Liye gaye 2 trade me se 1 me index trade ke dauran sahi disha me gaya, 1 me ulta.
- Galat disha wale trade ka NET: Rs -111.36 (1 trade).
- Disha filter ne 1 signal roke. Agar le lete to NET Rs -366.63 → filter ne Rs 366.63 BACHAYE.
  - 09:40 SENSEX 82300 PE 85->95: index 82,855.65 ausat 82,751.57 | 87.55 → 71.75 (SL) = Rs -366.63

## 5. Der se chhoote signal (laptop LIVE me candle band hone ke 20 sec baad dekhta hai)

- Koi nahi.

## 6. Badlaav aazma kar (aaj ke hi signal par)

| Niyam | Trade | Jeet | Jeet % | NET Rs |
|---|---|---|---|---|
| Abhi ka niyam (SL 18%, +3 lock) | 2 | 1 | 50.00% | +538.42 |
| +5 lock | 2 | 2 | 100.00% | +973.08 |
| +8 lock | 2 | 1 | 50.00% | +528.68 |
| SL 25% | 2 | 1 | 50.00% | +538.42 |
| SL 35% | 2 | 1 | 50.00% | +538.42 |
| level target par exit (lock nahi) | 2 | 2 | 100.00% | +554.63 |
| disha filter band | 3 | 1 | 33.33% | +171.79 |
| Laptop LIVE jaisa (14:50 band) | 2 | 1 | 50.00% | +538.42 |
| Zyada fisalan (entry +1.0, stop -0.5) | 2 | 1 | 50.00% | +356.62 |

*Ek din ka nateeja sirf ishara hai — niyam badalne ka faisla kam se kam 10-15 din ke aise reports se karein.*

## 7. Asli bot ne kya kiya

- **GitHub PAPER P85**: 3 trade band, jeet 3, NET Rs +893.45, khule 0
  - 09:25:03 NIFTY05JAN2725650CE 85->95: 86.45 → 96.6 (TRAIL) = Rs +597.96
  - 09:30:03 SENSEX26DEC83400CE 85->95: 85.6 → 91.95 (TRAIL) = Rs +75.62
  - 09:35:03 NIFTY05JAN2725650CE 95->103: 98.2 → 102.55 (TRAIL) = Rs +219.87
- **GitHub PAPER S75 (75% 1m, sirf dekhne ke liye)**: 18 trade band, jeet 15, NET Rs -2,080.92, khule 0
  - 09:21:03 NIFTY05JAN2725500CE 145->165: 150.85 → 153.85 (TRAIL) = Rs +124.18
  - 09:21:03 SENSEX26DEC83200CE 130->145: 142.1 → 145.6 (TRAIL) = Rs +16.13
  - 09:23:03 SENSEX26DEC83400CE 85->95: 88.0 → 90.35 (TRAIL) = Rs -4.34
  - 09:23:03 NIFTY05JAN2725650CE 85->95: 86.6 → 88.35 (TRAIL) = Rs +52.98
  - 09:21:03 SENSEX26DEC83300CE 110->120: 113.45 → 129.8 (TRAIL) = Rs +273.97
  - 09:24:03 NIFTY05JAN2725550CE 130->145: 133.1 → 142.75 (TRAIL) = Rs +558.33
  - 09:26:03 SENSEX26DEC83200CE 145->165: 162.85 → 166.45 (TRAIL) = Rs +17.18
  - 09:32:03 NIFTY05JAN2725650CE 85->95: 86.2 → 89.4 (TRAIL) = Rs +147.12
  - 09:33:03 SENSEX26DEC83300CE 110->120: 118.1 → 124.6 (TRAIL) = Rs +77.12
  - 09:33:03 SENSEX26DEC83400CE 85->95: 93.7 → 98.35 (TRAIL) = Rs +41.31
  - 09:26:03 NIFTY05JAN2725650CE 95->103: 97.7 → 99.7 (TRAIL) = Rs +67.49
  - 09:35:03 NIFTY05JAN2725650CE 95->103: 98.2 → 100.75 (TRAIL) = Rs +103.09
  - 09:26:03 SENSEX26DEC83300CE 130->145: 132.9 → 136.0 (TRAIL) = Rs +8.57
  - 09:43:03 SENSEX26DEC83400CE 95->103: 101.65 → 107.15 (TRAIL) = Rs +57.92
  - 09:43:03 NIFTY05JAN2725550CE 145->165: 149.85 → 155.05 (TRAIL) = Rs +267.06
  - 09:46:03 SENSEX26DEC83300CE 130->145: 137.5 → 140.75 (TRAIL) = Rs +11.35
  - 09:46:03 NIFTY05JAN2725700CE 85->95: 86.1 → 62.2 (DIN SEEMA) = Rs -1,610.98
  - 09:47:03 NIFTY05JAN2725600CE 130->145: 131.25 → 97.0 (DIN SEEMA) = Rs -2,289.40
- Laptop LIVE P85: aaj ki state nahi mili (laptop ki file GitHub par nahi aati — report me jodni ho to laptop se upload chalu karna hoga)
- Niyam vs PAPER: niyam ke 2 me se 2 PAPER ne bhi liye. PAPER ne ye alag liye: 09:30:03 SENSEX26DEC83400CE.
  - 09:25 NIFTY05JAN2725650CE: niyam entry 86.95 / exit 97.90 vs asli 86.45 / 96.6 → fark -0.50 entry, -1.30 exit; NET niyam +649.78 vs asli +597.96
  - 09:35 NIFTY05JAN2725650CE: niyam entry 100.60 / exit 99.85 vs asli 98.2 / 102.55 → fark -2.40 entry, +2.70 exit; NET niyam -111.36 vs asli +219.87

## 8. Sudhar ke ishare

- 1 trade me trade ke dauran disha ulti nikli (Rs -111.36). Galat wale me index ausat se ausatan 0.171% door tha, sahi wale me 0.103%. Kuch din ka data jod kar dekhenge ki 'kitna door' wala niyam madad karta hai ya nahi.
- Aaj sabse achha: '+5 lock' (NET Rs +973.08 vs abhi Rs +538.42). Ek din par mat badlein — kuch din ise dekhte rahein.