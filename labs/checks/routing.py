"""Black-box checks for virtual hosting, URL mapping, authorization and rewrite."""

from http.client import HTTPConnection
from urllib.parse import parse_qs, urlsplit


def check(base):
    endpoint = urlsplit(base)

    def get(path, host=None):
        connection = HTTPConnection(endpoint.hostname, endpoint.port, timeout=5)
        headers = {"Host": host} if host else {}
        try:
            connection.request("GET", path, headers=headers)
            response = connection.getresponse()
            return response.status, response.getheader("Location"), response.read()
        finally:
            connection.close()

    for host, marker in (
        ("notes.test", b"apache-notes-home"),
        ("alt.test", b"apache-notes-alternate"),
        ("mirror.alt.test", b"apache-notes-alternate"),
        ("unknown.test", b"apache-notes-home"),
    ):
        status, _, body = get("/", host)
        assert status == 200 and marker in body, (host, status, body)

    status, _, body = get("/index.html", "alt.test")
    assert status == 200 and b"apache-notes-alternate" in body, (status, body)
    status, _, _ = get("/library/chapter-7.txt", "alt.test")
    assert status == 404, ("alt.test", "/library/chapter-7.txt", status)

    for path in ("/library/chapter-7.txt", "/read/7"):
        status, location, body = get(path)
        assert status == 200 and location is None, (path, status, location)
        assert body.strip() == b"apache-notes-chapter-7", (path, body)

    for path, expected in (
        ("/library/staff/queue.txt", 403),
        ("/retired/preview", 403),
        ("/library/missing.txt", 404),
        ("/read/99", 404),
    ):
        status, _, _ = get(path)
        assert status == expected, (path, expected, status)

    for path, expected, query in (
        ("/old-guide", 301, {}),
        ("/lookup/7?lang=zh", 302, {"edition": ["web"], "lang": ["zh"]}),
        ("/replace/7?lang=zh", 302, {"edition": ["web"]}),
        ("/keep/7?lang=zh", 302, {"lang": ["zh"]}),
        ("/clean/7?lang=zh", 302, {}),
    ):
        status, location, _ = get(path)
        assert status == expected and location, (path, status, location)
        target = urlsplit(location)
        assert target.path == "/library/chapter-7.txt", (path, location)
        assert parse_qs(target.query) == query, (path, location)
