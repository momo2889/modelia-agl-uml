"""Couche métier (contrôleurs du modèle d'analyse UP p. 9) pour UC1 à UC16.

Applique strictement les règles de sécurité :
- Confidentialité : un administrateur NE PEUT PAS lire ou modifier le contenu des diagrammes.
- Partage : droit 'read' -> lecture/export seuls ; droit 'write' -> modification sans partage ni suppression.
- Validation : tout diagramme généré ou modifié passe par ValidateurUML (UC3).
"""

from __future__ import annotations

import hashlib
import hmac
import json
import re
import secrets
import time
from typing import Any

from backend.config import Settings
from backend.database import Database
from backend.java_exporter import generate_java_bundle, generate_java_files
from backend.mailer import send_verification_code_email
from backend.security import AuthError, ForbiddenError, create_jwt, hash_password, verify_password
from prototypes.ai_gateway import LLMProviderError, PasserelleIA, build_gateway_from_env
from prototypes.p1_text_to_diagram import generate_and_validate
from prototypes.p3_text_analysis import analyze_text
from prototypes.plantuml_exporter import to_plantuml
from prototypes.prompts import (
    build_correction_prompts,
    build_detect_type_prompts,
    build_evaluate_prompts,
    build_explain_prompts,
)
from prototypes.uml_schema import VALID_DIAGRAM_TYPES, diagram_from_dict
from prototypes.validator import validate_diagram


class ServiceError(ValueError):
    """Erreur métier avec code HTTP associé."""

    def __init__(self, message: str, status_code: int = 400, payload: dict[str, Any] | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


def _clean_json(raw: str) -> str:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned, flags=re.IGNORECASE)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    return cleaned.strip()


def _public_user(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": row["id"],
        "first_name": row["first_name"],
        "last_name": row["last_name"],
        "email": row["email"],
        "role": row["role"],
        "is_active": bool(row["is_active"]),
        "created_at": row["created_at"],
    }


