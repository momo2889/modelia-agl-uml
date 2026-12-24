"""Tests multi-diagrammes (use_case, sequence, activity, state) : validation, PlantUML et P1."""

from __future__ import annotations

import unittest

from prototypes.ai_gateway import MockLLMProvider, PasserelleIA
from prototypes.p1_text_to_diagram import generate_and_validate
from prototypes.plantuml_exporter import to_plantuml
from prototypes.uml_schema import diagram_from_dict
from prototypes.validator import validate_diagram


class TestMultiDiagramUML(unittest.TestCase):
    def setUp(self) -> None:
        self.gw = PasserelleIA(primary=MockLLMProvider())

    def test_generate_and_export_all_5_types(self) -> None:
        for dtype, marker in (
            ("class", "class Livre"),
            ("use_case", "usecase"),
            ("sequence", "autonumber"),
            ("activity", "diamond"),
            ("state", "[*] -->"),
        ):
            with self.subTest(diagram_type=dtype):
                outcome = generate_and_validate("Gestion d'une bibliothèque universitaire", self.gw, diagram_type=dtype)
                self.assertTrue(outcome.success, msg=outcome.error_message)
                self.assertIsNotNone(outcome.plantuml)
                self.assertIn("@startuml", outcome.plantuml)
                self.assertIn(marker, outcome.plantuml)

    def test_use_case_include_from_actor_is_rejected(self) -> None:
        data = {
            "title": "UC invalide",
            "diagram_type": "use_case",
            "elements": [
                {"id": "a1", "name": "Client", "kind": "actor"},
                {"id": "uc1", "name": "Commander", "kind": "use_case"},
            ],
            "relations": [{"id": "r1", "kind": "include", "source": "a1", "target": "uc1"}],
        }
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("UC_REL_INVALID", {e.code for e in res.errors})

    def test_use_case_include_cycle_is_rejected(self) -> None:
        data = {
            "title": "UC cycle",
            "diagram_type": "use_case",
            "elements": [
                {"id": "a1", "name": "User", "kind": "actor"},
                {"id": "uc1", "name": "A", "kind": "use_case"},
                {"id": "uc2", "name": "B", "kind": "use_case"},
            ],
            "relations": [
                {"id": "r1", "kind": "include", "source": "uc1", "target": "uc2"},
                {"id": "r2", "kind": "include", "source": "uc2", "target": "uc1"},
            ],
        }
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("UC_INCLUDE_CYCLE", {e.code for e in res.errors})

    def test_sequence_requires_messages(self) -> None:
        data = {
            "title": "Seq vide",
            "diagram_type": "sequence",
            "elements": [
                {"id": "p1", "name": "Client", "kind": "actor"},
                {"id": "p2", "name": "Serveur", "kind": "participant"},
            ],
            "relations": [],
        }
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("SEQ_NO_MESSAGES", {e.code for e in res.errors})

    def test_activity_rejects_outgoing_from_final_and_missing_initial(self) -> None:
        data = {
            "title": "Act invalide",
            "diagram_type": "activity",
            "elements": [
                {"id": "a1", "name": "Payer", "kind": "action"},
                {"id": "fin", "name": "Fin", "kind": "final"},
            ],
            "relations": [{"id": "f1", "kind": "control_flow", "source": "fin", "target": "a1"}],
        }
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        codes = {e.code for e in res.errors}
        self.assertIn("ACT_NO_INITIAL", codes)
        self.assertIn("ACT_OUT_FROM_FINAL", codes)

    def test_state_rejects_missing_initial_and_out_from_final(self) -> None:
        data = {
            "title": "État invalide",
            "diagram_type": "state",
            "elements": [
                {"id": "s1", "name": "EnCours", "kind": "state"},
                {"id": "s2", "name": "", "kind": "final"},
            ],
            "relations": [{"id": "t1", "kind": "transition", "source": "s2", "target": "s1"}],
        }
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        codes = {e.code for e in res.errors}
        self.assertIn("STATE_NO_INITIAL", codes)
        self.assertIn("STATE_OUT_FROM_FINAL", codes)


if __name__ == "__main__":
    unittest.main()
