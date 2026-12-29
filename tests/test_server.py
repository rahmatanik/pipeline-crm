import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

import json
import threading
import urllib.error
import urllib.request

from pipeline_crm.server import make_server
from pipeline_crm.store import Store


class ApiTests(unittest.TestCase):
    token = None

    @classmethod
    def setUpClass(cls):
        cls.store = Store()
        cls.srv = make_server(cls.store, "127.0.0.1", 0, cls.token)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def call(self, method, path, body=None, headers=None, raw=False):
        data = body if isinstance(body, bytes) else (json.dumps(body).encode() if body is not None else None)
        req = urllib.request.Request(self.base + path, data=data, method=method, headers=headers or {})
        try:
            with urllib.request.urlopen(req) as r:
                payload = r.read()
                return r.status, (payload if raw else json.loads(payload or b"null")), r.headers
        except urllib.error.HTTPError as e:
            payload = e.read()
            return e.code, (payload if raw else json.loads(payload or b"null")), e.headers

    def test_full_lifecycle(self):
        status, lead, _ = self.call("POST", "/api/leads", {"name": "Ana", "email": "ana@example.com", "value": 250})
        self.assertEqual(status, 201)
        lid = lead["id"]
        self.assertEqual(self.call("PATCH", f"/api/leads/{lid}", {"stage": "proposal"})[1]["stage"], "proposal")
        self.assertEqual(self.call("GET", f"/api/leads/{lid}")[1]["name"], "Ana")
        self.assertEqual(len(self.call("GET", "/api/leads?stage=proposal")[1]), 1)
        self.assertEqual(self.call("GET", "/api/stats")[1]["open_value"], 250.0)
        self.assertEqual(self.call("DELETE", f"/api/leads/{lid}")[0], 200)
        self.assertEqual(self.call("GET", f"/api/leads/{lid}")[0], 404)

    def test_validation_and_malformed_requests(self):
        self.assertEqual(self.call("POST", "/api/leads", {"name": ""})[0], 422)
        self.assertEqual(self.call("POST", "/api/leads", b"{not json", {"Content-Type": "application/json"})[0], 400)
        self.assertEqual(self.call("PATCH", "/api/leads/99999", {"stage": "won"})[0], 404)
        self.assertEqual(self.call("GET", "/api/nope")[0], 404)

    def test_ui_assets_and_security_headers(self):
        status, body, headers = self.call("GET", "/", raw=True)
        self.assertEqual(status, 200)
        self.assertIn(b"Pipeline CRM", body)
        self.assertEqual(headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertNotIn(b"<script>", body)  # no inline scripts: the CSP would block them
        self.assertEqual(self.call("GET", "/app.js", raw=True)[0], 200)
        self.assertEqual(self.call("GET", "/app.css", raw=True)[0], 200)

    def test_csv_import_and_export_over_http(self):
        status, out, _ = self.call("POST", "/api/import", b"name,email\nZed,zed@example.com\n", {"Content-Type": "text/csv"})
        self.assertEqual((status, out["created"]), (200, 1))
        status, body, headers = self.call("GET", "/api/export.csv", raw=True)
        self.assertIn(b"Zed", body)
        self.assertIn("text/csv", headers["Content-Type"])

    def test_rejects_foreign_host_header(self):
        status, _, _ = self.call("GET", "/api/leads", headers={"Host": "evil.example.com"})
        self.assertEqual(status, 403)

    def test_oversized_body_is_rejected(self):
        status, _, _ = self.call("POST", "/api/leads", b"x", {"Content-Length": str(5 * 1024 * 1024)})
        self.assertIn(status, (400, 413))


class AuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = make_server(Store(), "127.0.0.1", 0, "s3cret")
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def status(self, path, headers=None):
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + path, headers=headers or {})) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    def test_token_required_for_api_but_not_for_ui(self):
        self.assertEqual(self.status("/"), 200)
        self.assertEqual(self.status("/api/leads"), 401)
        self.assertEqual(self.status("/api/leads", {"Authorization": "Bearer wrong"}), 401)
        self.assertEqual(self.status("/api/leads", {"Authorization": "Bearer s3cret"}), 200)
        self.assertEqual(self.status("/api/leads", {"X-API-Key": "s3cret"}), 200)

    def test_refuses_public_binding_without_token(self):
        with self.assertRaises(ValueError):
            make_server(Store(), "0.0.0.0", 0, None)


if __name__ == "__main__":
    unittest.main()
