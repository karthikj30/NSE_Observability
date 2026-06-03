#!/usr/bin/env python3
"""NSE portal: static UI + /grafana reverse proxy (same-origin iframe embedding)."""

from __future__ import annotations

import http.client
import os
import re
import sys
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler

GRAFANA_HOST = os.getenv("GRAFANA_HOST", "127.0.0.1")
GRAFANA_PORT = int(os.getenv("GRAFANA_PORT", "3000"))
PORT = int(os.getenv("NSE_PORTAL_PORT", "3080"))
PUBLIC_HOST = os.getenv("NSE_PUBLIC_HOST", "localhost:3080")
ROOT = os.path.dirname(os.path.abspath(__file__))
GRAFANA_PREFIX = "/grafana"
BASE_TAG = b'<base href="/grafana/">'

HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)

LOCATION_RE = re.compile(
    r"^https?://(?:localhost|127\.0\.0\.1):3000(/.*)?$",
    re.IGNORECASE,
)


class PortalHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=ROOT, **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        if args and isinstance(args[0], str) and args[0].startswith(GRAFANA_PREFIX):
            return
        super().log_message(fmt, *args)

    def do_GET(self) -> None:
        if self.path.startswith(GRAFANA_PREFIX):
            self._proxy("GET")
            return
        super().do_GET()

    def do_POST(self) -> None:
        if self.path.startswith(GRAFANA_PREFIX):
            self._proxy("POST")
            return
        self.send_error(405, "Method not allowed")

    def do_PUT(self) -> None:
        if self.path.startswith(GRAFANA_PREFIX):
            self._proxy("PUT")
            return
        self.send_error(405, "Method not allowed")

    def do_DELETE(self) -> None:
        if self.path.startswith(GRAFANA_PREFIX):
            self._proxy("DELETE")
            return
        self.send_error(405, "Method not allowed")

    def do_PATCH(self) -> None:
        if self.path.startswith(GRAFANA_PREFIX):
            self._proxy("PATCH")
            return
        self.send_error(405, "Method not allowed")

    def _rewrite_location(self, value: str) -> str:
        value = value.strip()
        match = LOCATION_RE.match(value)
        if match:
            suffix = match.group(1) or "/"
            return f"http://{PUBLIC_HOST}{GRAFANA_PREFIX}{suffix}"
        if value.startswith("/") and not value.startswith(GRAFANA_PREFIX):
            return f"http://{PUBLIC_HOST}{GRAFANA_PREFIX}{value}"
        return value

    def _fix_html(self, body: bytes, content_type: str) -> bytes:
        if "text/html" not in content_type.lower():
            return body
        # Grafana uses relative public/ paths; fix for /grafana/d/... iframe URLs.
        body = re.sub(rb'src="public/', rb'src="/grafana/public/', body)
        body = re.sub(rb'href="public/', rb'href="/grafana/public/', body)
        if b"<base " not in body.lower() and b"<head>" in body:
            body = body.replace(b"<head>", b"<head>" + BASE_TAG, 1)
        return body

    def _proxy(self, method: str) -> None:
        path = self.path
        if path == GRAFANA_PREFIX:
            path = GRAFANA_PREFIX + "/"
        if path.startswith(GRAFANA_PREFIX):
            path = path[len(GRAFANA_PREFIX) :] or "/"

        conn = http.client.HTTPConnection(GRAFANA_HOST, GRAFANA_PORT, timeout=60)
        try:
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower() not in ("host", "connection", "content-length")
            }
            headers["Host"] = f"{GRAFANA_HOST}:{GRAFANA_PORT}"
            headers["X-Forwarded-Host"] = PUBLIC_HOST
            headers["X-Forwarded-Proto"] = "http"

            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else None
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            content_type = resp.getheader("Content-Type", "")
            raw = self._fix_html(raw, content_type)

            self.send_response(resp.status, resp.reason)
            for key, value in resp.getheaders():
                lk = key.lower()
                if lk in HOP_BY_HOP or lk == "x-frame-options":
                    continue
                if lk == "content-length":
                    continue
                if lk == "location":
                    value = self._rewrite_location(value)
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except ConnectionRefError:
            self.send_error(502, "Grafana is not running on port 3000. Run .\\scripts\\start-stack.ps1")
        except OSError as exc:
            self.send_error(502, f"Grafana proxy error: {exc}")
        finally:
            conn.close()


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", PORT), PortalHandler)
    print(f"NSE portal: http://127.0.0.1:{PORT}/")
    print(f"Grafana proxy: http://127.0.0.1:{PORT}{GRAFANA_PREFIX}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping NSE portal.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
