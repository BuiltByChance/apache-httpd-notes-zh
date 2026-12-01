"""Loopback origin for the Apache reverse proxy exercise."""

import argparse
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit


class LabHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        target = urlsplit(self.path)
        if target.path == "/jump":
            location = f"http://127.0.0.1:{self.server.server_port}/echo?from=jump"
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif target.path == "/health":
            self.send_json(200, {"status": "ok"})
        elif target.path == "/echo":
            self.send_json(200, {
                "path": target.path,
                "query": target.query,
                "host": self.headers.get("Host"),
                "forwarded_for": self.headers.get("X-Forwarded-For"),
                "forwarded_host": self.headers.get("X-Forwarded-Host"),
            })
        else:
            self.send_json(404, {"error": "unknown origin path"})

    def send_json(self, status, payload):
        body = (json.dumps(payload) + "\n").encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("port", type=int)
    args = parser.parse_args()
    with ThreadingHTTPServer(("127.0.0.1", args.port), LabHandler) as server:
        server.serve_forever()
