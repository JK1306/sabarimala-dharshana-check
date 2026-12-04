"""Send a Telegram message via your own bot. Settings: TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID."""

import argparse
import json
import sys

from common import http_post, setting

API = "https://api.telegram.org/bot{token}/{method}"


def notify(text: str) -> bool:
    """Send `text` to TELEGRAM_CHAT_ID. Returns True on success; never raises."""
    token = setting("TELEGRAM_BOT_TOKEN")
    chat_id = setting("TELEGRAM_CHAT_ID")
    if not token or not chat_id:
        print("notify: TELEGRAM_BOT_TOKEN / TELEGRAM_CHAT_ID not set", file=sys.stderr)
        return False
    try:
        r = http_post(
            API.format(token=token, method="sendMessage"),
            headers={"content-type": "application/json"},
            body=json.dumps({"chat_id": chat_id, "text": text[:4096]}).encode(),  # Telegram max length
            timeout=15,
        )
    except OSError as e:
        print(f"notify: {type(e).__name__}", file=sys.stderr)  # str(e) could leak the token in the URL
        return False
    if not r.ok:
        print(f"notify: failed ({r.status}): {r.body[:200].decode(errors='replace')}", file=sys.stderr)
    return r.ok


def print_chat_ids() -> None:
    """Print chat IDs of recent messages sent to the bot."""
    token = setting("TELEGRAM_BOT_TOKEN")
    if not token:
        sys.exit("TELEGRAM_BOT_TOKEN not set")
    updates = http_post(API.format(token=token, method="getUpdates"), headers={}, timeout=15).json().get("result", [])
    chats = {u["message"]["chat"]["id"]: u["message"]["chat"].get("first_name", "") for u in updates if "message" in u}
    if not chats:
        sys.exit("No messages found. Send your bot any message in Telegram, then retry.")
    for cid, name in chats.items():
        print(f"{cid}\t{name}")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description="Send a Telegram message to yourself.")
    p.add_argument("text", nargs="?", help="message text")
    p.add_argument("--get-chat-id", action="store_true", help="print your chat ID (setup step)")
    args = p.parse_args()
    if args.get_chat_id:
        print_chat_ids()
    elif args.text:
        sys.exit(0 if notify(args.text) else 1)
    else:
        p.error("give message text or --get-chat-id")
