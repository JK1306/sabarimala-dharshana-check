"""Check Sabarimala eDarshan availability; send a Telegram alert when dates open up."""

import argparse
import json
import os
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
STATE_FILE = HERE / setting("STATE_FILE", "state.json")  # see load_state()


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
        log(f"login failed: HTTP {r.status}, token {'present' if token else 'missing'}, "
            f"reply: {r.body[:300].decode(errors='replace')}")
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


# State survives between runs (on GitHub Actions via cache):
#   alerted_dates    - dates already alerted that are still open
#   login_alert_sent - one "login failing" alert until a login succeeds
# Where state lives:
#   Upstash Redis when configured (optional; Vercel's Upstash integration sets KV_REST_API_*,
#     a direct Upstash database gives UPSTASH_REDIS_REST_*)
#   else in memory on Vercel (read-only files; forgotten on cold start, so alerts may repeat)
#   else STATE_FILE
REDIS_URL = setting("KV_REST_API_URL") or setting("UPSTASH_REDIS_REST_URL")
REDIS_TOKEN = setting("KV_REST_API_TOKEN") or setting("UPSTASH_REDIS_REST_TOKEN")
REDIS_KEY = setting("STATE_REDIS_KEY", "sabarimala:state")
_read_only = bool(setting("VERCEL")) or not os.access(STATE_FILE.parent, os.W_OK)  # Vercel: /var/task is read-only
IN_MEMORY = _read_only and not (REDIS_URL and REDIS_TOKEN)
_memory_state: dict = {}


def _redis(*command: str):
    r = http_post(REDIS_URL, headers={"authorization": f"Bearer {REDIS_TOKEN}", "content-type": "application/json"},
                  body=json.dumps(command).encode(), timeout=TIMEOUT)
    if not r.ok:
        raise OSError(f"redis HTTP {r.status}")
    return r.json().get("result")


def load_state() -> dict:
    if IN_MEMORY:
        return dict(_memory_state)
    try:
        raw = _redis("GET", REDIS_KEY) if REDIS_URL else STATE_FILE.read_text()
        return json.loads(raw) if raw else {}
    except (FileNotFoundError, ValueError):
        return {}


def save_state(state: dict) -> None:
    if IN_MEMORY:
        _memory_state.clear()
        _memory_state.update(state)
    elif REDIS_URL:
        _redis("SET", REDIS_KEY, json.dumps(state))
    # else:
    #     # STATE_FILE.write_text(json.dumps(state))


def alert_login_failure(state: dict, msg: str) -> None:
    if not state.get("login_alert_sent"):
        state["login_alert_sent"] = notify(msg)


def check_once() -> dict:
    """Run one check. Returns a short summary (used as the Vercel endpoint's reply)."""
    state = load_state()  # if storage is down, fail now rather than re-alert with empty state
    try:
        status, available = _check(state)
    finally:
        save_state(state)
    return {"status": status, "available": available}


def _check(state: dict) -> tuple[str, list]:
    if not auth_token and not login():
        alert_login_failure(state, "⚠️ Sabarimala check: login failed. Check credentials.")
        return "login_failed", []

    for attempt in (1, 2):  # second attempt only after a re-login
        try:
            dates = fetch_available_dates()
            state["login_alert_sent"] = False
            break
        except HTTPStatusError as e:
            log(f"HTTP {e.status}")
            if attempt == 1 and e.status in RELOGIN_CODES and login():
                continue
            if e.status in RELOGIN_CODES:
                alert_login_failure(state, f"⚠️ Sabarimala check: HTTP {e.status} even after login. Check credentials.")
            return f"http_{e.status}", []
        except (OSError, ValueError) as e:  # network error / bad JSON
            log(f"request failed: {type(e).__name__}")
            return "request_failed", []

    log(f"available: {dates or 'none'}")
    current = set(dates)
    # Forget dates that are no longer open, so a date released again alerts again.
    alerted = set(state.get("alerted_dates", [])) & current
    if current - alerted:
        msg = "🛕 Sabarimala darshan dates available:\n" + "\n".join(f"• {d}" for d in sorted(dates)) + f"\n\nBook: {BOOKING_URL}"
        if notify(msg):
            alerted = current
    state["alerted_dates"] = sorted(alerted)
    return "ok", sorted(dates)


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
