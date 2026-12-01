"""Executable assertions for the delivery and HTTPS chapters."""

import gzip
import http.client
import os
import socket
import ssl
from contextlib import closing
from pathlib import Path
from urllib.parse import urlsplit


def check_http(host, port):
    def get(path, **headers):
        with closing(http.client.HTTPConnection(host, port, timeout=5)) as conn:
            conn.request("GET", path, headers=headers)
            response = conn.getresponse()
            return response.status, response.headers, response.read()

    path = "/assets/guide.txt"
    identity = {"Accept-Encoding": "identity"}
    status, headers, plain = get(path, **identity)
    assert status == 200 and b"Apache delivery lab" in plain, (status, plain[:80])
    assert headers.get("Cache-Control") == "public, max-age=60", headers
    assert headers.get("Content-Encoding") is None, headers
    assert headers.get("ETag") and headers.get("Last-Modified"), headers

    etag = headers["ETag"]
    status, _, body = get(path, **identity, **{"If-None-Match": etag})
    assert (status, body) == (304, b""), (status, body[:80])
    status, _, body = get(path, **identity, **{"If-None-Match": '"old-lab-tag"'})
    assert (status, body) == (200, plain), (status, body[:80])

    status, zipped_headers, zipped = get(path, **{"Accept-Encoding": "gzip"})
    assert status == 200 and zipped_headers.get("Content-Encoding") == "gzip", zipped_headers
    assert gzip.decompress(zipped) == plain and len(zipped) < len(plain), len(zipped)
    for variant in (headers, zipped_headers):
        vary = [token.strip().lower() for token in variant.get("Vary", "").split(",")]
        assert "accept-encoding" in vary, variant

    status, headers, body = get("/assets/release.txt")
    assert status == 200 and b"release=lab-1" in body, (status, body)
    assert headers.get("Cache-Control") == "no-cache", headers
    status, _, body = get("/assets/release.txt", **{"If-None-Match": headers["ETag"]})
    assert (status, body) == (304, b""), (status, body[:80])


def check_https(host, port):
    certificate = Path(__file__).resolve().parents[2] / ".lab" / "tls.crt"
    trusted = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    trusted.load_verify_locations(cafile=str(certificate))
    for offered in (["h2", "http/1.1"], ["http/1.1"]):
        trusted.set_alpn_protocols(offered)
        with socket.create_connection((host, port), timeout=5) as tcp:
            with trusted.wrap_socket(tcp, server_hostname="notes.test") as tls:
                assert tls.version() in ("TLSv1.2", "TLSv1.3"), tls.version()
                assert ("DNS", "notes.test") in tls.getpeercert()["subjectAltName"]
                assert tls.selected_alpn_protocol() == offered[0], tls.selected_alpn_protocol()

    with closing(http.client.HTTPSConnection(host, port, timeout=5, context=trusted)) as conn:
        conn.request("GET", "/", headers={"Host": "notes.test"})
        response = conn.getresponse()
        assert response.status == 200 and b"apache-notes-home" in response.read(), response.status

    empty_trust = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    for context, hostname in ((empty_trust, "notes.test"), (trusted, "other.test")):
        with socket.create_connection((host, port), timeout=5) as tcp:
            try:
                with context.wrap_socket(tcp, server_hostname=hostname):
                    pass
            except ssl.SSLCertVerificationError as error:
                if hostname == "other.test":
                    assert error.verify_code == 62, error.verify_message
            else:
                raise AssertionError(f"Unexpectedly accepted the lab certificate for {hostname}")


def check(base):
    endpoint = urlsplit(base)
    check_http(endpoint.hostname, endpoint.port)
    check_https(endpoint.hostname, int(os.environ.get("LAB_HTTPS_PORT", "18443")))
