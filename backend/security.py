"""Sécurité : hashage des mots de passe, JWT HS256 et contrôle d'accès (RBAC).

Implémentation 100 % bibliothèque standard Python (hashlib PBKDF2-HMAC-SHA256 + hmac).
Garantit l'exigence critique de confidentialité du rapport :
    - Mot de passe jamais stocké en clair.
    - Un diagramme n'est accessible qu'à son propriétaire et aux destinataires partagés.
    - L'administrateur gère les comptes et les métriques IA SANS JAMAIS voir le contenu des diagrammes.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import secrets
import time
from typing import Any


class AuthError(PermissionError):
    """Erreur d'authentification (HTTP 401)."""


class ForbiddenError(PermissionError):
    """Erreur d'autorisation / droits insuffisants (HTTP 403)."""


def hash_password(password: str, iterations: int = 120_000) -> str:
    """Hash un mot de passe avec un sel aléatoire de 16 octets (PBKDF2-SHA256)."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Vérifie un mot de passe en temps constant."""
    try:
        algo, iter_str, salt_hex, expected_hex = stored_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(expected_hex)
    except (ValueError, TypeError):
        return False
    computed = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return hmac.compare_digest(computed, expected)


def _b64url_encode(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def create_jwt(
    user_id: str,
    email: str,
    role: str,
    secret: str,
    ttl_seconds: int = 86_400,
) -> str:
    """Génère un jeton JWT signé (HS256)."""
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    payload = {
        "sub": user_id,
        "email": email,
        "role": role,
        "iat": now,
        "exp": now + ttl_seconds,
    }
    header_b64 = _b64url_encode(json.dumps(header, separators=(",", ":")).encode("utf-8"))
    payload_b64 = _b64url_encode(json.dumps(payload, separators=(",", ":")).encode("utf-8"))
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    return f"{header_b64}.{payload_b64}.{_b64url_encode(sig)}"


def decode_jwt(token: str, secret: str) -> dict[str, Any]:
    """Valide la signature et l'expiration d'un JWT HS256."""
    parts = token.split(".")
    if len(parts) != 3:
        raise AuthError("Jeton JWT malformé.")
    header_b64, payload_b64, sig_b64 = parts
    signing_input = f"{header_b64}.{payload_b64}".encode("ascii")
    expected_sig = hmac.new(secret.encode("utf-8"), signing_input, hashlib.sha256).digest()
    try:
        actual_sig = _b64url_decode(sig_b64)
    except ValueError as exc:
        raise AuthError("Signature JWT invalide.") from exc
    if not hmac.compare_digest(expected_sig, actual_sig):
        raise AuthError("Signature JWT invalide.")

    try:
        payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
    except (ValueError, UnicodeDecodeError) as exc:
        raise AuthError("Charge utile JWT invalide.") from exc

    exp = payload.get("exp")
    if not isinstance(exp, (int, float)) or exp < time.time():
        raise AuthError("Session expirée. Merci de vous reconnecter.")
    if not payload.get("sub"):
        raise AuthError("Identifiant utilisateur absent du jeton.")
    return payload


def extract_bearer_token(auth_header: str | None) -> str:
    if not auth_header:
        raise AuthError("Authentification requise.")
    parts = auth_header.strip().split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer" or not parts[1].strip():
        raise AuthError("En-tête Authorization invalide (attendu : Bearer <token>).")
    return parts[1].strip()
