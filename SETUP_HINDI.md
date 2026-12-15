# MONGRE HUNT — 5 agents, GitHub par apne aap (NIFTY 50 + SENSEX). Maqsad: MISSION.md

| Agent | Kaam | AI? |
|---|---|---|
| BRAHMA | Khud naya logic sochta hai (4 roop: trend, mean-reversion, levels, regime-adaptive). Kabhi repeat nahi | Haan |
| PARASHURAM | Har logic ko har condition me galat sabit karne ki koshish (quarter, weekday, trend, volatility, dugni cost, +-20% params) | Nahi |
| SHUKRA | Haar ki wajah batata hai, BRAHMA ko agla kadam | Haan |
| KUBER | CHAMPION ko roz naye data par paper me chala kar P&L Telegram par | Nahi |
| YAMA | Forward test me fail CHAMPION ko hata deta hai | Nahi |

Verdict: REJECT -> WEAK (kuch condition me haara) -> SURVIVOR (saari condition jheli, par anjaan data par haara) -> CHAMPION (har jagah bacha).

**Ye code kabhi order nahi daalta.**

## Kab kya aata hai (Telegram)
- **15:47 IST ke run me (jab CHAMPION ho):** KUBER ki paper P&L report (sirf trading din). Aaj ke points, ₹ (1 lot futures ke barabar),
  aur shuru se ab tak ka hisaab. Saath me YAMA ne kuch hataya ho to wo bhi.
- **SURVIVOR / CHAMPION mile:** turant alert. **Idea khatm hone lagein:** alert.
- **Raat 21:47 IST:** roz ki report + 2 Excel (ALL_ROUNDS, LEADERBOARD, IDEA_FAMILIES).
- **Run toote ya Angel data na aaye:** ⚠ alert.

## Repo public kyon
Aapke private repos ke free 2,000 minute YouTube agent ke saath share hote hain.
Lab private hota to quota khatam ho jaata aur YouTube agent bhi ruk jaata.
Public repo me GitHub Actions free hai.
- Keys **Secrets** me hain. Koi unhe dekh nahi sakta, log me bhi `***` aata hai.
- Data, strategies aur results **GitHub cache** me hain, repo me commit nahi hote.
- Repo me sirf code aur ek chhoti heartbeat file hai.

## Secrets (Settings → Secrets and variables → Actions)
ANGEL_API_KEY, ANGEL_CLIENT_CODE, ANGEL_PASSWORD, ANGEL_TOTP_SECRET, ANTHROPIC_API_KEY, TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID

Keys badalni hon to bas yahan nayi value daal do. Code me kuch nahi badalna.

## Kharcha
- GitHub: ₹0 (public repo).
- AI: har round ka asli token aur $ table ke `cost_usd` column me.
  `MONTHLY_BUDGET_USD: "2.00"` paar hote hi AI calls us mahine band ho jaati hain.

## Agar Angel login GitHub se fail ho
GitHub ke server India ke bahar hain. Telegram par ⚠ aayega. Tab bataiye, data PC se bhejne ka raasta jod denge.

## Badal sakte ho (workflow file)
- `cron` → run ki frequency
- `SENSEX_LOT` → Jan-2027 expiry se 25
- `MONTHLY_BUDGET_USD`
