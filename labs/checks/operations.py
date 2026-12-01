"""Observe the running MPM, request outcomes and HTTP/1.1 connection reuse."""

from http.client import HTTPConnection
import os
from pathlib import Path
import time
from urllib.parse import urlsplit
from uuid import uuid4


STATE = Path(__file__).resolve().parents[2] / ".lab"
ACCESS = STATE / "access.log"
ERROR = STATE / "error.log"


def connection_to(base):
    address = urlsplit(base)
    return HTTPConnection(address.hostname, address.port, timeout=5)


def read_log_line(path, start, *fragments):
    # Search only the part written since this check began.
    deadline = time.monotonic() + 3
    while True:
        with path.open("rb") as log:
            log.seek(start)
            for raw in log:
                line = raw.decode("utf-8", errors="replace").rstrip()
                if all(fragment in line for fragment in fragments):
                    return line
        if time.monotonic() >= deadline:
            raise AssertionError(f"{path.name}: missing log entry containing {fragments!r}")
        time.sleep(0.05)


def keepalive(base):
    start = ACCESS.stat().st_size
    token = uuid4().hex
    paths = [f"/index.html?reuse={token}-{i}" for i in range(2)]
    connection = connection_to(base)
    try:
        for path in paths:
            connection.request("GET", path)
            response = connection.getresponse()
            body = response.read()
            assert response.status == 200 and b"apache-notes-home" in body, (path, response.status)
    finally:
        connection.close()

    for count, path in enumerate(paths):
        line = read_log_line(ACCESS, start, f'"GET {path} HTTP/1.1" 200 ')
        assert line.rsplit(maxsplit=1)[-1] == str(count), line
        print(line)


def check(base):
    error_start = ERROR.stat().st_size
    access_start = ACCESS.stat().st_size
    token = uuid4().hex
    denied = f"/library/staff/queue.txt?probe={token}"
    missing = f"/library/missing-{token}.txt"
    connection = connection_to(base)
    try:
        connection.request("GET", "/server-status?auto")
        response = connection.getresponse()
        fields = dict(line.split(": ", 1) for line in response.read().decode(
            "utf-8", errors="replace").splitlines() if ": " in line)
        assert response.status == 200, response.status
        mpm = fields["ServerMPM"]
        assert mpm.lower() == ("winnt" if os.name == "nt" else "event"), mpm
        busy, idle = int(fields["BusyWorkers"]), int(fields["IdleWorkers"])
        assert busy >= 0 and idle >= 0, (busy, idle)
        assert fields.get("Scoreboard"), fields
        print(f"ServerMPM={mpm} BusyWorkers={busy} IdleWorkers={idle}")

        connection.request("GET", denied)
        client_port = connection.sock.getsockname()[1]
        response = connection.getresponse()
        response.read()
        assert response.status == 403, (denied, response.status)

        connection.request("GET", missing)
        response = connection.getresponse()
        response.read()
        assert response.status == 404, (missing, response.status)
    finally:
        connection.close()

    print(read_log_line(ACCESS, access_start, f'"GET {denied} HTTP/1.1" 403 '))
    print(read_log_line(ERROR, error_start, f":{client_port}]", "AH01630", "queue.txt"))
    print(read_log_line(ACCESS, access_start, f'"GET {missing} HTTP/1.1" 404 '))
    keepalive(base)
