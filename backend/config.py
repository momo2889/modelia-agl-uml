"""Configuration centralisée du backend (charge .env sans dépendance externe)."""

from __future__ import annotations

import os
import secrets
from dataclasses import dataclass
from pathlib import Path

from prototypes.ai_gateway import load_dotenv

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data"
EXPORTS_DIR = DATA_DIR / "exports"


@dataclass(frozen=True)
class Settings:
    db_path: Path
    jwt_secret: str
    jwt_ttl_seconds: int
    ai_timeout_seconds: float
    exports_dir: Path
    database_url: str = ""


def load_settings() -> Settings:
    load_dotenv(ROOT_DIR / ".env")
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    EXPORTS_DIR.mkdir(parents=True, exist_ok=True)

    database_url = os.getenv("DATABASE_URL", "").strip()
    db_env = os.getenv("SQLITE_DB_PATH", "").strip()
    db_path = Path(db_env) if db_env else DATA_DIR / "agl_uml.db"

    secret = os.getenv("JWT_SECRET", "").strip()
    if not secret:
        # Clé aléatoire locale persistée uniquement dans data/.jwt_secret (ignoré par Git)
        secret_file = DATA_DIR / ".jwt_secret"
        if secret_file.is_file():
            secret = secret_file.read_text(encoding="utf-8").strip()
        else:
            secret = secrets.token_urlsafe(32)
            secret_file.write_text(secret, encoding="utf-8")

    return Settings(
        db_path=db_path,
        jwt_secret=secret,
        jwt_ttl_seconds=int(os.getenv("JWT_TTL_SECONDS", str(24 * 3600))),
        ai_timeout_seconds=float(os.getenv("AI_TIMEOUT_SECONDS", "15")),
        exports_dir=EXPORTS_DIR,
        database_url=database_url,
    )
