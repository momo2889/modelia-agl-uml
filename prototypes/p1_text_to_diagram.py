"""Prototype P1 – Pipeline Texte → Génération IA → Validateur UML (2 essais max).

Implémente le cœur de UC1 (Générer un diagramme à partir d'un texte) :
- Appel à PasserelleIA (changeable : mock, gemini, mistral, openai, ollama)
- Validation systématique par P2 (validator.py)
- Boucle de correction automatique (2 nouvelles tentatives au maximum — UC1 A2)
- Export PlantUML en sortie si valide
- Conservation du texte et refus d'affichage d'un diagramme invalide en cas d'échec (UC1 E1)

Usage :
    python3 prototypes/p1_text_to_diagram.py --provider mock
    GEMINI_API_KEY=... python3 prototypes/p1_text_to_diagram.py --provider gemini
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from prototypes.ai_gateway import LLMProviderError, PasserelleIA, build_gateway_from_env
from prototypes.plantuml_exporter import to_plantuml
from prototypes.prompts import build_generation_prompts, build_repair_prompts
from prototypes.uml_schema import diagram_from_dict
from prototypes.validator import ValidationResult, validate_json_string

DATASET_P1 = Path(__file__).resolve().parent / "datasets" / "enonces_p1.json"


def _strip_markdown_fence(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


@dataclass
class GenerationOutcome:
    success: bool
    original_text: str
    attempts: int
    diagram: dict[str, Any] | None = None
    plantuml: str | None = None
    validation: ValidationResult | None = None
    error_message: str | None = None
    attempt_history: list[dict[str, Any]] = field(default_factory=list)


def generate_and_validate(
    text: str,
    gateway: PasserelleIA,
    diagram_type: str = "class",
    max_retries: int = 2,
) -> GenerationOutcome:
    """Exécute UC1 (hors UC2) : génération + validation + max_retries corrections auto."""
    attempt_history: list[dict[str, Any]] = []
    sys_prompt, user_prompt = build_generation_prompts(text, diagram_type=diagram_type)
    raw_output = ""
    last_validation: ValidationResult | None = None

    for attempt in range(1, max_retries + 2):  # 1 génération initiale + max_retries corrections
        operation = "uc1_generate" if attempt == 1 else f"uc1_repair_{attempt - 1}"
        try:
            raw_output = gateway.complete(sys_prompt, user_prompt, operation=operation)
        except LLMProviderError as exc:
            return GenerationOutcome(
                success=False,
                original_text=text,
                attempts=attempt,
                error_message=f"Service d'IA indisponible : {exc}",
                attempt_history=attempt_history,
            )

        validation = validate_json_string(raw_output)
        last_validation = validation
        attempt_history.append(
            {
                "attempt": attempt,
                "is_valid": validation.is_valid,
                "error_count": len(validation.errors),
                "warning_count": len(validation.warnings),
            }
        )

        if validation.is_valid:
            parsed = json.loads(_strip_markdown_fence(raw_output))
            puml = to_plantuml(diagram_from_dict(parsed))
            return GenerationOutcome(
                success=True,
                original_text=text,
                attempts=attempt,
                diagram=parsed,
                plantuml=puml,
                validation=validation,
                attempt_history=attempt_history,
            )

        if attempt <= max_retries:
            feedback = validation.format_feedback_for_llm()
            sys_prompt, user_prompt = build_repair_prompts(text, raw_output, feedback)

    return GenerationOutcome(
        success=False,
        original_text=text,
        attempts=max_retries + 1,
        validation=last_validation,
        error_message=(
            f"Échec après {max_retries + 1} tentatives : le diagramme reste invalide. "
            "Aucun diagramme erroné n'a été affiché et votre texte est conservé."
        ),
        attempt_history=attempt_history,
    )


def evaluate_class_recall(expected: list[str], generated_diagram: dict[str, Any]) -> dict[str, Any]:
    """Compare les classes générées aux classes attendues (métrique qualité IA)."""
    expected_norm = {c.lower(): c for c in expected}
    generated_names = {
        el["name"].lower(): el["name"]
        for el in generated_diagram.get("elements", [])
        if isinstance(el, dict) and isinstance(el.get("name"), str)
    }
    matched = [orig for k, orig in expected_norm.items() if k in generated_names]
    missing = [orig for k, orig in expected_norm.items() if k not in generated_names]
    recall = len(matched) / len(expected_norm) if expected_norm else 1.0
    return {
        "matched": matched,
        "missing": missing,
        "recall": round(recall, 3),
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Prototype P1 : Texte → Diagramme UML validé")
    parser.add_argument("--provider", choices=["auto", "mock", "gemini", "mistral", "openai", "ollama"], default="mock")
    parser.add_argument("--dataset", type=Path, default=DATASET_P1)
    args = parser.parse_args()

    gateway = build_gateway_from_env(args.provider)
    cases = json.loads(args.dataset.read_text(encoding="utf-8"))
    summary: list[dict[str, Any]] = []

    print(f"=== Prototype P1 — fournisseur : {gateway.primary.name} ({gateway.primary.model}) ===")
    for case in cases:
        outcome = generate_and_validate(case["enonce"], gateway)
        entry: dict[str, Any] = {
            "id": case["id"],
            "domaine": case["domaine"],
            "success": outcome.success,
            "attempts": outcome.attempts,
        }
        if outcome.success and outcome.diagram:
            metrics = evaluate_class_recall(case.get("classes_attendues", []), outcome.diagram)
            entry.update(metrics)
            print(
                f"[{case['id']}] OK en {outcome.attempts} essai(s) — "
                f"classes attendues retrouvées : {len(metrics['matched'])}/{len(case.get('classes_attendues', []))} "
                f"(rappel {metrics['recall'] * 100:.0f} %)"
            )
            if metrics["missing"]:
                print(f"   Manquantes : {', '.join(metrics['missing'])}")
        else:
            entry["error"] = outcome.error_message
            print(f"[{case['id']}] ÉCHEC — {outcome.error_message}")
        summary.append(entry)

    all_ok = all(item["success"] for item in summary)
    return 0 if all_ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
