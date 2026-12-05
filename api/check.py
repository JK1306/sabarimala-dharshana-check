"""Vercel endpoint: GET /api/check?key=<CRON_SECRET> runs one availability check."""

import hmac
import json
import os
import sys
from http.server import BaseHTTPRequestHandler
from urllib.parse import parse_qs, urlparse

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))  # project root

import check_darshan  # noqa: E402


def _authorized(handler: BaseHTTPRequestHandler) -> bool:
    secret = os.environ.get("CRON_SECRET", "")
    if not secret:
        return False  # refuse to run open to the world
    given = parse_qs(urlparse(handler.path).query).get("key", [""])[0]
    auth = handler.headers.get("authorization", "")
    if auth.startswith("Bearer "):
        given = given or auth[len("Bearer "):]
    return hmac.compare_digest(given.encode(), secret.encode())


class handler(BaseHTTPRequestHandler):  # name required by Vercel's Python runtime
    def _reply(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("cache-control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if not _authorized(self):
            return self._reply(401, {"error": "unauthorized"})
        try:
            self._reply(200, check_darshan.check_once())
        except OSError as e:  # e.g. Redis unreachable
            check_darshan.log(f"check failed: {e}")
            self._reply(502, {"error": "check failed"})

    do_POST = do_GET
