# Sabarimala darshan check

Calls the eDarshan summary API and sends a Telegram alert listing the dates when
`availableDatesList` is not empty. Alerts only for newly opened dates; a date that gets booked out
and released again alerts again (tracked in `state.json`).

Logs in with your username/password to get the `Tof-Auth-Token`, and logs in again when the
darshan API returns 401/403/404 (configurable). Alerts if login keeps failing.

Python 3.9+ standard library only — nothing to install.

Settings: `config.json` (copy of `config.example.json`). Any setting can also be an environment
variable of the same name, which wins over the file (use this for CI secrets). Empty values use defaults.

Setup (once):
1. `cp config.example.json config.json`
2. Telegram: message **@BotFather** → `/newbot` → put the token in `TELEGRAM_BOT_TOKEN`.
3. Open your bot in Telegram, send it any message, then `python telegram_notify.py --get-chat-id` → put the number in `TELEGRAM_CHAT_ID`.
4. Set `SABARIMALA_USERNAME` (phone number) and `SABARIMALA_PASSWORD`.
5. Test Telegram: `python telegram_notify.py "test"`

```bash
python check_darshan.py               # uses CHECK_INTERVAL_SECONDS
python check_darshan.py --interval 0  # run once (use this from cron)
```

## Vercel (Mumbai region) + cron-job.org

`api/check.py` is an endpoint that runs one check. `vercel.json` pins it to Mumbai (`bom1`).
State: Upstash Redis if connected, else in memory (may repeat alerts).

1. vercel.com → **Add New → Project** → import this GitHub repo → Deploy.
2. Optional: Project → **Storage** → connect **Upstash Redis** (free). Without it, the alerted-dates memory is lost whenever Vercel restarts the function, so alerts may repeat.
3. Project → **Settings → Environment Variables**: add `SABARIMALA_USERNAME`, `SABARIMALA_PASSWORD`,
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, and `CRON_SECRET` (any long random string).
4. **Deployments → Redeploy** so the variables take effect.
5. Test: open `https://<your-app>.vercel.app/api/check?key=<CRON_SECRET>` → expect `{"status": "ok", ...}`.
6. cron-job.org (free) → **Create cronjob** → that URL, every 5 minutes.

Logs: Vercel project → **Logs**.

## GitHub Actions

Workflow: `.github/workflows/check_darshan.yml` (runs every 5 min; `state.json` is kept between runs via cache).

1. Create a repo with this folder's contents at the root. Public = unlimited free minutes;
   private = 2,000 min/month, so change the cron to `*/30 * * * *`.
2. Repo → Settings → Secrets and variables → Actions → add secrets:
   `SABARIMALA_USERNAME`, `SABARIMALA_PASSWORD`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.
3. Actions tab → "Sabarimala darshan check" → **Run workflow** once to test. Logs are in each run.
