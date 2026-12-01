"""Observe ignored .htaccess and a rejected candidate configuration."""

from http.client import HTTPConnection
import subprocess

import lab


def read_demo_page():
    conn = HTTPConnection("127.0.0.1", lab.ports()["HTTP"], timeout=5)
    try:
        conn.request("GET", "/override-demo/page.txt")
        response = conn.getresponse()
        body = response.read().strip()
        if (response.status, body) != (200, b"override-demo-page"):
            raise RuntimeError(f"Unexpected response from the lab: {response.status} {body!r}")
        if response.getheader("X-Lab-Directory") is not None:
            raise RuntimeError("The .htaccess header was applied; check AllowOverride.")
    finally:
        conn.close()


def main():
    read_demo_page()
    print("200 page; X-Lab-Directory absent")
    probe = subprocess.run(lab.httpd("-t", "-c", "LabUnknownDirective On"),
                           stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    print(probe.stdout.strip())
    if probe.returncode == 0 or "LabUnknownDirective" not in probe.stdout:
        raise RuntimeError("Expected configtest to reject LabUnknownDirective.")
    read_demo_page()
    print("Rejected candidate; the running site still serves the original page")


if __name__ == "__main__":
    main()
