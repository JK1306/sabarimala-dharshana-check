# Sabarimala darshan check

Calls the eDarshan summary API and sends a Telegram alert listing the dates when
`availableDatesList` is not empty. Alerts once per new set of dates (tracked in `last_alerted.json`).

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
