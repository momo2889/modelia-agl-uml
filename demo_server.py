"""Serveur web local sans dépendance externe pour tester immédiatement l'AGL UML.

Implémente les routes cœur de notre contrat API (docs/elaboration/E2_api_rest.md)
en réutilisant directement le moteur E1 (PasserelleIA, ValidateurUML, export PlantUML).

Lancement :
    python3 demo_server.py
Puis ouvrir :
    http://127.0.0.1:8000
"""

from __future__ import annotations

import json
import mimetypes
import re
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

ROOT_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT_DIR / "demo_web"
DATASET_DIR = ROOT_DIR / "prototypes" / "datasets"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from prototypes.ai_gateway import (
    LLMProviderError,
    MockLLMProvider,
    PasserelleIA,
    build_gateway_from_env,
    load_dotenv,
)
from prototypes.p1_text_to_diagram import generate_and_validate
from prototypes.p3_text_analysis import analyze_text
from prototypes.plantuml_exporter import to_plantuml
from prototypes.prompts import (
    build_correction_prompts,
    build_evaluate_prompts,
    build_explain_prompts,
)
from prototypes.uml_schema import VALID_DIAGRAM_TYPES, diagram_from_dict
from prototypes.validator import validate_diagram
from backend.java_exporter import generate_java_bundle

MAX_BODY_BYTES = 1_000_000  # 1 Mo


