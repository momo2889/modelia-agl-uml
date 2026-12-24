"""Prototype P3 – Analyse du texte et détection des incohérences (UC2).

Teste la capacité du service d'IA à repérer les contradictions, oublis et
ambiguïtés dans les 5 énoncés piégés de `datasets/enonces_p3_incoherences.json`.

Usage :
    python3 prototypes/p3_text_analysis.py --provider mock
    GEMINI_API_KEY=... python3 prototypes/p3_text_analysis.py --provider gemini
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
from prototypes.prompts import build_analysis_prompts

DATASET_P3 = Path(__file__).resolve().parent / "datasets" / "enonces_p3_incoherences.json"
VALID_INCOHERENCE_TYPES = ("contradiction", "oubli", "ambiguite_terminologique", "ambiguite")
VALID_SEVERITIES = ("critique", "majeure", "mineure")


def _clean_json_text(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


@dataclass
class AnalysisOutcome:
    success: bool
    coherent: bool = True
    incoherences: list[dict[str, Any]] = field(default_factory=list)
    attempts: int = 1
    error_message: str | None = None


def _parse_analysis_json(raw: str) -> tuple[bool, dict[str, Any] | None, str | None]:
    try:
        data = json.loads(_clean_json_text(raw))
    except json.JSONDecodeError as exc:
        return False, None, f"JSON invalide : {exc.msg}"

    if not isinstance(data, dict) or not isinstance(data.get("incoherences"), list):
        return False, None, "Le JSON doit contenir une liste 'incoherences'."

    for idx, item in enumerate(data["incoherences"]):
        if not isinstance(item, dict) or not isinstance(item.get("description"), str):
            return False, None, f"L'entrée incoherences[{idx}] doit avoir un champ 'description'."
        item.setdefault("type", "ambiguite")
        item.setdefault("severite", "majeure")
        item.setdefault("extrait", "")
        item.setdefault("suggestion", "")
    data["coherent"] = len(data["incoherences"]) == 0
    return True, data, None


def analyze_text(
    text: str, gateway: PasserelleIA, max_format_retries: int = 1
) -> AnalysisOutcome:
    """Exécute UC2 avec tolérance d'une nouvelle tentative si le JSON est malformé."""
    sys_prompt, user_prompt = build_analysis_prompts(text)
    last_error = ""

    for attempt in range(1, max_format_retries + 2):
        prompt = user_prompt
        if attempt > 1:
            prompt = (
                f"{user_prompt}\n\n"
                f"Attention, la réponse précédente n'était pas conforme ({last_error}). "
                "Renvoie strictement un objet JSON valide avec la clé 'incoherences'."
            )
        try:
            raw = gateway.complete(sys_prompt, prompt, operation=f"uc2_analyze_{attempt}")
        except LLMProviderError as exc:
            return AnalysisOutcome(
                success=False,
                attempts=attempt,
                error_message=f"Service d'IA indisponible : {exc}",
            )

        ok, parsed, err = _parse_analysis_json(raw)
        if ok and parsed is not None:
            return AnalysisOutcome(
                success=True,
                coherent=parsed["coherent"],
                incoherences=parsed["incoherences"],
                attempts=attempt,
            )
        last_error = err or "Format JSON non conforme."

    return AnalysisOutcome(
        success=False,
        attempts=max_format_retries + 1,
        error_message=f"Réponse IA non structurée après {max_format_retries + 1} tentative(s) : {last_error}",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description="Prototype P3 : Détection des incohérences")
    parser.add_argument("--provider", choices=["auto", "mock", "gemini", "mistral", "openai", "ollama"], default="mock")
    parser.add_argument("--dataset", type=Path, default=DATASET_P3)
    args = parser.parse_args()

    gateway = build_gateway_from_env(args.provider)
    cases = json.loads(args.dataset.read_text(encoding="utf-8"))

    print(f"=== Prototype P3 — fournisseur : {gateway.primary.name} ({gateway.primary.model}) ===")
    detected_cases = 0
    for case in cases:
        outcome = analyze_text(case["enonce"], gateway)
        if not outcome.success:
            print(f"[{case['id']}] ÉCHEC — {outcome.error_message}")
            continue
        nb = len(outcome.incoherences)
        expected_nb = len(case.get("incoherences_attendues", []))
        if nb > 0:
            detected_cases += 1
        print(f"[{case['id']}] {case['titre']} : {nb} détectée(s) (attendu : {expected_nb})")
        for inc in outcome.incoherences:
            print(f"   - [{inc['type']} / {inc['severite']}] {inc['description']}")

    print(f"\nCouverture de détection : {detected_cases}/{len(cases)} énoncé(s) signalé(s).")
    return 0 if detected_cases == len(cases) else 1


if __name__ == "__main__":
    raise SystemExit(main())
