"""Check Sabarimala eDarshan availability; send a Telegram alert when dates open up."""

import argparse
import json
import sys
import time
import urllib.parse
from datetime import datetime
from pathlib import Path

from common import http_post, setting
from telegram_notify import notify

HERE = Path(__file__).parent


def _codes(value) -> set[int]:
    """Accept [401, 404] from config.json or "401,404" from an env var."""
    items = value if isinstance(value, list) else str(value).split(",")
    return {int(c) for c in items if str(c).strip()}


# Settings: config.json or environment variables (env wins); defaults below.
API_URL = setting("SABARIMALA_API_URL", "https://sabarimalaonline.org/api/eDarshan/darshansummary/{darshan_id}")
LOGIN_URL = setting("SABARIMALA_LOGIN_URL", "https://sabarimalaonline.org/api/tof/authenticateEntry")
BOOKING_URL = setting("SABARIMALA_BOOKING_URL", "https://sabarimalaonline.org")
DARSHAN_ID = str(setting("SABARIMALA_DARSHAN_ID", "100001"))
USERNAME = setting("SABARIMALA_USERNAME")
PASSWORD = setting("SABARIMALA_PASSWORD")
# Status codes from the darshan API that mean "token expired, log in again"
RELOGIN_CODES = _codes(setting("RELOGIN_STATUS_CODES", "401,403,404"))
INTERVAL = int(setting("CHECK_INTERVAL_SECONDS", 0))
TIMEOUT = int(setting("REQUEST_TIMEOUT_SECONDS", 30))
USER_AGENT = setting(
    "USER_AGENT",
    "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/158.0.0.0 Safari/537.36",
)
STATE_FILE = HERE / setting("STATE_FILE", "last_alerted.json")  # avoids re-alerting same dates


def log(msg: str) -> None:
    print(f"{datetime.now():%Y-%m-%d %H:%M:%S} {msg}", flush=True)


auth_token = setting("SABARIMALA_AUTH_TOKEN")  # optional; filled by login() when missing/expired


class HTTPStatusError(Exception):
    def __init__(self, status: int):
        self.status = status


def base_headers() -> dict:
    return {"accept": "application/json, text/plain, */*", "origin": BOOKING_URL, "user-agent": USER_AGENT}


def login() -> bool:
    """Log in and store the Tof-Auth-Token response header. Returns True on success."""
    global auth_token
    try:
        r = http_post(
            LOGIN_URL,
            headers={**base_headers(), "content-type": "application/x-www-form-urlencoded;charset=UTF-8"},
            body=urllib.parse.urlencode({"username": USERNAME, "password": PASSWORD}).encode(),
            timeout=TIMEOUT,
        )
    except OSError as e:
        log(f"login failed: {type(e).__name__}")
        return False
    token = r.headers.get("tof-auth-token")
    if not r.ok or not token:
        log(f"login failed: HTTP {r.status}, token {'present' if token else 'missing'}")
        return False
    auth_token = token
    log("logged in, new token")
    return True


def fetch_available_dates() -> list[str]:
    r = http_post(
        API_URL.format(darshan_id=DARSHAN_ID),
        headers={**base_headers(), "content-type": "application/json", "tof-auth-token": auth_token or ""},
        timeout=TIMEOUT,
    )
    if not r.ok:
        raise HTTPStatusError(r.status)
    return r.json().get("availableDatesList") or []


def load_alerted() -> set[str]:
    try:
        return set(json.loads(STATE_FILE.read_text()))
    except (FileNotFoundError, ValueError):
        return set()


login_alert_sent = False  # one "login failing" alert until a login succeeds


def check_once() -> None:
    global login_alert_sent
    if not auth_token and not login():
        if not login_alert_sent:
            login_alert_sent = notify("⚠️ Sabarimala check: login failed. Check credentials.")
        return

    for attempt in (1, 2):  # second attempt only after a re-login
        try:
            dates = fetch_available_dates()
            login_alert_sent = False
            break
        except HTTPStatusError as e:
            log(f"HTTP {e.status}")
            if attempt == 1 and e.status in RELOGIN_CODES and login():
                continue
            if e.status in RELOGIN_CODES and not login_alert_sent:
                login_alert_sent = notify(f"⚠️ Sabarimala check: HTTP {e.status} even after login. Check credentials.")
            return
        except (OSError, ValueError) as e:  # network error / bad JSON
            log(f"request failed: {type(e).__name__}")
            return

    log(f"available: {dates or 'none'}")
    if set(dates) - load_alerted():
        msg = "🛕 Sabarimala darshan dates available:\n" + "\n".join(f"• {d}" for d in sorted(dates)) + f"\n\nBook: {BOOKING_URL}"
        if notify(msg):
            STATE_FILE.write_text(json.dumps(dates))
    elif not dates:
        STATE_FILE.unlink(missing_ok=True)  # reset so the next opening alerts again


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--interval", type=int, default=INTERVAL,
                   help="repeat every N seconds, 0 = run once (default: CHECK_INTERVAL_SECONDS)")
    args = p.parse_args()

    if not (USERNAME and PASSWORD) and not auth_token:
        sys.exit("Set SABARIMALA_USERNAME and SABARIMALA_PASSWORD in config.json or environment")

    while True:
        check_once()
        if args.interval <= 0:
            break
        time.sleep(args.interval)
