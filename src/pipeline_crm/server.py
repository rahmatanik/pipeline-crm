"""HTTP server: JSON API plus the single-page UI. Standard library only."""
from __future__ import annotations

import hmac
import json
import re
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from .store import Store, ValidationError
from .ui import APP_CSS, APP_JS, INDEX_HTML

MAX_BODY = 1024 * 1024
LOOPBACK = {"localhost", "127.0.0.1", "[::1]", "::1"}
CSP = "default-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"


def make_server(store: Store, host: str = "127.0.0.1", port: int = 8787, token: str | None = None) -> ThreadingHTTPServer:
    if host not in LOOPBACK and host != "localhost" and not token:
        raise ValueError("Refusing to listen on a non-loopback address without a token")

    class Handler(BaseHTTPRequestHandler):
        server_version = "pipeline-crm"
        sys_version = ""

        def log_message(self, *args):  # keep the console quiet
            pass

        # ------------------------------------------------------------ helpers
        def _send(self, status: int, body: bytes, ctype: str, extra: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Security-Policy", CSP)
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            for k, v in (extra or {}).items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, payload) -> None:
            self._send(status, json.dumps(payload).encode(), "application/json; charset=utf-8")

        def _host_ok(self) -> bool:
            # Blocks DNS-rebinding attacks against a locally bound server.
            if token or host not in LOOPBACK:
                return True
            name = (self.headers.get("Host") or "").rsplit(":", 1)[0] if not (self.headers.get("Host") or "").startswith("[") else "[::1]"
            return name in LOOPBACK

        def _authorized(self) -> bool:
            if not token:
                return True
            given = self.headers.get("X-API-Key") or ""
            auth = self.headers.get("Authorization") or ""
            if auth.lower().startswith("bearer "):
                given = auth[7:].strip()
            return hmac.compare_digest(given.encode(), token.encode())

        def _body(self) -> bytes | None:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return None
            if length < 0 or length > MAX_BODY:
                return None
            return self.rfile.read(length)

        def _json_body(self):
            raw = self._body()
            if raw is None:
                self._json(413, {"error": "Request body too large or invalid"})
                return None
            try:
                return json.loads(raw.decode("utf-8") or "{}")
            except (ValueError, UnicodeDecodeError):
                self._json(400, {"error": "Body must be valid JSON"})
                return None

        # ------------------------------------------------------------- routing
        def _route(self, method: str) -> None:
            if not self._host_ok():
                return self._json(403, {"error": "Invalid Host header"})
            url = urlparse(self.path)
            path = url.path
            if method == "GET" and path in ("/", "/index.html"):
                return self._send(200, INDEX_HTML.encode(), "text/html; charset=utf-8")
            if method == "GET" and path == "/app.js":
                return self._send(200, APP_JS.encode(), "text/javascript; charset=utf-8")
            if method == "GET" and path == "/app.css":
                return self._send(200, APP_CSS.encode(), "text/css; charset=utf-8")
            if not path.startswith("/api/"):
                return self._json(404, {"error": "Not found"})
            if not self._authorized():
                return self._send(401, json.dumps({"error": "Unauthorized"}).encode(), "application/json", {"WWW-Authenticate": "Bearer"})
            q = parse_qs(url.query)
            try:
                if path == "/api/leads" and method == "GET":
                    return self._json(200, store.list((q.get("stage") or [None])[0], (q.get("q") or [None])[0]))
                if path == "/api/leads" and method == "POST":
                    data = self._json_body()
                    if data is None:
                        return
                    return self._json(201, store.create(data))
                m = re.fullmatch(r"/api/leads/(\d+)", path)
                if m:
                    lead_id = int(m.group(1))
                    if method == "GET":
                        lead = store.get(lead_id)
                        return self._json(200, lead) if lead else self._json(404, {"error": "Not found"})
                    if method == "PATCH":
                        data = self._json_body()
                        if data is None:
                            return
                        lead = store.update(lead_id, data)
                        return self._json(200, lead) if lead else self._json(404, {"error": "Not found"})
                    if method == "DELETE":
                        return self._json(200, {"deleted": True}) if store.delete(lead_id) else self._json(404, {"error": "Not found"})
                if path == "/api/due" and method == "GET":
                    return self._json(200, store.due())
                if path == "/api/stats" and method == "GET":
                    return self._json(200, store.stats())
                if path == "/api/export.csv" and method == "GET":
                    return self._send(200, store.export_csv().encode(), "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="leads.csv"'})
                if path == "/api/import" and method == "POST":
                    raw = self._body()
                    if raw is None:
                        return self._json(413, {"error": "Request body too large"})
                    created, errors = store.import_csv(raw.decode("utf-8", "replace"))
                    return self._json(200, {"created": created, "errors": errors[:50]})
            except ValidationError as e:
                return self._json(422, {"error": str(e)})
            return self._json(404, {"error": "Not found"})

        def do_GET(self):
            self._route("GET")

        def do_POST(self):
            self._route("POST")

        def do_PATCH(self):
            self._route("PATCH")

        def do_DELETE(self):
            self._route("DELETE")

    srv = ThreadingHTTPServer((host, port), Handler)
    srv.daemon_threads = True
    return srv
