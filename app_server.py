"""Serveur complet de l'AGL UML piloté par l'IA (Construction C2/C3).

Expose l'intégralité du contrat REST (docs/elaboration/E2_api_rest.md) connecté à :
- backend/services.py (UC1 à UC16)
- backend/database.py (persistance SQLite locale, alignée sur E2_schema_db.sql)
- backend/security.py (hash PBKDF2-SHA256 + JWT HS256 + cloisonnement admin)
- web/ (interface finale ergonomique, pensée pour les débutants)

Lancement :
    python3 app_server.py
Puis ouvrir :
    http://127.0.0.1:8080
"""

from __future__ import annotations

import json
import mimetypes
import os
import re
import sys
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

ROOT_DIR = Path(__file__).resolve().parent
WEB_DIR = ROOT_DIR / "web"
DATASET_DIR = ROOT_DIR / "prototypes" / "datasets"

if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from backend.config import load_settings
from backend.database import Database
from backend.security import AuthError, ForbiddenError, decode_jwt, extract_bearer_token
from backend.services import BackendServices, ServiceError
from prototypes.ai_gateway import LLMProviderError, PasserelleIA
from prototypes.validator import validate_diagram

MAX_BODY_BYTES = 2_000_000  # 2 Mo

# Expressions régulières des routes dynamiques
_RE_PROJECT = re.compile(r"^/api/v1/projects/([^/]+)$")
_RE_PROJECT_DIAGRAMS = re.compile(r"^/api/v1/projects/([^/]+)/diagrams$")
_RE_DIAGRAM = re.compile(r"^/api/v1/diagrams/([^/]+)$")
_RE_DIAGRAM_VERSIONS = re.compile(r"^/api/v1/diagrams/([^/]+)/versions$")
_RE_DIAGRAM_RESTORE = re.compile(r"^/api/v1/diagrams/([^/]+)/versions/(\d+)/restore$")
_RE_DIAGRAM_SHARES = re.compile(r"^/api/v1/diagrams/([^/]+)/shares$")
_RE_DIAGRAM_SHARE_DEL = re.compile(r"^/api/v1/diagrams/([^/]+)/shares/([^/]+)$")
_RE_DIAGRAM_AI_CORRECT = re.compile(r"^/api/v1/diagrams/([^/]+)/ai-correct$")
_RE_DIAGRAM_AI_EXPLAIN = re.compile(r"^/api/v1/diagrams/([^/]+)/ai-explain$")
_RE_DIAGRAM_AI_EVALUATE = re.compile(r"^/api/v1/diagrams/([^/]+)/ai-evaluate$")
_RE_DIAGRAM_EXPORT = re.compile(r"^/api/v1/diagrams/([^/]+)/export$")
_RE_ADMIN_USER = re.compile(r"^/api/v1/admin/users/([^/]+)$")


def _guided_examples() -> list[dict[str, str]]:
    """Exemples guidés en langage simple pour les utilisateurs novices en UML."""
    return [
        {
            "id": "ex_biblio",
            "title": "Bibliothèque",
            "diagram_type": "class",
            "text": (
                "Une bibliothèque prête des livres à des étudiants et des enseignants. "
                "Chaque livre possède un titre, un auteur, un ISBN et existe en plusieurs exemplaires "
                "numérotés. Un emprunt enregistre la date de sortie, la date de retour prévue et "
                "la date de retour réelle."
            ),
        },
        {
            "id": "ex_boutique",
            "title": "Boutique en ligne (parcours)",
            "diagram_type": "use_case",
            "text": (
                "Sur une boutique en ligne, un client peut parcourir le catalogue, ajouter des produits "
                "au panier, passer une commande et payer en ligne (en s'authentifiant obligatoirement). "
                "Un administrateur gère les produits et suit les commandes."
            ),
        },
        {
            "id": "ex_paiement",
            "title": "Paiement mobile (étapes)",
            "diagram_type": "sequence",
            "text": (
                "Le client valide son panier sur l'interface web. Le serveur vérifie le stock en base "
                "de données, appelle le service de paiement mobile, puis enregistre la commande et "
                "affiche la confirmation au client."
            ),
        },
        {
            "id": "ex_inscription",
            "title": "Inscription étudiant (processus)",
            "diagram_type": "activity",
            "text": (
                "L'étudiant remplit son dossier d'inscription. La scolarité vérifie les pièces : "
                "si le dossier est complet, l'inscription est validée et la carte étudiant est émise ; "
                "sinon une notification de pièces manquantes est envoyée à l'étudiant."
            ),
        },
        {
            "id": "ex_commande",
            "title": "Cycle d'une commande (statuts)",
            "diagram_type": "state",
            "text": (
                "Une commande commence au statut Brouillon. Après validation elle passe En attente "
                "de paiement, puis Payée, Expédiée et enfin Livrée. Avant l'expédition, le client "
                "peut l'Annuler."
            ),
        },
        {
            "id": "ex_piege",
            "title": "Texte avec contradiction (à tester)",
            "diagram_type": "class",
            "text": (
                "Dans une boutique en ligne, une commande ne contient qu'un seul produit unique. "
                "Plus loin, le client veut appliquer une remise par ligne de commande et calculer "
                "le total des différents produits achetés dans une même commande."
            ),
        },
    ]


