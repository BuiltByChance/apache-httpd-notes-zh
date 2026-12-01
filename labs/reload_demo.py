"""Apply and roll back one private config fragment on a running Linux lab."""

from http.client import HTTPConnection
import subprocess
import time

import lab


def wait_for_header(expected):
    deadline = time.monotonic() + 10
    observed = None
    while time.monotonic() < deadline:
        conn = HTTPConnection("127.0.0.1", lab.ports()["HTTP"], timeout=2)
        try:
            conn.request("GET", "/")
            response = conn.getresponse()
            body = response.read()
            observed = response.getheader("X-Lab-Revision")
            if response.status == 200 and b"apache-notes-home" in body and observed == expected:
                print(f"GET / -> 200, X-Lab-Revision = {observed!r}", flush=True)
                return
        except OSError:
            pass
        finally:
            conn.close()
        time.sleep(0.1)
    raise RuntimeError(f"Expected X-Lab-Revision {expected!r}, last observed {observed!r}")


def main():
    if lab.WINDOWS:
        raise SystemExit("The graceful reload exercise requires the Debian/Ubuntu lab.")
    directory = lab.STATE / "reload-demo"
    fragment = directory / "header.conf"
    contents = b'Header set X-Lab-Revision "review-v2"\n'
    wait_for_header(None)
    # Exclusive directory ownership prevents overlapping runs from restoring each other's state.
    directory.mkdir(mode=0o700)
    reload_attempted = False
    try:
        fragment.write_bytes(contents)
        subprocess.run(lab.httpd("-t"), check=True)
        wait_for_header(None)
        reload_attempted = True
        subprocess.run(lab.httpd("-k", "graceful"), check=True)
        wait_for_header("review-v2")
    finally:
        if fragment.exists():
            if fragment.read_bytes() != contents:
                raise RuntimeError(f"Another writer changed {fragment}. Check its content before cleanup.")
            fragment.unlink()
        try:
            if reload_attempted:
                subprocess.run(lab.httpd("-t"), check=True)
                subprocess.run(lab.httpd("-k", "graceful"), check=True)
                wait_for_header(None)
        finally:
            directory.rmdir()


if __name__ == "__main__":
    main()
