"""Tests complets du backend (UC1–UC16 + sécurité + confidentialité admin)."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from backend.config import Settings
from backend.database import Database
from backend.security import AuthError, ForbiddenError, create_jwt, decode_jwt, hash_password, verify_password
from backend.services import BackendServices, ServiceError
from prototypes.ai_gateway import MockLLMProvider, PasserelleIA


class TestBackendEndToEnd(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        tmp_dir = Path(self._tmp.name)
        self.settings = Settings(
            db_path=tmp_dir / "test.db",
            jwt_secret="test-secret-key-2026",
            jwt_ttl_seconds=3600,
            ai_timeout_seconds=5.0,
            exports_dir=tmp_dir / "exports",
        )
        self.db = Database(self.settings.db_path)
        self.gateway = PasserelleIA(primary=MockLLMProvider())
        self.services = BackendServices(self.db, self.settings, gateway_override=self.gateway)
        self.services.ensure_demo_admin("admin@test.local", "Admin@1234")

    def tearDown(self) -> None:
        self.db.close()
        self._tmp.cleanup()

    def test_password_hash_and_jwt_roundtrip(self) -> None:
        hashed = hash_password("MonMotDePasse!")
        self.assertNotIn("MonMotDePasse!", hashed)
        self.assertTrue(verify_password("MonMotDePasse!", hashed))
        self.assertFalse(verify_password("Mauvais!", hashed))

        token = create_jwt("u1", "a@b.com", "user", self.settings.jwt_secret, ttl_seconds=60)
        payload = decode_jwt(token, self.settings.jwt_secret)
        self.assertEqual(payload["sub"], "u1")
        with self.assertRaises(AuthError):
            decode_jwt(token + "tamper", self.settings.jwt_secret)

    def test_full_lifecycle_security_and_uc_coverage(self) -> None:
        # UC12 : inscription de 2 utilisateurs (Alice et Bob) + login admin
        alice_auth = self.services.register("Alice", "Diop", "alice@test.local", "Secret1234")
        bob_auth = self.services.register("Bob", "Fall", "bob@test.local", "Secret1234")
        admin_auth = self.services.login("admin@test.local", "Admin@1234")
        alice = alice_auth["user"]
        bob = bob_auth["user"]
        admin = admin_auth["user"]

        # Email en doublon refusé (409)
        with self.assertRaises(ServiceError) as ctx:
            self.services.register("Alice2", "Test", "alice@test.local", "Secret1234")
        self.assertEqual(ctx.exception.status_code, 409)

        # UC8 : projet d'Alice
        projects = self.services.list_projects(alice)
        self.assertEqual(len(projects), 1)
        pid = projects[0]["id"]

        # UC2 : analyse texte
        analysis = self.services.analyze(alice, "Une commande contient un seul produit unique mais veut des différents produits.", project_id=pid)
        self.assertFalse(analysis["coherent"])

        # UC1 : génération + sauvegarde v1
        gen = self.services.generate_and_persist(alice, pid, "Une bibliothèque gère des livres, exemplaires et emprunts.", diagram_type="class")
        did = gen["id"]
        self.assertEqual(gen["current_version"], 1)

        # Sécurité : Bob (non partagé) ne peut pas ouvrir
        with self.assertRaises(ForbiddenError):
            self.services.get_diagram_detail(bob, did)

        # Sécurité EXPLICITE du rapport : l'administrateur NE PEUT PAS lire les diagrammes
        with self.assertRaises(ForbiddenError):
            self.services.get_diagram_detail(admin, did)
        with self.assertRaises(ForbiddenError):
            self.services.list_projects(admin)

        # UC9 : partage en LECTURE SEULE à Bob
        share = self.services.share_diagram(alice, did, "bob@test.local", "read")
        self.assertEqual(share["permission"], "read")
        bob_view = self.services.get_diagram_detail(bob, did)
        self.assertEqual(bob_view["permission"], "read")
        # Bob ne peut pas modifier un diagramme en lecture seule
        with self.assertRaises(ForbiddenError):
            self.services.save_diagram_edit(bob, did, gen["content_json"])

        # Passage en WRITE : Bob peut modifier -> crée v2
        self.services.share_diagram(alice, did, "bob@test.local", "write")
        edited = json.loads(json.dumps(gen["content_json"]))
        edited["title"] = "Bibliothèque modifiée par Bob"
        v2 = self.services.save_diagram_edit(bob, did, edited, title="Bibliothèque v2")
        self.assertEqual(v2["current_version"], 2)
        # Bob ne peut toujours pas supprimer ni repartager
        with self.assertRaises(ForbiddenError):
            self.services.delete_diagram(bob, did)
        with self.assertRaises(ForbiddenError):
            self.services.share_diagram(bob, did, "alice@test.local", "read")

        # UC8 : restauration v1 -> crée v3 (historique immuable)
        v3 = self.services.restore_version(alice, did, 1)
        self.assertEqual(v3["current_version"], 3)
        versions = self.services.list_versions(alice, did)
        self.assertEqual(len(versions), 3)

        # UC6 : explication IA & UC7 : évaluation IA
        exp = self.services.explain_diagram(alice, did)
        self.assertIn("Explication", exp["explanation"])
        ev = self.services.evaluate_diagram(alice, did)
        self.assertEqual(ev["score"], 84)

        # UC10 : export PlantUML & UC14 : génération code Java
        puml_exp = self.services.export_diagram(alice, did, "plantuml")
        self.assertIn("@startuml", puml_exp["content"])
        java_exp = self.services.export_diagram(alice, did, "java")
        self.assertIn("Livre.java", java_exp["files"])
        self.assertIn("public class Livre", java_exp["files"]["Livre.java"])
        self.assertIn("public enum EtatExemplaire", java_exp["files"]["EtatExemplaire.java"])

        # UC15 : admin gère les comptes (désactive Bob -> login refusé)
        users_admin = self.services.admin_list_users(admin)
        self.assertEqual(len(users_admin), 3)
        self.services.admin_set_user_active(admin, bob["id"], False)
        with self.assertRaises(ForbiddenError):
            self.services.login("bob@test.local", "Secret1234")

        # UC16 : admin consulte les métriques IA anonymisées
        stats = self.services.admin_ai_usage(admin)
        self.assertGreaterEqual(stats["total_calls"], 4)
        self.assertEqual(stats["error_count"], 0)


if __name__ == "__main__":
    unittest.main()
