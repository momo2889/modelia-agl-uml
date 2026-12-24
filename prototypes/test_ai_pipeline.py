"""Tests automatisés de la PasserelleIA et des prototypes P1 et P3."""

from __future__ import annotations

import json
import unittest
from pathlib import Path
from unittest.mock import MagicMock, patch
import io
import urllib.error

from prototypes.ai_gateway import (
    GeminiProvider,
    LLMProviderError,
    MockLLMProvider,
    PasserelleIA,
    _http_post_json,
    _sanitize_url,
    build_gateway_from_env,
)
from prototypes.p1_text_to_diagram import evaluate_class_recall, generate_and_validate
from prototypes.p3_text_analysis import analyze_text

DATASET_DIR = Path(__file__).resolve().parent / "datasets"


class TestAIPipeline(unittest.TestCase):
    def test_p1_auto_repair_succeeds_on_second_attempt(self) -> None:
        """UC1 A2 : si l'essai 1 est invalide, le validateur guide l'essai 2."""
        valid_json = (DATASET_DIR / "exemple_valide_bibliotheque.json").read_text(encoding="utf-8")
        invalid_json = json.dumps(
            {
                "title": "Bibliothèque cassée",
                "diagram_type": "class",
                "elements": [{"id": "c_livre", "name": "Livre", "kind": "class", "attributes": [], "methods": []}],
                "relations": [{"id": "r1", "kind": "association", "source": "c_livre", "target": "c_fantome"}],
            }
        )
        seen_prompts: list[str] = []

        def flaky_handler(sys_p: str, user_p: str) -> str:
            seen_prompts.append(user_p)
            return invalid_json if len(seen_prompts) == 1 else valid_json

        gateway = PasserelleIA(primary=MockLLMProvider(handler=flaky_handler))
        outcome = generate_and_validate("Gestion de bibliothèque", gateway, max_retries=2)

        self.assertTrue(outcome.success)
        self.assertEqual(outcome.attempts, 2)
        self.assertIn("RELATION_TARGET_UNKNOWN", seen_prompts[1])
        self.assertIn("c_fantome", seen_prompts[1])
        self.assertIsNotNone(outcome.plantuml)
        self.assertEqual(len(gateway.usage_log), 2)

    def test_p1_stops_after_max_retries_and_keeps_text(self) -> None:
        """UC1 E1 : après 2 corrections ratées, aucun diagramme faux n'est renvoyé."""
        always_bad = MockLLMProvider(handler=lambda s, u: "{pas du json")
        gateway = PasserelleIA(primary=always_bad)
        text = "Un système de vente en ligne avec panier et paiement."
        outcome = generate_and_validate(text, gateway, max_retries=2)

        self.assertFalse(outcome.success)
        self.assertEqual(outcome.attempts, 3)  # 1 initial + 2 retries
        self.assertEqual(always_bad.call_count, 3)
        self.assertIsNone(outcome.diagram)
        self.assertEqual(outcome.original_text, text)

    def test_gateway_switches_to_fallback_on_error(self) -> None:
        """UC1 E2 / Risque R3 : bascule automatique vers le modèle local de secours."""
        valid_json = (DATASET_DIR / "exemple_valide_bibliotheque.json").read_text(encoding="utf-8")
        primary = MockLLMProvider(fail_with="Timeout après 15 s")
        fallback = MockLLMProvider(handler=lambda s, u: valid_json, model="qwen2.5-coder:7b")
        gateway = PasserelleIA(primary=primary, fallback=fallback)

        outcome = generate_and_validate("Bibliothèque universitaire", gateway)
        self.assertTrue(outcome.success)
        self.assertEqual(len(gateway.usage_log), 2)
        self.assertFalse(gateway.usage_log[0].success)
        self.assertTrue(gateway.usage_log[1].success)
        self.assertTrue(gateway.usage_log[1].used_fallback)

    def test_p1_dataset_all_valid_in_mock_mode(self) -> None:
        cases = json.loads((DATASET_DIR / "enonces_p1.json").read_text(encoding="utf-8"))
        gateway = PasserelleIA(primary=MockLLMProvider())
        for case in cases:
            with self.subTest(case_id=case["id"]):
                outcome = generate_and_validate(case["enonce"], gateway)
                self.assertTrue(outcome.success, msg=outcome.error_message)
                self.assertIsNotNone(outcome.diagram)
                recall = evaluate_class_recall(case["classes_attendues"], outcome.diagram)
                self.assertEqual(recall["recall"], 1.0, msg=f"Manquantes : {recall['missing']}")

    def test_p3_dataset_detects_all_inconsistencies_in_mock_mode(self) -> None:
        cases = json.loads((DATASET_DIR / "enonces_p3_incoherences.json").read_text(encoding="utf-8"))
        gateway = PasserelleIA(primary=MockLLMProvider())
        for case in cases:
            with self.subTest(case_id=case["id"]):
                outcome = analyze_text(case["enonce"], gateway)
                self.assertTrue(outcome.success, msg=outcome.error_message)
                self.assertFalse(outcome.coherent)
                self.assertGreaterEqual(len(outcome.incoherences), 1)

    def test_p3_retries_once_on_malformed_json(self) -> None:
        calls = 0

        def handler(s: str, u: str) -> str:
            nonlocal calls
            calls += 1
            if calls == 1:
                return "désolé voici la réponse sans json"
            return json.dumps({"coherent": True, "incoherences": []})

        gateway = PasserelleIA(primary=MockLLMProvider(handler=handler))
        outcome = analyze_text("Énoncé clair et simple.", gateway, max_format_retries=1)
        self.assertTrue(outcome.success)
        self.assertTrue(outcome.coherent)
        self.assertEqual(outcome.attempts, 2)

    def test_build_gateway_from_env_selection(self) -> None:
        with patch.dict("os.environ", {}, clear=True):
            gw = build_gateway_from_env(load_env_file=False)
            self.assertEqual(gw.primary.name, "mock")

        with patch.dict("os.environ", {"GEMINI_API_KEY": "fake-key"}, clear=True):
            gw = build_gateway_from_env("auto", load_env_file=False)
            self.assertEqual(gw.primary.name, "gemini")

        with patch.dict(
            "os.environ",
            {"MISTRAL_API_KEY": "fake-key", "OLLAMA_FALLBACK_ENABLED": "true"},
            clear=True,
        ):
            gw = build_gateway_from_env("mistral", load_env_file=False)
            self.assertEqual(gw.primary.name, "mistral")
            self.assertIsNotNone(gw.fallback)
            self.assertEqual(gw.fallback.name, "ollama")

    def test_sanitize_url_redacts_api_key(self) -> None:
        raw = "https://example.test/v1/models?key=SUPER_SECRET_123&alt=json"
        sanitized = _sanitize_url(raw)
        self.assertNotIn("SUPER_SECRET_123", sanitized)
        self.assertIn("REDACTED", sanitized)

    def test_gemini_uses_header_not_query_param(self) -> None:
        captured: dict = {}

        def fake_post(url: str, payload: dict, headers: dict, timeout_s: float) -> dict:
            captured["url"] = url
            captured["headers"] = headers
            return {"candidates": [{"content": {"parts": [{"text": "{}"}]}}]}

        with patch("prototypes.ai_gateway._http_post_json", side_effect=fake_post):
            provider = GeminiProvider(api_key="my-secret-key", model="gemini-2.5-flash")
            provider.complete("sys", "usr")

        self.assertNotIn("my-secret-key", captured["url"])
        self.assertNotIn("?key=", captured["url"])
        self.assertEqual(captured["headers"].get("x-goog-api-key"), "my-secret-key")

    def test_http_post_retries_on_503_then_succeeds(self) -> None:
        err_503 = urllib.error.HTTPError(
            url="https://example.test/api?key=SECRET",
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"overloaded"}'),
        )
        ok_resp = MagicMock()
        ok_resp.__enter__.return_value.read.return_value = b'{"ok": true}'

        with (
            patch("urllib.request.urlopen", side_effect=[err_503, ok_resp]) as mock_open,
            patch("time.sleep") as mock_sleep,
        ):
            data = _http_post_json(
                "https://example.test/api?key=SECRET",
                {"a": 1},
                headers={"Content-Type": "application/json"},
                timeout_s=5.0,
                max_transient_retries=2,
                retry_delay_s=0.1,
            )
        self.assertEqual(data, {"ok": True})
        self.assertEqual(mock_open.call_count, 2)
        mock_sleep.assert_called_once()

    def test_http_post_error_does_not_leak_key(self) -> None:
        err_503 = urllib.error.HTTPError(
            url="https://example.test/api?key=SECRET_KEY_VALUE",
            code=503,
            msg="Service Unavailable",
            hdrs=None,
            fp=io.BytesIO(b'{"error":"overloaded"}'),
        )
        with patch("urllib.request.urlopen", side_effect=err_503):
            with self.assertRaises(LLMProviderError) as ctx:
                _http_post_json(
                    "https://example.test/api?key=SECRET_KEY_VALUE",
                    {},
                    headers={},
                    timeout_s=5.0,
                    max_transient_retries=0,
                )
        self.assertNotIn("SECRET_KEY_VALUE", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
