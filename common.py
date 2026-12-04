"""Shared helpers: settings lookup and HTTP POST, standard library only."""

import json
import os
import urllib.error
import urllib.request
from pathlib import Path
from typing import NamedTuple

CONFIG_FILE = Path(__file__).parent / "config.json"

try:
    _config = json.loads(CONFIG_FILE.read_text())
except FileNotFoundError:
    _config = {}  # e.g. GitHub Actions: settings come from environment variables


def setting(name: str, default=None):
    """Environment variable wins over config.json, so CI secrets can override."""
    return os.environ.get(name) or _config.get(name) or default


class Response(NamedTuple):
    status: int
    headers: dict  # lower-cased keys
    body: bytes

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300

    def json(self):
        return json.loads(self.body)


def http_post(url: str, headers: dict, body: bytes = b"", timeout: int = 30) -> Response:
    """POST and return the response, including 4xx/5xx. Raises OSError on network failure."""
    req = urllib.request.Request(url, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return Response(r.status, {k.lower(): v for k, v in r.headers.items()}, r.read())
    except urllib.error.HTTPError as e:
        return Response(e.code, {k.lower(): v for k, v in e.headers.items()}, e.read())
