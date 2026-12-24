"""Tests d'intégration du serveur démo local (demo_server.py) en mode mock."""

from __future__ import annotations

import json
import threading
import unittest
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer

from demo_server import create_handler


class TestDemoServer(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), create_handler(default_provider="mock"))
        cls.port = cls.server.server_port
        cls.base = f"http://127.0.0.1:{cls.port}"
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls) -> None:
        cls.server.shutdown()
        cls.server.server_close()

    def _get(self, path: str) -> tuple[int, dict]:
        with urllib.request.urlopen(f"{self.base}{path}", timeout=5) as resp:
            return resp.status, json.loads(resp.read().decode("utf-8"))

    def _post(self, path: str, payload: dict) -> tuple[int, dict]:
        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            f"{self.base}{path}",
            data=data,
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        try:
            with urllib.request.urlopen(req, timeout=5) as resp:
                return resp.status, json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as exc:
            return exc.code, json.loads(exc.read().decode("utf-8"))

    def test_health_and_static_index(self) -> None:
        status, data = self._get("/api/v1/health")
        self.assertEqual(status, 200)
        self.assertEqual(data["status"], "ok")
        self.assertEqual(data["active_provider"], "mock")

        with urllib.request.urlopen(f"{self.base}/", timeout=5) as resp:
            html = resp.read().decode("utf-8")
            self.assertEqual(resp.status, 200)
            self.assertIn("AGL UML", html)

    def test_analyze_detects_contradiction(self) -> None:
        status, data = self._post(
            "/api/v1/ai/analyze",
            {
                "provider": "mock",
                "text": "Une commande contient un seul produit unique mais veut des différents produits.",
            },
        )
        self.assertEqual(status, 200)
        self.assertFalse(data["coherent"])
        self.assertGreaterEqual(len(data["incoherences"]), 1)

    def test_generate_validate_correct_and_export(self) -> None:
        status, gen = self._post(
            "/api/v1/ai/generate",
            {
                "provider": "mock",
                "text": "Une bibliothèque gère des livres, exemplaires et emprunts.",
            },
        )
        self.assertEqual(status, 200)
        self.assertTrue(gen["validation"]["is_valid"])
        diagram = gen["diagram"]

        # Correction UC4 en mode mock
        c_status, corr = self._post(
            "/api/v1/ai/correct",
            {
                "provider": "mock",
                "diagram": diagram,
                "message": "Ajoute une classe Sanction liée à Emprunt",
            },
        )
        self.assertEqual(c_status, 200)
        self.assertEqual(corr["status"], "ok")
        names = {e["name"] for e in corr["diagram"]["elements"]}
        self.assertIn("Sanction", names)

        # Export PlantUML UC10
        e_status, exp = self._post("/api/v1/export/plantuml", {"diagram": corr["diagram"]})
        self.assertEqual(e_status, 200)
        self.assertIn("@startuml", exp["plantuml"])
        self.assertIn("class Sanction", exp["plantuml"])

    def test_validate_rejects_broken_diagram(self) -> None:
        bad = {
            "title": "Test cassé",
            "diagram_type": "class",
            "elements": [{"id": "a", "name": "Livre", "kind": "class", "attributes": [], "methods": []}],
            "relations": [{"id": "r1", "kind": "association", "source": "a", "target": "fantome"}],
        }
        status, val = self._post("/api/v1/ai/validate", {"diagram": bad})
        self.assertEqual(status, 200)
        self.assertFalse(val["is_valid"])
        self.assertEqual(val["error_count"], 1)


if __name__ == "__main__":
    unittest.main()