def create_app_handler(services: BackendServices):
    """Construit le gestionnaire HTTP thread-safe lié aux services métier."""

    class AppHandler(BaseHTTPRequestHandler):
        def log_message(self, format: str, *args: Any) -> None:
            status = args[1] if len(args) > 1 else ""
            if not self.path.startswith("/styles.css") and not self.path.startswith("/app.js"):
                print(f"[AGL] {self.command} {self.path} -> {status}")

        def _send_json(self, data: Any, status: int = HTTPStatus.OK) -> None:
            body = json.dumps(data, ensure_ascii=False).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(body)

        def _send_no_content(self) -> None:
            self.send_response(HTTPStatus.NO_CONTENT)
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

        def _read_json(self) -> dict[str, Any]:
            raw_len = self.headers.get("Content-Length", "0")
            try:
                length = int(raw_len)
            except ValueError as exc:
                raise ServiceError("En-tête Content-Length invalide.", 400) from exc
            if length == 0:
                return {}
            if length < 0 or length > MAX_BODY_BYTES:
                raise ServiceError("Corps de requête invalide ou trop volumineux.", 413)
            raw = self.rfile.read(length)
            try:
                parsed = json.loads(raw.decode("utf-8"))
            except (UnicodeDecodeError, json.JSONDecodeError) as exc:
                raise ServiceError("JSON invalide.", 400) from exc
            if not isinstance(parsed, dict):
                raise ServiceError("Un objet JSON est attendu.", 400)
            return parsed

        def _current_user(self) -> dict[str, Any]:
            token = extract_bearer_token(self.headers.get("Authorization"))
            payload = decode_jwt(token, services.settings.jwt_secret)
            user = services.db.get_user_by_id(str(payload["sub"]))
            if not user:
                raise AuthError("Compte introuvable ou supprimé.")
            if not user["is_active"]:
                raise ForbiddenError("Ce compte a été désactivé par l'administrateur.")
            return user

        def _serve_static(self, rel_path: str) -> None:
            if rel_path in ("", "/") or not rel_path.startswith("/api/"):
                candidate = WEB_DIR / "index.html" if rel_path in ("", "/") else (WEB_DIR / rel_path.lstrip("/")).resolve()
                if not str(candidate).startswith(str(WEB_DIR.resolve())):
                    self._send_json({"error": "Accès interdit."}, HTTPStatus.FORBIDDEN)
                    return
                if not candidate.is_file():
                    candidate = WEB_DIR / "index.html"
                mime, _ = mimetypes.guess_type(str(candidate))
                data = candidate.read_bytes()
                self.send_response(HTTPStatus.OK)
                ctype = mime or "application/octet-stream"
                if ctype.startswith("text/") or ctype == "application/javascript":
                    ctype += "; charset=utf-8"
                self.send_header("Content-Type", ctype)
                self.send_header("Content-Length", str(len(data)))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                self.wfile.write(data)
                return
            self._send_json({"error": "Route API introuvable."}, HTTPStatus.NOT_FOUND)

        def _handle_error(self, exc: Exception) -> None:
            if isinstance(exc, AuthError):
                self._send_json({"error": str(exc)}, HTTPStatus.UNAUTHORIZED)
            elif isinstance(exc, ForbiddenError):
                self._send_json({"error": str(exc)}, HTTPStatus.FORBIDDEN)
            elif isinstance(exc, ServiceError):
                body = {"error": str(exc), **exc.payload}
                self._send_json(body, exc.status_code)
            elif isinstance(exc, LLMProviderError):
                self._send_json({"error": f"Service d'IA indisponible : {exc}"}, HTTPStatus.BAD_GATEWAY)
            else:
                self._send_json({"error": f"Erreur interne : {exc}"}, HTTPStatus.INTERNAL_SERVER_ERROR)

        def do_GET(self) -> None:  # noqa: N802
            parsed = urlparse(self.path)
            path = parsed.path
            query = parse_qs(parsed.query)
            try:
                if path == "/api/v1/health":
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
                            "version": "1.0.0",
                            "available_providers": available,
                            "default_provider": "gemini" if "gemini" in available else "mock",
                        }
                    )
                    return

                if path == "/api/v1/examples":
                    self._send_json({"examples": _guided_examples()})
                    return

                if path == "/api/v1/auth/me":
                    user = self._current_user()
                    self._send_json(
                        {
                            "id": user["id"],
                            "first_name": user["first_name"],
                            "last_name": user["last_name"],
                            "email": user["email"],
                            "role": user["role"],
                            "is_active": bool(user["is_active"]),
                        }
                    )
                    return

                if path == "/api/v1/projects":
                    user = self._current_user()
                    self._send_json({"projects": services.list_projects(user)})
                    return

                if m := _RE_PROJECT_DIAGRAMS.match(path):
                    user = self._current_user()
                    self._send_json({"diagrams": services.list_project_diagrams(user, m.group(1))})
                    return

                if path == "/api/v1/diagrams/shared-with-me":
                    user = self._current_user()
                    self._send_json({"diagrams": services.list_shared_with_me(user)})
                    return

                if m := _RE_DIAGRAM.match(path):
                    user = self._current_user()
                    self._send_json(services.get_diagram_detail(user, m.group(1)))
                    return

                if m := _RE_DIAGRAM_VERSIONS.match(path):
                    user = self._current_user()
                    self._send_json({"versions": services.list_versions(user, m.group(1))})
                    return

                if m := _RE_DIAGRAM_SHARES.match(path):
                    user = self._current_user()
                    self._send_json({"shares": services.list_shares(user, m.group(1))})
                    return

                if m := _RE_DIAGRAM_EXPORT.match(path):
                    user = self._current_user()
                    fmt = (query.get("format") or ["plantuml"])[0].lower()
                    self._send_json(services.export_diagram(user, m.group(1), fmt))
                    return

                if path == "/api/v1/admin/users":
                    user = self._current_user()
                    self._send_json({"users": services.admin_list_users(user)})
                    return

                if path == "/api/v1/admin/ai-usage":
                    user = self._current_user()
                    self._send_json(services.admin_ai_usage(user))
                    return

                self._serve_static(path)
            except Exception as exc:
                self._handle_error(exc)

        def do_POST(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._read_json()

                if path == "/api/v1/auth/send-code":
                    res = services.request_email_code(str(body.get("email") or ""))
                    self._send_json(res)
                    return

                if path == "/api/v1/auth/register":
                    res = services.register(
                        str(body.get("first_name") or ""),
                        str(body.get("last_name") or ""),
                        str(body.get("email") or ""),
                        str(body.get("password") or ""),
                        verification_code=body.get("verification_code"),
                    )
                    self._send_json(res, HTTPStatus.CREATED)
                    return

                if path == "/api/v1/auth/login":
                    res = services.login(
                        str(body.get("email") or ""),
                        str(body.get("password") or ""),
                    )
                    self._send_json(res)
                    return

                user = self._current_user()

                if path == "/api/v1/projects":
                    proj = services.create_project(
                        user, str(body.get("name") or ""), str(body.get("description") or "")
                    )
                    self._send_json(proj, HTTPStatus.CREATED)
                    return

                if path == "/api/v1/ai/analyze":
                    res = services.analyze(
                        user,
                        str(body.get("text") or ""),
                        project_id=body.get("project_id"),
                        provider_choice=body.get("provider"),
                    )
                    self._send_json(res)
                    return

                if path == "/api/v1/ai/generate":
                    project_id = str(body.get("project_id") or "")
                    if not project_id:
                        raise ServiceError("Identifiant de projet requis.", 422)
                    res = services.generate_and_persist(
                        user,
                        project_id=project_id,
                        text=str(body.get("text") or ""),
                        diagram_type=str(body.get("diagram_type") or "auto"),
                        provider_choice=body.get("provider"),
                    )
                    self._send_json(res, HTTPStatus.CREATED)
                    return

                if path == "/api/v1/ai/validate":
                    res = validate_diagram(body.get("content_json") or body.get("diagram"))
                    self._send_json(res.to_dict())
                    return

                if m := _RE_DIAGRAM_AI_CORRECT.match(path):
                    res = services.chat_correct(
                        user,
                        m.group(1),
                        str(body.get("message") or ""),
                        provider_choice=body.get("provider"),
                    )
                    self._send_json(res)
                    return

                if m := _RE_DIAGRAM_AI_EXPLAIN.match(path):
                    res = services.explain_diagram(
                        user, m.group(1), focus=body.get("focus"), provider_choice=body.get("provider")
                    )
                    self._send_json(res)
                    return

                if m := _RE_DIAGRAM_AI_EVALUATE.match(path):
                    res = services.evaluate_diagram(
                        user, m.group(1), provider_choice=body.get("provider")
                    )
                    self._send_json(res)
                    return

                if m := _RE_DIAGRAM_RESTORE.match(path):
                    res = services.restore_version(user, m.group(1), int(m.group(2)))
                    self._send_json(res)
                    return

                if m := _RE_DIAGRAM_SHARES.match(path):
                    share = services.share_diagram(
                        user,
                        m.group(1),
                        str(body.get("recipient_email") or ""),
                        str(body.get("permission") or "read"),
                        can_export=bool(body.get("can_export", True)),
                    )
                    self._send_json(share, HTTPStatus.CREATED)
                    return

                self._send_json({"error": "Route API introuvable."}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._handle_error(exc)

        def do_PUT(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._read_json()
                user = self._current_user()
                if m := _RE_DIAGRAM.match(path):
                    content = body.get("content_json")
                    if not isinstance(content, dict):
                        raise ServiceError("Le champ content_json est obligatoire.", 422)
                    res = services.save_diagram_edit(
                        user,
                        m.group(1),
                        content,
                        title=body.get("title"),
                        summary=str(body.get("summary") or "Modification manuelle"),
                    )
                    self._send_json(res)
                    return
                self._send_json({"error": "Route API introuvable."}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._handle_error(exc)

        def do_PATCH(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                body = self._read_json()
                user = self._current_user()
                if m := _RE_PROJECT.match(path):
                    services._require_project_owner(user, m.group(1))
                    updated = services.db.update_project(
                        m.group(1), body.get("name"), body.get("description")
                    )
                    self._send_json(updated)
                    return
                if m := _RE_DIAGRAM.match(path):
                    updated = services.rename_diagram(user, m.group(1), str(body.get("title") or ""))
                    self._send_json(updated)
                    return
                if m := _RE_ADMIN_USER.match(path):
                    if "is_active" not in body:
                        raise ServiceError("Champ is_active requis.", 422)
                    updated = services.admin_set_user_active(user, m.group(1), bool(body["is_active"]))
                    self._send_json(updated)
                    return
                self._send_json({"error": "Route API introuvable."}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._handle_error(exc)

        def do_DELETE(self) -> None:  # noqa: N802
            path = urlparse(self.path).path
            try:
                user = self._current_user()
                if m := _RE_PROJECT.match(path):
                    services.delete_project(user, m.group(1))
                    self._send_no_content()
                    return
                if m := _RE_DIAGRAM.match(path):
                    services.delete_diagram(user, m.group(1))
                    self._send_no_content()
                    return
                if m := _RE_DIAGRAM_SHARE_DEL.match(path):
                    services.revoke_share(user, m.group(1), m.group(2))
                    self._send_no_content()
                    return
                self._send_json({"error": "Route API introuvable."}, HTTPStatus.NOT_FOUND)
            except Exception as exc:
                self._handle_error(exc)

    return AppHandler


def _create_database(settings):
    """Choisit PostgreSQL si DATABASE_URL est défini (Render), sinon SQLite local."""
    if settings.database_url.startswith(("postgres://", "postgresql://")):
        try:
            from backend.postgres_db import PostgresDatabase

            print("  Base de données : PostgreSQL (persistante)", flush=True)
            return PostgresDatabase(settings.database_url)
        except Exception as exc:
            print(f"  [ERREUR] Connexion PostgreSQL échouée : {exc}", flush=True)
            print(f"  [SECOURS] Bascule temporaire vers SQLite ({settings.db_path})", flush=True)
    print(f"  Base de données : SQLite locale ({settings.db_path})", flush=True)
    return Database(settings.db_path)


def main() -> int:
    print("  [BOOT] Démarrage de Modelia...", flush=True)
    settings = load_settings()
    db = _create_database(settings)
    services = BackendServices(db, settings)
    services.ensure_demo_admin("admin@agl-uml.local", "Admin@2026!")

    host = os.getenv("HOST") or ("0.0.0.0" if os.getenv("PORT") else "127.0.0.1")
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer((host, port), create_app_handler(services))
    print(f"\n  AGL UML Studio (Modelia) prêt sur : http://{host}:{port}", flush=True)
    print("  Compte admin démo : admin@agl-uml.local / Admin@2026!", flush=True)
    print("  Appuie sur Ctrl+C pour arrêter.\n", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nArrêt du serveur.")
    finally:
        server.server_close()
        db.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
