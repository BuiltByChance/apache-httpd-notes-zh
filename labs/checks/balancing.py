"""Observe both origins through a single Apache listener."""

import json
import os
from urllib.parse import urlsplit

from labs.checks.backend import fetch


def check(base):
    expected = {
        "127.0.0.1:" + os.environ.get("LAB_BACKEND_PORT", "18081"),
        "127.0.0.1:" + os.environ.get("LAB_SECONDARY_PORT", "18082"),
    }
    assert len(expected) == 2, expected
    for origin in expected:
        status, _, body = fetch(origin, "/echo")
        assert status == 200, (origin, status)
        echo = json.loads(body)
        assert echo["host"] == origin and echo["forwarded_host"] is None, echo

    front = urlsplit(base).netloc
    observed = set()
    for sample in range(1, 7):
        status, _, body = fetch(front, f"/pool/echo?sample={sample}")
        assert status == 200, (front, status, body)
        echo = json.loads(body)
        assert (echo["path"], echo["query"]) == ("/echo", f"sample={sample}"), echo
        assert echo["forwarded_host"] == front, echo
        observed.add(echo["host"])
    assert observed == expected, (observed, expected)

    for _ in range(2):
        status, headers, _ = fetch(front, "/pool/jump")
        location = headers.get("Location")
        assert (status, location) == (302, base + "/pool/echo?from=jump"), (status, location)
