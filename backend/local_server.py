"""Runs the backend on your laptop. No AWS account, no cost.

It passes requests to the same two handlers that AWS Lambda would call.
"""
import json
import os
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qsl, urlsplit

from pathlib import Path

from backend import handlers
from backend.storage import MemoryStore
from tools.make_secrets import load_secrets, sha256


AWS_API = ""      # set by the demo when the backend is on AWS
PAGE = Path(__file__).resolve().parent.parent / "web" / "index.html"


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def answer(self):
        parts = urlsplit(self.path)
        length = int(self.headers.get("content-length") or 0)
        if self.command == "GET" and parts.path == "/":
            return self.send(200, "text/html; charset=utf-8", PAGE.read_text(encoding="utf-8")
                             .replace('const API = "";', f"const API = {json.dumps(AWS_API)};").encode())
        if AWS_API:
            return self.send(404, "text/plain", b"The backend is on AWS.")
        event = {
            "headers": {k.lower(): v for k, v in self.headers.items()},
            "body": self.rfile.read(length).decode() if length else None,
            "rawPath": parts.path,
            "queryStringParameters": dict(parse_qsl(parts.query)),
            "requestContext": {"http": {"method": self.command}},
        }
        handler = handlers.ingest_handler if parts.path == "/ingest" else handlers.api_handler
        result = handler(event)
        self.send(result["statusCode"], "application/json", result["body"].encode())

    def send(self, status, kind, body):
        self.send_response(status)
        self.send_header("content-type", kind)
        self.send_header("content-length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    do_GET = do_POST = answer

    def log_message(self, *args):
        pass


class Server(ThreadingHTTPServer):
    # On Windows this setting would let two copies share one port without an error.
    allow_reuse_address = os.name != "nt"


def start(port=8000, store=None):
    secrets = load_secrets()
    os.environ["HALL_HASHES"] = json.dumps({h: sha256(s) for h, s in secrets["halls"].items()})
    os.environ["PASSCODE_HASH"] = sha256(secrets["passcode"])
    handlers._store = store or MemoryStore()
    return Server(("127.0.0.1", port), Handler)


def page_address(port=8000):
    # The part after # stays in the browser. It is never sent over the network.
    return f"http://127.0.0.1:{port}/#{load_secrets()['passcode']}"


if __name__ == "__main__":
    server = start()
    print("Backend running on this computer. Data is kept in memory. Press Ctrl+C to stop.")
    print("Live page: " + page_address())
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")