class BackendServices:
    """Façade regroupant tous les contrôleurs métier du backend."""

    def __init__(self, db: Database, settings: Settings, gateway_override: PasserelleIA | None = None) -> None:
        self.db = db
        self.settings = settings
        self._gateway_override = gateway_override

    def _get_gateway(self, provider_choice: str | None = None) -> PasserelleIA:
        if self._gateway_override is not None:
            return self._gateway_override
        return build_gateway_from_env(provider_override=provider_choice)

    def _flush_ai_logs(self, user_id: str | None, gateway: PasserelleIA) -> None:
        for rec in gateway.usage_log:
            # Ne stocke aucune donnée métier ni contenu de diagramme (UC16)
            self.db.record_ai_call_log(
                user_id=user_id,
                provider=rec.provider,
                model=rec.model,
                operation=rec.operation,
                latency_ms=rec.latency_ms,
                success=rec.success,
                used_fallback=rec.used_fallback,
                estimated_cost=0.0,
                error_code="ERROR" if not rec.success else None,
            )
        gateway.usage_log.clear()

    # ---------- Contrôle d'accès ----------
    def _require_admin(self, user: dict[str, Any]) -> None:
        if user.get("role") != "admin":
            raise ForbiddenError("Accès réservé à l'administrateur.")

    def _check_diagram_access(
        self, user: dict[str, Any], diagram_id: str, required: str = "read"
    ) -> tuple[dict[str, Any], str, bool]:
        """Retourne (diagram, permission, can_export) ou lève 403/404.

        Règle stricte du rapport : l'administrateur n'a PAS accès au contenu des diagrammes.
        """
        if user.get("role") == "admin":
            raise ForbiddenError("Pour des raisons de confidentialité, un administrateur ne peut pas lire ni modifier le contenu des diagrammes.")
        diagram = self.db.get_diagram(diagram_id)
        if not diagram:
            raise ServiceError("Diagramme introuvable.", status_code=404)

        if diagram["owner_id"] == user["id"]:
            return diagram, "owner", True

        share = self.db.get_share_record(diagram_id, user["id"])
        if share is None:
            raise ForbiddenError("Vous n'avez pas accès à ce diagramme.")
        perm = share["permission"]
        can_export = bool(share["can_export"])
        if required == "owner":
            raise ForbiddenError("Seul le propriétaire du diagramme peut effectuer cette action.")
        if required == "write" and perm != "write":
            raise ForbiddenError("Ce diagramme est partagé en lecture seule.")
        if required == "export" and not can_export:
            raise ForbiddenError("Le propriétaire n'a pas autorisé l'export de ce diagramme.")
        return diagram, perm, can_export

    # ---------- Authentification & Vérification email OTP (UC11, UC12) ----------
    def _validate_email_format(self, email: str) -> str:
        clean = email.strip().lower()
        if not re.match(r"^[^@\s]+@[^@\s]+\.[a-z]{2,}$", clean):
            raise ServiceError("Adresse email invalide.", status_code=422)
        return clean

    def _hash_otp(self, email: str, code: str) -> str:
        return hashlib.sha256(f"{email}:{code}:{self.settings.jwt_secret}".encode("utf-8")).hexdigest()

    def request_email_code(self, email: str) -> dict[str, Any]:
        """Génère et envoie un code de vérification OTP à 6 chiffres (valable 10 min)."""
        clean_email = self._validate_email_format(email)
        if self.db.get_user_by_email(clean_email):
            raise ServiceError("Un compte existe déjà avec cette adresse email.", status_code=409)
        code = f"{secrets.randbelow(1_000_000):06d}"
        expires_at = int(time.time()) + 600
        self.db.save_email_otp(clean_email, self._hash_otp(clean_email, code), expires_at)
        send_res = send_verification_code_email(clean_email, code)
        if send_res.channel in ("resend", "smtp") and not send_res.delivered:
            raise ServiceError(send_res.message, status_code=502)
        payload: dict[str, Any] = {
            "email": clean_email,
            "channel": send_res.channel,
            "expires_in_seconds": 600,
            "message": send_res.message,
        }
        # En mode démo (aucun SMTP/Resend configuré), on renvoie le code pour test
        if send_res.channel == "demo":
            payload["demo_code"] = code
        return payload

    def register(
        self,
        first_name: str,
        last_name: str,
        email: str,
        password: str,
        verification_code: str | None = None,
    ) -> dict[str, Any]:
        if not first_name.strip() or not last_name.strip():
            raise ServiceError("Le nom et le prénom sont obligatoires.", status_code=422)
        clean_email = self._validate_email_format(email)
        if len(password) < 8:
            raise ServiceError("Le mot de passe doit contenir au moins 8 caractères.", status_code=422)
        if self.db.get_user_by_email(clean_email):
            raise ServiceError("Un compte existe déjà avec cette adresse email.", status_code=409)

        # Si un code OTP a été fourni (ou si un code a été demandé), on le vérifie strictement
        otp_rec = self.db.get_email_otp(clean_email)
        if verification_code is not None or otp_rec is not None:
            if not otp_rec:
                raise ServiceError("Demandez d'abord un code de vérification pour cet email.", status_code=422)
            if int(otp_rec["expires_at"]) < int(time.time()):
                self.db.delete_email_otp(clean_email)
                raise ServiceError("Code expiré. Veuillez demander un nouveau code.", status_code=422)
            if int(otp_rec["attempts"]) >= 5:
                self.db.delete_email_otp(clean_email)
                raise ServiceError("Trop de tentatives. Demandez un nouveau code.", status_code=429)
            provided = str(verification_code or "").strip()
            expected_hash = otp_rec["code_hash"]
            if not hmac.compare_digest(self._hash_otp(clean_email, provided), expected_hash):
                self.db.increment_otp_attempts(clean_email)
                raise ServiceError("Code de vérification incorrect.", status_code=422)
            self.db.delete_email_otp(clean_email)

        user = self.db.create_user(first_name, last_name, clean_email, hash_password(password), role="user")
        # Projet de bienvenue pour fluidifier la première utilisation
        self.db.create_project(user["id"], "Mon premier projet", "Projet initial créé automatiquement")
        token = create_jwt(user["id"], user["email"], user["role"], self.settings.jwt_secret, self.settings.jwt_ttl_seconds)
        return {"access_token": token, "token_type": "bearer", "user": _public_user(user)}

    def login(self, email: str, password: str) -> dict[str, Any]:
        user = self.db.get_user_by_email(email)
        if not user or not verify_password(password, user["password_hash"]):
            raise AuthError("Email ou mot de passe incorrect.")
        if not user["is_active"]:
            raise ForbiddenError("Ce compte a été désactivé par l'administrateur.")
        token = create_jwt(user["id"], user["email"], user["role"], self.settings.jwt_secret, self.settings.jwt_ttl_seconds)
        return {"access_token": token, "token_type": "bearer", "user": _public_user(user)}

    def ensure_demo_admin(self, email: str = "admin@agl-uml.local", password: str = "Admin@2026!") -> None:
        if not self.db.get_user_by_email(email):
            self.db.create_user("Admin", "AGL", email, hash_password(password), role="admin")

    # ---------- Projets (UC8) ----------
    def list_projects(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        if user.get("role") == "admin":
            raise ForbiddenError("Les projets utilisateurs ne sont pas visibles par l'administrateur.")
        return self.db.list_projects_by_owner(user["id"])

    def create_project(self, user: dict[str, Any], name: str, description: str = "") -> dict[str, Any]:
        if user.get("role") == "admin":
            raise ForbiddenError("Un compte administrateur ne crée pas de projets de modélisation.")
        if not name.strip():
            raise ServiceError("Le nom du projet est obligatoire.", status_code=422)
        return self.db.create_project(user["id"], name, description)

    def _require_project_owner(self, user: dict[str, Any], project_id: str) -> dict[str, Any]:
        if user.get("role") == "admin":
            raise ForbiddenError("Accès confidentiel refusé à l'administrateur.")
        proj = self.db.get_project(project_id)
        if not proj:
            raise ServiceError("Projet introuvable.", status_code=404)
        if proj["owner_id"] != user["id"]:
            raise ForbiddenError("Vous n'êtes pas propriétaire de ce projet.")
        return proj

    def delete_project(self, user: dict[str, Any], project_id: str) -> None:
        self._require_project_owner(user, project_id)
        self.db.delete_project(project_id)

    def list_project_diagrams(self, user: dict[str, Any], project_id: str) -> list[dict[str, Any]]:
        self._require_project_owner(user, project_id)
        return self.db.list_diagrams_by_project(project_id)

    # ---------- Diagrammes & Versions (UC5, UC8) ----------
    def get_diagram_detail(self, user: dict[str, Any], diagram_id: str) -> dict[str, Any]:
        diagram, perm, can_export = self._check_diagram_access(user, diagram_id, required="read")
        val = validate_diagram(diagram["content_json"])
        puml = to_plantuml(diagram_from_dict(diagram["content_json"])) if val.is_valid else ""
        return {**diagram, "permission": perm, "can_export": can_export, "validation": val.to_dict(), "plantuml": puml}

    def save_diagram_edit(
        self, user: dict[str, Any], diagram_id: str, content_json: dict[str, Any], title: str | None = None, summary: str = "Édition manuelle (UC5)"
    ) -> dict[str, Any]:
        _, perm, can_export = self._check_diagram_access(user, diagram_id, required="write")
        val = validate_diagram(content_json)
        if not val.is_valid:
            raise ServiceError(
                "Le diagramme modifié contient des erreurs UML bloquantes.",
                status_code=422,
                payload={"validation": val.to_dict()},
            )
        updated = self.db.save_diagram_version(diagram_id, content_json, user["id"], "manual_edit", summary, title=title)
        puml = to_plantuml(diagram_from_dict(content_json))
        return {**updated, "permission": perm, "can_export": can_export, "validation": val.to_dict(), "plantuml": puml}

    def rename_diagram(self, user: dict[str, Any], diagram_id: str, title: str) -> dict[str, Any]:
        self._check_diagram_access(user, diagram_id, required="owner")
        if not title or not title.strip():
            raise ServiceError("Le titre du diagramme ne peut pas être vide.", status_code=422)
        updated = self.db.rename_diagram(diagram_id, title.strip())
        if not updated:
            raise ServiceError("Diagramme introuvable.", status_code=404)
        return updated

    def delete_diagram(self, user: dict[str, Any], diagram_id: str) -> None:
        self._check_diagram_access(user, diagram_id, required="owner")
        self.db.delete_diagram(diagram_id)

    def list_versions(self, user: dict[str, Any], diagram_id: str) -> list[dict[str, Any]]:
        self._check_diagram_access(user, diagram_id, required="read")
        return self.db.list_versions(diagram_id)

    def restore_version(self, user: dict[str, Any], diagram_id: str, version_number: int) -> dict[str, Any]:
        _, perm, can_export = self._check_diagram_access(user, diagram_id, required="write")
        snap = self.db.get_version(diagram_id, version_number)
        if not snap:
            raise ServiceError(f"Version v{version_number} introuvable.", status_code=404)
        updated = self.db.save_diagram_version(
            diagram_id,
            snap["content_json"],
            user["id"],
            "restore",
            f"Restauration de la version v{version_number}",
        )
        val = validate_diagram(updated["content_json"])
        puml = to_plantuml(diagram_from_dict(updated["content_json"])) if val.is_valid else ""
        return {**updated, "permission": perm, "can_export": can_export, "validation": val.to_dict(), "plantuml": puml}

    # ---------- Assistant IA (UC1, UC2, UC3, UC4, UC6, UC7) ----------
    def analyze(self, user: dict[str, Any], text: str, project_id: str | None = None, provider_choice: str | None = None) -> dict[str, Any]:
        if not text.strip():
            raise ServiceError("Le texte à analyser est vide.", status_code=422)
        gw = self._get_gateway(provider_choice)
        try:
            outcome = analyze_text(text, gw)
        finally:
            self._flush_ai_logs(user["id"], gw)
        if not outcome.success:
            raise ServiceError(outcome.error_message or "Analyse impossible.", status_code=502)
        req_id = self.db.record_analysis(user["id"], text, outcome.coherent, outcome.incoherences, project_id=project_id)
        return {
            "request_id": req_id,
            "coherent": outcome.coherent,
            "incoherences": outcome.incoherences,
            "attempts": outcome.attempts,
            "provider": gw.primary.name,
            "model": gw.primary.model,
        }

    def detect_diagram_type(self, user_id: str | None, text: str, provider_choice: str | None = None) -> dict[str, Any]:
        """F3 / UC1 : propose automatiquement le type de diagramme UML le plus adapté."""
        gw = self._get_gateway(provider_choice)
        sys_p, usr_p = build_detect_type_prompts(text)
        try:
            raw = gw.complete(sys_p, usr_p, operation="uc1_detect_type")
            parsed = json.loads(_clean_json(raw))
            dtype = str(parsed.get("diagram_type") or "class")
            if dtype not in VALID_DIAGRAM_TYPES:
                dtype = "class"
            reason = str(parsed.get("reason") or "Type recommandé d'après le contexte de votre texte.")
            return {"diagram_type": dtype, "reason": reason, "auto_selected": True}
        except (LLMProviderError, json.JSONDecodeError, TypeError):
            return {
                "diagram_type": "class",
                "reason": "Modèle de classes choisi par défaut pour structurer votre besoin.",
                "auto_selected": True,
            }
        finally:
            self._flush_ai_logs(user_id, gw)

    def generate_and_persist(
        self,
        user: dict[str, Any],
        project_id: str,
        text: str,
        diagram_type: str = "auto",
        provider_choice: str | None = None,
    ) -> dict[str, Any]:
        self._require_project_owner(user, project_id)
        if not text.strip():
            raise ServiceError("La description est vide.", status_code=422)

        auto_reason: str | None = None
        if diagram_type == "auto":
            detected = self.detect_diagram_type(user["id"], text, provider_choice=provider_choice)
            diagram_type = detected["diagram_type"]
            auto_reason = detected["reason"]

        if diagram_type not in VALID_DIAGRAM_TYPES:
            raise ServiceError(f"Type de diagramme non supporté : {diagram_type}", status_code=422)
        gw = self._get_gateway(provider_choice)
        try:
            outcome = generate_and_validate(text, gw, diagram_type=diagram_type, max_retries=2)
        finally:
            self._flush_ai_logs(user["id"], gw)
        if not outcome.success or not outcome.diagram:
            raise ServiceError(
                outcome.error_message or "Génération invalide.",
                status_code=422,
                payload={"validation": outcome.validation.to_dict() if outcome.validation else None, "attempts": outcome.attempts},
            )
        saved = self.db.create_diagram(
            project_id=project_id,
            title=outcome.diagram.get("title", "Diagramme UML"),
            diagram_type=diagram_type,
            content_json=outcome.diagram,
            created_by=user["id"],
            source="ai_generate",
            change_summary=f"Génération IA ({gw.primary.name})",
        )
        return {
            **saved,
            "plantuml": outcome.plantuml,
            "validation": outcome.validation.to_dict() if outcome.validation else None,
            "attempts": outcome.attempts,
            "provider": gw.primary.name,
            "model": gw.primary.model,
            "auto_selected": auto_reason is not None,
            "selection_reason": auto_reason,
        }

    def chat_correct(
        self, user: dict[str, Any], diagram_id: str, message: str, provider_choice: str | None = None
    ) -> dict[str, Any]:
        diagram, perm, can_export = self._check_diagram_access(user, diagram_id, required="write")
        if not message.strip():
            raise ServiceError("Le message de correction est vide.", status_code=422)
        gw = self._get_gateway(provider_choice)
        sys_p, usr_p = build_correction_prompts(diagram["content_json"], message)
        try:
            raw = gw.complete(sys_p, usr_p, operation="uc4_chat_correct")
        except LLMProviderError as exc:
            raise ServiceError(f"Service d'IA indisponible : {exc}", status_code=502) from exc
        finally:
            self._flush_ai_logs(user["id"], gw)

        try:
            parsed = json.loads(_clean_json(raw))
        except json.JSONDecodeError as exc:
            raise ServiceError(f"Réponse IA non-JSON : {exc.msg}", status_code=502) from exc

        if parsed.get("status") == "clarification":
            return {"status": "clarification", "question": parsed.get("question", "Peux-tu préciser ta demande ?")}

        new_content = parsed.get("diagram", parsed)
        val = validate_diagram(new_content)
        if not val.is_valid:
            return {
                "status": "invalid",
                "error": "La modification rendrait le diagramme invalide ; la version précédente est conservée.",
                "validation": val.to_dict(),
            }
        updated = self.db.save_diagram_version(diagram_id, new_content, user["id"], "ai_chat", f"Dialogue IA : {message[:80]}")
        puml = to_plantuml(diagram_from_dict(new_content))
        return {"status": "ok", "diagram": updated, "plantuml": puml, "validation": val.to_dict()}

    def explain_diagram(
        self, user: dict[str, Any], diagram_id: str, focus: str | None = None, provider_choice: str | None = None
    ) -> dict[str, Any]:
        """UC6 : Faire expliquer un modèle par l'IA."""
        diagram, _, _ = self._check_diagram_access(user, diagram_id, required="read")
        gw = self._get_gateway(provider_choice)
        sys_p, usr_p = build_explain_prompts(diagram["content_json"], focus=focus)
        try:
            explanation = gw.complete(sys_p, usr_p, operation="uc6_explain")
        except LLMProviderError as exc:
            raise ServiceError(f"Service d'IA indisponible : {exc}", status_code=502) from exc
        finally:
            self._flush_ai_logs(user["id"], gw)
        return {"explanation": explanation, "provider": gw.primary.name, "model": gw.primary.model}

    def evaluate_diagram(
        self, user: dict[str, Any], diagram_id: str, reference_diagram: dict[str, Any] | None = None, provider_choice: str | None = None
    ) -> dict[str, Any]:
        """UC7 : Évaluer un diagramme ou le comparer à un modèle de référence."""
        diagram, _, _ = self._check_diagram_access(user, diagram_id, required="read")
        gw = self._get_gateway(provider_choice)
        sys_p, usr_p = build_evaluate_prompts(diagram["content_json"], reference_diagram=reference_diagram)
        try:
            raw = gw.complete(sys_p, usr_p, operation="uc7_evaluate")
        except LLMProviderError as exc:
            raise ServiceError(f"Service d'IA indisponible : {exc}", status_code=502) from exc
        finally:
            self._flush_ai_logs(user["id"], gw)
        try:
            parsed = json.loads(_clean_json(raw))
        except json.JSONDecodeError:
            parsed = {"score": None, "summary": raw, "errors": [], "advice": []}
        saved = self.db.save_evaluation(
            diagram_id=diagram_id,
            requested_by=user["id"],
            score=parsed.get("score"),
            errors=parsed.get("errors", []),
            advice=parsed.get("advice", []),
        )
        return {**saved, "summary": parsed.get("summary", ""), "provider": gw.primary.name}

    # ---------- Partage (UC9) ----------
    def share_diagram(
        self,
        user: dict[str, Any],
        diagram_id: str,
        recipient_email: str,
        permission: str,
        can_export: bool = True,
    ) -> dict[str, Any]:
        self._check_diagram_access(user, diagram_id, required="owner")
        if permission not in ("read", "write"):
            raise ServiceError("La permission doit être 'read' ou 'write'.", status_code=422)
        recipient = self.db.get_user_by_email(recipient_email)
        if not recipient:
            raise ServiceError("Aucun utilisateur trouvé avec cet email.", status_code=404)
        if recipient["id"] == user["id"]:
            raise ServiceError("Impossible de partager un diagramme avec soi-même.", status_code=400)
        return self.db.upsert_share(diagram_id, recipient["id"], user["id"], permission, can_export=can_export)

    def list_shares(self, user: dict[str, Any], diagram_id: str) -> list[dict[str, Any]]:
        self._check_diagram_access(user, diagram_id, required="owner")
        return self.db.list_shares_for_diagram(diagram_id)

    def revoke_share(self, user: dict[str, Any], diagram_id: str, share_id: str) -> None:
        self._check_diagram_access(user, diagram_id, required="owner")
        if not self.db.delete_share(diagram_id, share_id):
            raise ServiceError("Partage introuvable.", status_code=404)

    def list_shared_with_me(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        if user.get("role") == "admin":
            raise ForbiddenError("Accès confidentiel refusé à l'administrateur.")
        return self.db.list_shared_with_user(user["id"])

    # ---------- Exports & Code Java (UC10, UC14) ----------
    def export_diagram(self, user: dict[str, Any], diagram_id: str, fmt: str) -> dict[str, Any]:
        diagram, _, _ = self._check_diagram_access(user, diagram_id, required="export")
        uml = diagram_from_dict(diagram["content_json"])
        if fmt == "plantuml":
            content = to_plantuml(uml)
            self.db.record_export(diagram_id, diagram["current_version"], user["id"], "plantuml")
            return {"format": "plantuml", "filename": f"{uml.title}.puml", "content": content}
        if fmt == "java":
            bundle = generate_java_bundle(uml)
            files = generate_java_files(uml)
            self.db.record_export(diagram_id, diagram["current_version"], user["id"], "java")
            return {"format": "java", "filename": f"{uml.title}.java", "content": bundle, "files": files}
        if fmt == "json":
            content = json.dumps(diagram["content_json"], ensure_ascii=False, indent=2)
            self.db.record_export(diagram_id, diagram["current_version"], user["id"], "json")
            return {"format": "json", "filename": f"{uml.title}.json", "content": content}
        raise ServiceError(f"Format non supporté côté serveur : {fmt}.", status_code=400)

    # ---------- Administration (UC15, UC16) ----------
    def admin_list_users(self, user: dict[str, Any]) -> list[dict[str, Any]]:
        self._require_admin(user)
        return self.db.list_users_admin()

    def admin_set_user_active(self, user: dict[str, Any], target_user_id: str, is_active: bool) -> dict[str, Any]:
        self._require_admin(user)
        if target_user_id == user["id"] and not is_active:
            raise ServiceError("Un administrateur ne peut pas désactiver son propre compte.", status_code=400)
        updated = self.db.set_user_active(target_user_id, is_active)
        if not updated:
            raise ServiceError("Utilisateur introuvable.", status_code=404)
        return _public_user(updated)

    def admin_ai_usage(self, user: dict[str, Any]) -> dict[str, Any]:
        self._require_admin(user)
        return self.db.get_ai_usage_stats()
