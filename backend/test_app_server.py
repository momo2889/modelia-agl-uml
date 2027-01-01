"""Tests d'intégration HTTP complets de app_server.py (auth JWT, projets, partage, admin, UC1–UC16)."""

from __future__ import annotations

import json
import tempfile
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

from app_server import create_app_handler
from backend.config import Settings
from backend.database import Database
from backend.services import BackendServices
from prototypes.ai_gateway import MockLLMProvider, PasserelleIA


class TestAppServerAPI(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(cls._tmp.name)
        settings = Settings(
            db_path=tmp_dir / "app_test.db",
            jwt_secret="api-test-secret",
            jwt_ttl_seconds=3600,
            ai_timeout_seconds=5.0,
            exports_dir=tmp_dir / "exports",
        )
        cls.db = Database(settings.db_path)
        gw = PasserelleIA(primary=MockLLMProvider())
        services = BackendServices(cls.db, settings, gateway_override=gw)
        services.ensure_demo_admin("admin@test.local", "Admin@2026!")
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), create_app_handler(services))
        cls.base = f"http://127.0.0.1:{cls.server.server_port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()
        cls.db.close()
        cls._tmp.cleanup()

    def _req(self, method: str, path: str, body: dict | None = None, token: str | None = None) -> tuple[int, dict]:
        headers: dict[str, str] = {}
        data = None
        if body is not None:
            data = json.dumps(body).encode("utf-8")
            headers["Content-Type"] = "application/json"
        if token:
            headers["Authorization"] = f"Bearer {token}"
        req = urllib.request.Request(f"{self.base}{path}", data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as exc:
            raw = exc.read().decode("utf-8")
            return exc.code, json.loads(raw) if raw else {}

    def test_end_to_end_http_rbac_and_features(self) -> None:
        # 1. Health & protected route without token
        st, _ = self._req("GET", "/api/v1/health")
        self.assertEqual(st, 200)
        st, _ = self._req("GET", "/api/v1/projects")
        self.assertEqual(st, 401)

        # 2. Register Alice & Bob + login Admin
        st, alice_auth = self._req("POST", "/api/v1/auth/register", {
            "first_name": "Alice", "last_name": "Ndiaye", "email": "alice@esp.sn", "password": "Password123!"
        })
        self.assertEqual(st, 201)
        a_tok = alice_auth["access_token"]

        st, bob_auth = self._req("POST", "/api/v1/auth/register", {
            "first_name": "Bob", "last_name": "Sarr", "email": "bob@esp.sn", "password": "Password123!"
        })
        self.assertEqual(st, 201)
        b_tok = bob_auth["access_token"]

        st, adm_auth = self._req("POST", "/api/v1/auth/login", {
            "email": "admin@test.local", "password": "Admin@2026!"
        })
        self.assertEqual(st, 200)
        adm_tok = adm_auth["access_token"]

        # 3. Alice generates a use_case diagram
        st, projs = self._req("GET", "/api/v1/projects", token=a_tok)
        pid = projs["projects"][0]["id"]
        st, gen = self._req("POST", "/api/v1/ai/generate", {
            "project_id": pid,
            "diagram_type": "use_case",
            "text": "Un utilisateur s'authentifie et effectue une opération principale.",
        }, token=a_tok)
        self.assertEqual(st, 201)
        did = gen["id"]

        # 3b. Auto-selection F3/UC1 : l'IA choisit automatiquement 'state'
        st, auto_gen = self._req("POST", "/api/v1/ai/generate", {
            "project_id": pid,
            "diagram_type": "auto",
            "text": "Une commande commence au statut Brouillon puis passe Payée et Livrée.",
        }, token=a_tok)
        self.assertEqual(st, 201)
        self.assertTrue(auto_gen["auto_selected"])
        self.assertEqual(auto_gen["type"], "state")
        self.assertTrue(bool(auto_gen["selection_reason"]))

        # 4. Admin CANNOT read Alice's diagram (403 confidentiality!)
        st, _ = self._req("GET", f"/api/v1/diagrams/{did}", token=adm_tok)
        self.assertEqual(st, 403)

        # 5. Share READ-ONLY with NO export right to Bob
        st, sh = self._req("POST", f"/api/v1/diagrams/{did}/shares", {
            "recipient_email": "bob@esp.sn", "permission": "read", "can_export": False
        }, token=a_tok)
        self.assertEqual(st, 201)
        self.assertFalse(sh["can_export"])
        st, bob_shared = self._req("GET", "/api/v1/diagrams/shared-with-me", token=b_tok)
        self.assertEqual(len(bob_shared["diagrams"]), 1)
        self.assertEqual(bob_shared["diagrams"][0]["permission"], "read")
        self.assertFalse(bob_shared["diagrams"][0]["can_export"])
        # Bob cannot edit NOR export when can_export=False
        st, _ = self._req("PUT", f"/api/v1/diagrams/{did}", {"content_json": gen["content_json"]}, token=b_tok)
        self.assertEqual(st, 403)
        st, _ = self._req("GET", f"/api/v1/diagrams/{did}/export?format=plantuml", token=b_tok)
        self.assertEqual(st, 403)

        # 6. Upgrade Bob to WRITE + allow export -> Bob can edit AND export
        self._req("POST", f"/api/v1/diagrams/{did}/shares", {
            "recipient_email": "bob@esp.sn", "permission": "write", "can_export": True
        }, token=a_tok)
        st, saved = self._req("PUT", f"/api/v1/diagrams/{did}", {
            "content_json": gen["content_json"], "summary": "Ajustement Bob"
        }, token=b_tok)
        self.assertEqual(st, 200)
        self.assertEqual(saved["current_version"], 2)
        st, exp = self._req("GET", f"/api/v1/diagrams/{did}/export?format=plantuml", token=b_tok)
        self.assertEqual(st, 200)
        self.assertIn("@startuml", exp["content"])

        # 6b. Owner can rename diagram (PATCH), non-owner & admin get 403
        st, _ = self._req("PATCH", f"/api/v1/diagrams/{did}", {"title": "Piratage"}, token=b_tok)
        self.assertEqual(st, 403)
        st, _ = self._req("PATCH", f"/api/v1/diagrams/{did}", {"title": "Admin"}, token=adm_tok)
        self.assertEqual(st, 403)
        st, renamed = self._req("PATCH", f"/api/v1/diagrams/{did}", {"title": "Cas d'utilisation validé"}, token=a_tok)
        self.assertEqual(st, 200)
        self.assertEqual(renamed["title"], "Cas d'utilisation validé")

        # 7. Admin views users & AI stats (UC15, UC16)
        st, users = self._req("GET", "/api/v1/admin/users", token=adm_tok)
        self.assertEqual(st, 200)
        emails = {u["email"] for u in users["users"]}
        self.assertTrue({"alice@esp.sn", "bob@esp.sn", "admin@test.local"}.issubset(emails))
        st, stats = self._req("GET", "/api/v1/admin/ai-usage", token=adm_tok)
        self.assertEqual(st, 200)
        self.assertGreaterEqual(stats["total_calls"], 1)

    def test_email_otp_verification_flow(self) -> None:
        # 1. Demande de code OTP (mode démo local -> demo_code renvoyé)
        st, otp = self._req("POST", "/api/v1/auth/send-code", {"email": "claire@esp.sn"})
        self.assertEqual(st, 200)
        self.assertIn("demo_code", otp)
        code = otp["demo_code"]

        # 2. Mauvais code -> 422 refusé
        st, _ = self._req("POST", "/api/v1/auth/register", {
            "first_name": "Claire", "last_name": "Diagne",
            "email": "claire@esp.sn", "password": "Password123!",
            "verification_code": "000000" if code != "000000" else "999999",
        })
        self.assertEqual(st, 422)

        # 3. Bon code -> 201 compte créé
        st, ok = self._req("POST", "/api/v1/auth/register", {
            "first_name": "Claire", "last_name": "Diagne",
            "email": "claire@esp.sn", "password": "Password123!",
            "verification_code": code,
        })
        self.assertEqual(st, 201)
        self.assertEqual(ok["user"]["email"], "claire@esp.sn")


if __name__ == "__main__":
    unittest.main()
