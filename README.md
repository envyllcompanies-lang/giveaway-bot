# sweeps-bot

Runs free on GitHub Actions every 20 minutes, around the clock. Your Mac doesn't need to be on.

1. **Find:** reads giveaway listing feeds (Sweeties Sweeps, Online-Sweepstakes) and keeps cash, gift card and car giveaways open to US entrants. It also picks up any links you paste into `my_giveaways` in `config.json`.
2. **Enter:** opens each giveaway that's due (daily, weekly, monthly or single entry) in a headless browser, fills in your details from GitHub Secrets and submits. Car giveaways and the ones ending soonest go first.
3. **Skip:** anything with a CAPTCHA, a login, a photo or file upload, an essay question or a required multiple-choice question. These go on the "enter by hand" list in the report.
4. **Track:** every attempt is logged in `data/entries.csv`, and `data/REPORT.md` shows the totals, the car giveaways you're in and the ones worth entering by hand.

## Setup

1. Create a repo and upload these files. It can be public: your details live only in Secrets, and the bot saves no screenshots.
2. Go to **Settings > Secrets and variables > Actions > New repository secret** and add:

| Secret | Example |
|---|---|
| SWEEPS_FIRST | Alex |
| SWEEPS_LAST | Smith |
| SWEEPS_EMAIL | your giveaway email |
| SWEEPS_PHONE | 9705550100 |
| SWEEPS_ADDRESS | 123 Main St |
| SWEEPS_ADDRESS2 | (optional) Apt 4 |
| SWEEPS_CITY | Denver |
| SWEEPS_STATE | CO |
| SWEEPS_ZIP | 80202 |
| SWEEPS_DOB | 1990-01-31 (YYYY-MM-DD) |
| SWEEPS_GENDER | (optional) |

3. Go to **Actions > Daily giveaway entries > Run workflow** for the first run. After that it runs every day by itself.

## Adding creator giveaways

Add each one to `my_giveaways` in `config.json`:

```json
"my_giveaways": [
  {"url": "https://example.com/win-a-truck", "title": "Creator truck giveaway", "prize": "car", "frequency": "daily", "end_date": "2027-03-01"}
]
```

Only free entry forms work. If a giveaway needs a purchase, a login or a CAPTCHA, the bot skips it and lists it in the report.

## Notes

- Many sponsors' rules void automated entries, so some wins could be disqualified.
- Screenshots are off because they would show your details in a public repo. To debug in a private repo, add `SWEEPS_SHOTS: "1"` back to the workflow.
- Public repos get unlimited free Actions minutes. Private repos get 2,000 a month, which is not enough for runs every 20 minutes.
- Only direct cash, cars, trucks and motorcycles are entered; sports and exotic cars go first.
- Scam guard: it skips pages with no official rules, pay-to-enter giveaways, sketchy domains, and any form asking for SSN, card, bank or license info.
- Daily giveaways are still entered once per day (MST). Frequent runs pick up new giveaways faster and retry failures sooner.
- Test locally: `python tests/run_entry_tests.py` (needs Chrome; set `CHROME_PATH`).
