"""Assertions for chapters 04 and 05. Use http.client to observe raw redirects."""

import base64
import json
import os
import ssl
from http.client import HTTPConnection, HTTPSConnection
from pathlib import Path
from urllib.parse import urlsplit


def fetch(authority, path, headers=None, context=None):
    if context is None:
        conn = HTTPConnection(authority, timeout=5)
    else:
        conn = HTTPSConnection(authority, timeout=5, context=context)
    try:
        conn.request("GET", path, headers=headers or {})
        response = conn.getresponse()
        return response.status, response.headers, response.read()
    finally:
        conn.close()


def check(base):
    front = urlsplit(base)
    public_host = f"notes.test:{front.port}"
    status, _, body = fetch(front.netloc, "/api/echo?topic=proxy", {"Host": public_host})
    assert status == 200, (status, body)
    echo = json.loads(body)
    assert (echo["path"], echo["query"]) == ("/echo", "topic=proxy"), echo
    assert echo["forwarded_host"] == public_host, echo
    assert echo["forwarded_for"] == "127.0.0.1", echo
    origin = urlsplit("//" + echo["host"])
    assert origin.hostname == "127.0.0.1" and origin.port != front.port, echo

    status, _, body = fetch(origin.netloc, "/echo?topic=proxy")
    assert status == 200, (status, body)
    direct = json.loads(body)
    assert direct["forwarded_for"] is None and direct["forwarded_host"] is None, direct
    status, headers, _ = fetch(origin.netloc, "/jump")
    assert (status, headers.get("Location")) == (302, f"http://{origin.netloc}/echo?from=jump")
    status, headers, _ = fetch(front.netloc, "/api/jump")
    target = headers.get("Location")
    assert (status, target) == (302, base + "/api/echo?from=jump"), (status, target)
    status, _, body = fetch(front.netloc, "/api/echo?from=jump")
    assert status == 200 and json.loads(body)["query"] == "from=jump", (status, body)

    status, _, _ = fetch(front.netloc, "/private-api/report.json")
    assert status == 404, ("HTTP should not publish the report", status)
    cert = Path(__file__).resolve().parents[2] / ".lab" / "tls.crt"
    context = ssl.create_default_context(cafile=str(cert))
    secure_front = f"127.0.0.1:{os.environ.get('LAB_HTTPS_PORT', '18443')}"
    for credentials, expected in [
        (None, 401), ("reader:wrong", 401), ("guest:lab-guest", 403), ("reader:lab-reader", 200),
    ]:
        request_headers = {}
        if credentials:
            token = base64.b64encode(credentials.encode("ascii")).decode("ascii")
            request_headers["Authorization"] = "Basic " + token
        status, headers, body = fetch(secure_front, "/private-api/report.json", request_headers, context)
        assert status == expected, (expected, status, body)
        if expected == 401:
            assert headers.get("WWW-Authenticate") == 'Basic realm="Apache review lab"', headers
        if expected == 200:
            assert json.loads(body) == {"report": "reader-only"}, body
