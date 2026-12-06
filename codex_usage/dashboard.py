#!/usr/bin/env python3
"""Serve a local, interactive dashboard for Codex usage history."""

import json
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

from codex_usage import latest_quota, scan_history

WEB_DIR = Path(__file__).with_name("dashboard")
PORT = 8765
ASSETS = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.css": ("app.css", "text/css; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
}


def quota_snapshot():
    quota = latest_quota()
    if quota and quota["snapshot"]:
        quota["snapshot"] = quota["snapshot"].astimezone().isoformat()
    return quota


class DashboardHandler(BaseHTTPRequestHandler):
    def do_HEAD(self):
        path = urlsplit(self.path).path
        if path in ("/api/history", "/api/quota"):
            self._send(200, b"", "application/json; charset=utf-8")
            return
        if path in ASSETS:
            _, content_type = ASSETS[path]
            self._send(200, b"", content_type)
            return
        self._send(404, b"", "text/plain; charset=utf-8")

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/api/quota":
            self._send(200, json.dumps(quota_snapshot()).encode(), "application/json; charset=utf-8")
            return
        if path == "/api/history":
            history = scan_history(days=186)
            if history is None:
                self._send(503, b'{"error":"Codex sessions directory not found"}',
                           "application/json; charset=utf-8")
                return
            history["quota"] = quota_snapshot()
            body = json.dumps(history, ensure_ascii=False).encode("utf-8")
            self._send(200, body, "application/json; charset=utf-8")
            return
        if path in ASSETS:
            filename, content_type = ASSETS[path]
            self._send(200, (WEB_DIR / filename).read_bytes(), content_type)
            return
        self._send(404, b"Not found", "text/plain; charset=utf-8")

    def _send(self, status, body, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy",
                         "default-src 'self'; script-src 'self'; style-src 'self'; "
                         "connect-src 'self'; img-src 'self' data:")
        self.end_headers()
        self.wfile.write(body)


def main():
    import argparse
    import os
    import sys

    parser = argparse.ArgumentParser(description="Codex usage dashboard")
    parser.add_argument(
        "--port",
        type=int,
        default=int(os.environ.get("CODEX_DASHBOARD_PORT", PORT)),
        help="Port to listen on (default: 8765 or $CODEX_DASHBOARD_PORT)",
    )
    parser.add_argument("--no-browser", action="store_true", help="Do not open default browser automatically")
    args = parser.parse_args()

    address = ("127.0.0.1", args.port)
    try:
        server = ThreadingHTTPServer(address, DashboardHandler)
    except OSError as err:
        print(f"Помилка запуску сервера на 127.0.0.1:{args.port}: {err}", file=sys.stderr)
        print("Можливо, цей порт уже зайнятий іншим процесом (наприклад, opencode-dashboard).", file=sys.stderr)
        print(f"Спробуйте інший порт: python3 dashboard.py --port {args.port + 1}", file=sys.stderr)
        sys.exit(1)

    with server:
        url = f"http://127.0.0.1:{args.port}/"
        print(f"Codex Usage Dashboard: {url}  (Ctrl+C to stop)", flush=True)
        if not args.no_browser:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\nStopped.")


if __name__ == "__main__":
    main()
