# MONGRE LAB — 4 agents, GitHub par apne aap (Indian market: NIFTY 50 + SENSEX)

| Agent | Kaam | AI? |
|---|---|---|
| BRAHMA | Har round naya trading logic banata hai. Baari-baari 3 roop: trend, mean-reversion, levels | Haan (Haiku 5.5) |
| SHUKRA | Us logic ki kamiyan dhundta hai | Haan (Haiku 5.5) |
| KUBER | Pass hui strategies ko roz ke naye data par paper me chalata hai, P&L Telegram par bhejta hai | Nahi |
| YAMA | Forward test me fail strategy ko portfolio se hata deta hai | Nahi |

**Ye code kabhi order nahi daalta.**

## Kab kya aata hai (Telegram)
- **15:47 IST ke run me:** KUBER ki paper P&L report (sirf trading din). Aaj ke points, ₹ (1 lot futures ke barabar),
  aur shuru se ab tak ka hisaab. Saath me YAMA ne kuch hataya ho to wo bhi.
- **Koi strategy PROMISING ho:** turant alert, aur KUBER portfolio me li gayi ya nahi.
- **Raat ~20:00–22:00 IST:** roz ki report, saath me 2 Excel table (BRAHMA + SHUKRA) aur KUBER trades CSV.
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