def _clean_json_text(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _auto_layout_positions(diagram: dict[str, Any]) -> dict[str, Any]:
    """Ajoute des coordonnées initiales propres aux classes qui n'en ont pas."""
    elements = diagram.get("elements", [])
    cols = max(2, min(4, int(len(elements) ** 0.5 + 0.99)))
    spacing_x = 290
    spacing_y = 240
    margin_x = 60
    margin_y = 60

    for idx, el in enumerate(elements):
        if not isinstance(el, dict):
            continue
        pos = el.get("position")
        if isinstance(pos, dict) and "x" in pos and "y" in pos:
            continue
        col = idx % cols
        row = idx // cols
        el["position"] = {
            "x": margin_x + col * spacing_x,
            "y": margin_y + row * spacing_y,
        }
    return diagram


def _make_gateway(requested_provider: str | None) -> PasserelleIA:
    """Construit la passerelle IA (ne renvoie jamais la clé au frontend)."""
    choice = (requested_provider or "auto").strip().lower()
    if choice not in ("auto", "mock", "gemini", "mistral", "openai", "ollama"):
        choice = "auto"
    return build_gateway_from_env(provider_override=choice)


def _mock_chat_correction(current_diagram: dict[str, Any], message: str) -> dict[str, Any]:
    """Simulation hors ligne simple pour tester le dialogue UC4 sans clé API."""
    updated = json.loads(json.dumps(current_diagram))
    low = message.lower()
    match = re.search(r"(?:ajoute|ajouter|crée|créer)\s+(?:une\s+)?classe\s+([A-Za-zÀ-ÖØ-öø-ÿ_][A-Za-zÀ-ÖØ-öø-ÿ0-9_]*)", message, flags=re.IGNORECASE)
    if match:
        raw_name = match.group(1)
        class_name = raw_name[0].upper() + raw_name[1:]
        new_id = f"c_{raw_name.lower()}"
        if any(e.get("id") == new_id for e in updated.get("elements", [])):
            return {
                "status": "clarification",
                "question": f"La classe « {class_name} » existe déjà. Souhaites-tu ajouter un attribut ou une relation ?",
            }
        updated.setdefault("elements", []).append(
            {
                "id": new_id,
                "name": class_name,
                "kind": "class",
                "attributes": [{"name": "id", "type": "int", "visibility": "-"}],
                "methods": [],
            }
        )
        # Si une autre classe est mentionnée, on crée un lien automatique
        for existing in updated.get("elements", []):
            ex_name = existing.get("name", "")
            if existing.get("id") != new_id and ex_name.lower() in low:
                updated.setdefault("relations", []).append(
                    {
                        "id": f"r_{len(updated.get('relations', [])) + 1}_{new_id}",
                        "kind": "association",
                        "source": existing["id"],
                        "target": new_id,
                        "source_multiplicity": "1",
                        "target_multiplicity": "0..*",
                    }
                )
                break
        return {"status": "ok", "diagram": updated}

    return {
        "status": "clarification",
        "question": (
            "En mode simulé (Mock), essaie par exemple : « Ajoute une classe Paiement liée à Commande » "
            "ou passe le sélecteur sur Gemini pour un dialogue libre complet."
        ),
    }


def _handle_ai_correct(
    current_diagram: dict[str, Any], message: str, provider_choice: str
) -> dict[str, Any]:
    if not isinstance(message, str) or not message.strip():
        return {"status": "error", "error": "La demande de modification est vide."}

    gateway = _make_gateway(provider_choice)
    if gateway.primary.name == "mock":
        payload = _mock_chat_correction(current_diagram, message)
    else:
        sys_prompt, user_prompt = build_correction_prompts(current_diagram, message)
        raw = gateway.complete(sys_prompt, user_prompt, operation="uc4_chat_correct")
        parsed = json.loads(_clean_json_text(raw))
        if isinstance(parsed, dict) and "status" in parsed:
            payload = parsed
        elif isinstance(parsed, dict) and "elements" in parsed:
            payload = {"status": "ok", "diagram": parsed}
        else:
            return {
                "status": "clarification",
                "question": "Peux-tu préciser quelle classe, attribut ou relation modifier ?",
            }

    if payload.get("status") == "clarification":
        return {
            "status": "clarification",
            "question": payload.get("question", "Peux-tu préciser ta demande ?"),
            "provider": gateway.primary.name,
        }

    new_diagram = payload.get("diagram")
    validation = validate_diagram(new_diagram)
    if not validation.is_valid:
        return {
            "status": "invalid",
            "error": "La modification proposée par l'IA rendrait le diagramme invalide : l'état précédent est conservé.",
            "validation": validation.to_dict(),
            "provider": gateway.primary.name,
        }

    _auto_layout_positions(new_diagram)
    puml = to_plantuml(diagram_from_dict(new_diagram))
    return {
        "status": "ok",
        "diagram": new_diagram,
        "plantuml": puml,
        "validation": validation.to_dict(),
        "provider": gateway.primary.name,
        "model": gateway.primary.model,
    }


def _build_presets() -> list[dict[str, str]]:
    presets: list[dict[str, str]] = []
    p1_path = DATASET_DIR / "enonces_p1.json"
    if p1_path.is_file():
        for item in json.loads(p1_path.read_text(encoding="utf-8")):
            presets.append(
                {
                    "id": item["id"],
                    "label": item["domaine"],
                    "text": item["enonce"],
                    "kind": "normal",
                }
            )
    p3_path = DATASET_DIR / "enonces_p3_incoherences.json"
    if p3_path.is_file():
        p3_items = json.loads(p3_path.read_text(encoding="utf-8"))
        for item in p3_items[:2]:
            presets.append(
                {
                    "id": item["id"],
                    "label": f"Piège : {item['titre']}",
                    "text": item["enonce"],
                    "kind": "tricky",
                }
            )
    return presets


def create_handler(default_provider: str | None = None):
    """Crée un gestionnaire HTTP (permet aussi le test unitaire avec mock)."""

    class DemoHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            # Logs concis dans le terminal
            print(f"[HTTP] {self.command} {self.path} -> {args[1] if len(args) > 1 else ''}")

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _read_json_body(self) -> dict[str, Any]:
            length_hdr = self.headers.get("Content-Length", "0")
            try:
                length = int(length_hdr)
            except ValueError as exc:
                raise ValueError("En-tête Content-Length invalide.") from exc
            if length <= 0 or length > MAX_BODY_BYTES:
                raise ValueError("Corps de requête vide ou trop volumineux.")
            raw = self.rfile.read(length)
            parsed = json.loads(raw.decode("utf-8"))
            if not isinstance(parsed, dict):
                raise ValueError("Le corps JSON doit être un objet.")
            return parsed

        def _serve_static(self, rel_path: str) -> None:
            if rel_path in ("", "/"):
                target = WEB_DIR / "index.html"
            else:
                target = (WEB_DIR / rel_path.lstrip("/")).resolve()
                if not str(target).startswith(str(WEB_DIR.resolve())):
                    self._send_json({"error": "Accès interdit."}, HTTPStatus.FORBIDDEN)
                    return

            if not target.is_file():
                self._send_json({"error": "Ressource introuvable."}, HTTPStatus.NOT_FOUND)
                return

            mime, _ = mimetypes.guess_type(str(target))
            data = target.read_bytes()
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", f"{mime or 'application/octet-stream'}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            if path == "/api/v1/health":
                load_dotenv()
                gw = _make_gateway(default_provider)
                import os

                available = ["mock"]
                if os.getenv("GEMINI_API_KEY"):
                    available.append("gemini")
                if os.getenv("MISTRAL_API_KEY"):
                    available.append("mistral")
                if os.getenv("OPENAI_API_KEY"):
                    available.append("openai")
                self._send_json(
                    {
                        "status": "ok",
                        "active_provider": gw.primary.name,
                        "active_model": gw.primary.model,
                        "available_providers": available,
                    }
                )
                return

            if path == "/api/v1/presets":
                self._send_json({"presets": _build_presets()})
                return

            if path == "/api/v1/sample-diagram":
                sample_path = DATASET_DIR / "exemple_valide_bibliotheque.json"
                sample = json.loads(sample_path.read_text(encoding="utf-8"))
                _auto_layout_positions(sample)
                puml = to_plantuml(diagram_from_dict(sample))
                val = validate_diagram(sample)
                self._send_json({"diagram": sample, "plantuml": puml, "validation": val.to_dict()})
                return

            self._serve_static(path)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._read_json_body()
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, HTTPStatus.BAD_REQUEST)
                return

            provider_choice = str(body.get("provider") or default_provider or "auto")

            try:
                if path == "/api/v1/ai/analyze":
                    text = str(body.get("text") or "").strip()
                    if not text:
                        self._send_json({"error": "Le texte à analyser est vide."}, HTTPStatus.BAD_REQUEST)
                        return
                    gw = _make_gateway(provider_choice)
                    outcome = analyze_text(text, gw)
                    if not outcome.success:
                        self._send_json({"error": outcome.error_message}, HTTPStatus.BAD_GATEWAY)
                        return
                    self._send_json(
                        {
                            "coherent": outcome.coherent,
                            "incoherences": outcome.incoherences,
                            "attempts": outcome.attempts,
                            "provider": gw.primary.name,
                            "model": gw.primary.model,
                        }
                    )
                    return

                if path == "/api/v1/ai/generate":
                    text = str(body.get("text") or "").strip()
                    if not text:
                        self._send_json({"error": "La description est vide."}, HTTPStatus.BAD_REQUEST)
                        return
                    diagram_type = str(body.get("diagram_type") or "class")
                    if diagram_type not in VALID_DIAGRAM_TYPES:
                        self._send_json(
                            {"error": f"Type de diagramme non supporté : {diagram_type}"},
                            HTTPStatus.BAD_REQUEST,
                        )
                        return
                    gw = _make_gateway(provider_choice)
                    outcome = generate_and_validate(text, gw, diagram_type=diagram_type, max_retries=2)
                    if not outcome.success or not outcome.diagram:
                        self._send_json(
                            {
                                "error": outcome.error_message,
                                "attempts": outcome.attempts,
                                "validation": outcome.validation.to_dict() if outcome.validation else None,
                            },
                            HTTPStatus.UNPROCESSABLE_ENTITY,
                        )
                        return
                    _auto_layout_positions(outcome.diagram)
                    self._send_json(
                        {
                            "diagram": outcome.diagram,
                            "plantuml": outcome.plantuml,
                            "attempts": outcome.attempts,
                            "validation": outcome.validation.to_dict() if outcome.validation else None,
                            "provider": gw.primary.name,
                            "model": gw.primary.model,
                            "usage_log": [r.to_dict() for r in gw.usage_log],
                        }
                    )
                    return

                if path == "/api/v1/ai/validate":
                    diagram = body.get("diagram")
                    res = validate_diagram(diagram)
                    self._send_json(res.to_dict())
                    return

                if path == "/api/v1/ai/correct":
                    current_diagram = body.get("diagram")
                    message = str(body.get("message") or "")
                    if not isinstance(current_diagram, dict):
                        self._send_json({"error": "Diagramme courant manquant."}, HTTPStatus.BAD_REQUEST)
                        return
                    resp = _handle_ai_correct(current_diagram, message, provider_choice)
                    code = HTTPStatus.OK if resp.get("status") != "error" else HTTPStatus.BAD_REQUEST
                    self._send_json(resp, code)
                    return

                if path == "/api/v1/export/plantuml":
                    diagram = body.get("diagram")
                    res = validate_diagram(diagram)
                    if not res.is_valid:
                        self._send_json(
                            {"error": "Diagramme invalide.", "validation": res.to_dict()},
                            HTTPStatus.UNPROCESSABLE_ENTITY,
                        )
                        return
                    puml = to_plantuml(diagram_from_dict(diagram))
                    self._send_json({"plantuml": puml, "validation": res.to_dict()})
                    return

                if path == "/api/v1/export/java":
                    diagram = body.get("diagram")
                    res = validate_diagram(diagram)
                    if not res.is_valid:
                        self._send_json(
                            {"error": "Diagramme invalide.", "validation": res.to_dict()},
                            HTTPStatus.UNPROCESSABLE_ENTITY,
                        )
                        return
                    uml = diagram_from_dict(diagram)
                    if uml.diagram_type != "class":
                        self._send_json(
                            {"error": "La génération de code Java (UC14) s'applique aux diagrammes de classes."},
                            HTTPStatus.BAD_REQUEST,
                        )
                        return
                    self._send_json({"java": generate_java_bundle(uml)})
                    return

                if path == "/api/v1/ai/explain":
                    diagram = body.get("diagram")
                    if not isinstance(diagram, dict):
                        self._send_json({"error": "Diagramme manquant."}, HTTPStatus.BAD_REQUEST)
                        return
                    gw = _make_gateway(provider_choice)
                    sys_p, usr_p = build_explain_prompts(diagram, focus=body.get("focus"))
                    explanation = gw.complete(sys_p, usr_p, operation="uc6_explain")
                    self._send_json({"explanation": explanation, "provider": gw.primary.name, "model": gw.primary.model})
                    return

                if path == "/api/v1/ai/evaluate":
                    diagram = body.get("diagram")
                    if not isinstance(diagram, dict):
                        self._send_json({"error": "Diagramme manquant."}, HTTPStatus.BAD_REQUEST)
                        return
                    gw = _make_gateway(provider_choice)
                    sys_p, usr_p = build_evaluate_prompts(diagram)
                    raw = gw.complete(sys_p, usr_p, operation="uc7_evaluate")
                    try:
                        parsed = json.loads(_clean_json_text(raw))
                    except json.JSONDecodeError:
                        parsed = {"score": None, "summary": raw, "errors": [], "advice": []}
                    self._send_json({**parsed, "provider": gw.primary.name, "model": gw.primary.model})
                    return

                self._send_json({"error": "Endpoint inconnu."}, HTTPStatus.NOT_FOUND)
            except LLMProviderError as exc:
                self._send_json({"error": f"Erreur service IA : {exc}"}, HTTPStatus.BAD_GATEWAY)
            except Exception as exc:
                self._send_json({"error": f"Erreur interne : {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

    return DemoHandler


def main() -> int:
    load_dotenv()
    host = "127.0.0.1"
    port = 8000
    server = ThreadingHTTPServer((host, port), create_handler())
    print(f"\n  AGL UML (Démo locale testable) prêt sur : http://{host}:{port}\n")
    print("  Appuie sur Ctrl+C pour arrêter.\n")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur.")
    finally:
        server.server_close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
