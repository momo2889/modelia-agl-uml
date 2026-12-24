"""Tests unitaires du prototype P2 (Validateur UML) et de l'export PlantUML."""

from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from prototypes.plantuml_exporter import to_plantuml
from prototypes.uml_schema import diagram_from_dict
from prototypes.validator import validate_diagram, validate_json_string

DATASET_DIR = Path(__file__).resolve().parent / "datasets"


def _load_valid_biblio() -> dict:
    return json.loads((DATASET_DIR / "exemple_valide_bibliotheque.json").read_text(encoding="utf-8"))


class TestUMLValidator(unittest.TestCase):
    def test_valid_bibliotheque_passes(self) -> None:
        data = _load_valid_biblio()
        res = validate_diagram(data)
        self.assertTrue(res.is_valid, msg=res.format_feedback_for_llm())
        self.assertEqual(len(res.errors), 0)

    def test_markdown_fenced_json_is_accepted(self) -> None:
        raw = "```json\n" + json.dumps(_load_valid_biblio()) + "\n```"
        res = validate_json_string(raw)
        self.assertTrue(res.is_valid, msg=res.format_feedback_for_llm())

    def test_malformed_json_is_rejected(self) -> None:
        res = validate_json_string("{titre: invalide")
        self.assertFalse(res.is_valid)
        self.assertEqual(res.errors[0].code, "JSON_INVALID")

    def test_relation_to_missing_element_is_rejected(self) -> None:
        """Test explicitement prévu dans la section 8 du rapport d'Inception."""
        data = _load_valid_biblio()
        data["relations"].append(
            {
                "id": "r_fantome",
                "kind": "association",
                "source": "c_livre",
                "target": "c_inexistante",
            }
        )
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        codes = {e.code for e in res.errors}
        self.assertIn("RELATION_TARGET_UNKNOWN", codes)
        self.assertIn("c_inexistante", res.format_feedback_for_llm())

    def test_duplicate_class_name_case_insensitive(self) -> None:
        data = _load_valid_biblio()
        data["elements"].append({"id": "c_livre_2", "name": "livre", "kind": "class"})
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("CLASS_NAME_DUPLICATE", {e.code for e in res.errors})

    def test_invalid_multiplicities_are_rejected(self) -> None:
        for bad_mult in ("3..1", "abc", "0", "0..0", "-1..*"):
            with self.subTest(multiplicity=bad_mult):
                data = _load_valid_biblio()
                data["relations"][1]["target_multiplicity"] = bad_mult
                res = validate_diagram(data)
                self.assertFalse(res.is_valid)
                self.assertIn("MULT_INVALID", {e.code for e in res.errors})

    def test_inheritance_cycle_is_rejected(self) -> None:
        data = {
            "title": "Test cycle",
            "diagram_type": "class",
            "elements": [
                {"id": "a", "name": "ClasseA", "kind": "class"},
                {"id": "b", "name": "ClasseB", "kind": "class"},
                {"id": "c", "name": "ClasseC", "kind": "class"},
            ],
            "relations": [
                {"id": "r1", "kind": "inheritance", "source": "a", "target": "b"},
                {"id": "r2", "kind": "inheritance", "source": "b", "target": "c"},
                {"id": "r3", "kind": "inheritance", "source": "c", "target": "a"},
            ],
        }
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("INHERITANCE_CYCLE", {e.code for e in res.errors})

    def test_self_inheritance_is_rejected(self) -> None:
        data = {
            "title": "Test auto-héritage",
            "diagram_type": "class",
            "elements": [{"id": "a", "name": "ClasseA", "kind": "class"}],
            "relations": [{"id": "r1", "kind": "inheritance", "source": "a", "target": "a"}],
        }
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("SELF_INHERITANCE", {e.code for e in res.errors})

    def test_realization_target_must_be_interface(self) -> None:
        data = _load_valid_biblio()
        data["relations"].append(
            {
                "id": "r_bad_real",
                "kind": "realization",
                "source": "c_etudiant",
                "target": "c_livre",
            }
        )
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("REALIZATION_TARGET_NOT_INTERFACE", {e.code for e in res.errors})

    def test_abstract_method_in_concrete_class_is_rejected(self) -> None:
        data = copy.deepcopy(_load_valid_biblio())
        data["elements"][1]["methods"][0]["is_abstract"] = True  # Etudiant est concrète
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("ABSTRACT_METHOD_IN_CONCRETE_CLASS", {e.code for e in res.errors})

    def test_inheritance_with_multiplicity_is_rejected(self) -> None:
        data = _load_valid_biblio()
        data["relations"][0]["source_multiplicity"] = "1"
        res = validate_diagram(data)
        self.assertFalse(res.is_valid)
        self.assertIn("INHERITANCE_MULTIPLICITY", {e.code for e in res.errors})

    def test_isolated_class_raises_warning_only(self) -> None:
        data = _load_valid_biblio()
        data["elements"].append(
            {
                "id": "c_orpheline",
                "name": "Categorie",
                "kind": "class",
                "attributes": [{"name": "libelle", "type": "String", "visibility": "-"}],
                "methods": [],
            }
        )
        res = validate_diagram(data)
        self.assertTrue(res.is_valid)
        self.assertIn("ISOLATED_ELEMENT", {w.code for w in res.warnings})

    def test_composition_source_mult_gt_one_warns(self) -> None:
        data = _load_valid_biblio()
        data["relations"][1]["source_multiplicity"] = "0..*"
        res = validate_diagram(data)
        self.assertTrue(res.is_valid)
        self.assertIn("COMPOSITION_SOURCE_MULT", {w.code for w in res.warnings})

    def test_plantuml_export_from_valid_diagram(self) -> None:
        diagram = diagram_from_dict(_load_valid_biblio())
        puml = to_plantuml(diagram)
        self.assertIn("@startuml", puml)
        self.assertIn("abstract class Utilisateur", puml)
        self.assertIn("Etudiant --|> Utilisateur", puml)
        self.assertIn('Livre "1" *-- "1..*" Exemplaire : possède', puml)
        self.assertIn("@enduml", puml)


if __name__ == "__main__":
    unittest.main()
