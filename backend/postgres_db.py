"""Couche d'accès aux données PostgreSQL (pour déploiement Render / production).

Implémente exactement la même interface que `backend/database.py` (SQLite),
en utilisant `psycopg2` (installé via `backend/requirements.txt` sur Render).
S'active automatiquement dès que la variable d'environnement `DATABASE_URL`
commence par `postgres://` ou `postgresql://`.
"""

from __future__ import annotations

import json
import threading
import uuid
from contextlib import contextmanager
from typing import Any, Iterator

try:
    import psycopg2
    import psycopg2.extras
except ImportError as exc:  # pragma: no cover - utilisé uniquement en mode Postgres
    raise RuntimeError(
        "Le paquet 'psycopg2-binary' est requis pour PostgreSQL. "
        "Installez-le avec : pip install -r backend/requirements.txt"
    ) from exc


def _new_id() -> str:
    return str(uuid.uuid4())


PG_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS users (
    id              TEXT PRIMARY KEY,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    email_verified  BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS email_verifications (
    email           TEXT PRIMARY KEY,
    code_hash       TEXT NOT NULL,
    expires_at      BIGINT NOT NULL,
    attempts        INTEGER NOT NULL DEFAULT 0,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS projects (
    id              TEXT PRIMARY KEY,
    owner_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id);

CREATE TABLE IF NOT EXISTS diagrams (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    type            TEXT NOT NULL DEFAULT 'class' CHECK (type IN ('class', 'use_case', 'sequence', 'activity', 'state')),
    content_json    JSONB NOT NULL,
    current_version INTEGER NOT NULL DEFAULT 1 CHECK (current_version >= 1),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX IF NOT EXISTS idx_diagrams_project ON diagrams(project_id);

CREATE TABLE IF NOT EXISTS diagram_versions (
    id              TEXT PRIMARY KEY,
    diagram_id      TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL CHECK (version_number >= 1),
    content_json    JSONB NOT NULL,
    source          TEXT NOT NULL CHECK (source IN ('ai_generate', 'ai_chat', 'manual_edit', 'restore')),
    change_summary  TEXT NOT NULL DEFAULT '',
    created_by      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (diagram_id, version_number)
);
CREATE INDEX IF NOT EXISTS idx_versions_diagram ON diagram_versions(diagram_id, version_number DESC);

CREATE TABLE IF NOT EXISTS ai_requests (
    id              TEXT PRIMARY KEY,
    user_id         TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_id      TEXT REFERENCES projects(id) ON DELETE SET NULL,
    diagram_id      TEXT REFERENCES diagrams(id) ON DELETE SET NULL,
    input_text      TEXT NOT NULL,
    requested_type  TEXT,
    is_coherent     BOOLEAN,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS inconsistencies (
    id              TEXT PRIMARY KEY,
    request_id      TEXT NOT NULL REFERENCES ai_requests(id) ON DELETE CASCADE,
    type            TEXT NOT NULL,
    severity        TEXT NOT NULL,
    excerpt         TEXT NOT NULL DEFAULT '',
    description     TEXT NOT NULL,
    suggestion      TEXT NOT NULL DEFAULT '',
    ignored_by_user BOOLEAN NOT NULL DEFAULT FALSE
);

CREATE TABLE IF NOT EXISTS generations (
    id              TEXT PRIMARY KEY,
    request_id      TEXT NOT NULL REFERENCES ai_requests(id) ON DELETE CASCADE,
    diagram_id      TEXT REFERENCES diagrams(id) ON DELETE SET NULL,
    version_number  INTEGER,
    attempts        INTEGER NOT NULL DEFAULT 1,
    succeeded       BOOLEAN NOT NULL,
    error_message   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS shares (
    id              TEXT PRIMARY KEY,
    diagram_id      TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    recipient_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    granted_by      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permission      TEXT NOT NULL DEFAULT 'read' CHECK (permission IN ('read', 'write')),
    can_export      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (diagram_id, recipient_id)
);
CREATE INDEX IF NOT EXISTS idx_shares_recipient ON shares(recipient_id);

CREATE TABLE IF NOT EXISTS reference_models (
    id              TEXT PRIMARY KEY,
    owner_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    type            TEXT NOT NULL DEFAULT 'class',
    content_json    JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS evaluations (
    id                  TEXT PRIMARY KEY,
    diagram_id          TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    reference_model_id  TEXT REFERENCES reference_models(id) ON DELETE SET NULL,
    requested_by        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    score               DOUBLE PRECISION,
    errors_json         JSONB NOT NULL DEFAULT '[]'::jsonb,
    advice_json         JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS exports (
    id              TEXT PRIMARY KEY,
    diagram_id      TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL,
    requested_by    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    format          TEXT NOT NULL CHECK (format IN ('png', 'svg', 'pdf', 'plantuml', 'java', 'json')),
    file_path       TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS ai_call_logs (
    id              TEXT PRIMARY KEY,
    user_id         TEXT REFERENCES users(id) ON DELETE SET NULL,
    provider        TEXT NOT NULL,
    model           TEXT NOT NULL,
    operation       TEXT NOT NULL,
    latency_ms      INTEGER NOT NULL,
    success         BOOLEAN NOT NULL,
    used_fallback   BOOLEAN NOT NULL DEFAULT FALSE,
    estimated_cost  DOUBLE PRECISION NOT NULL DEFAULT 0,
    error_code      TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
"""


def _serialize_row(row: Any) -> dict[str, Any]:
    """Convertit les dates Postgres en chaînes ISO JSON-sérialisables."""
    d = dict(row)
    for k, v in list(d.items()):
        if hasattr(v, "isoformat"):
            d[k] = v.isoformat()
    return d


class PostgresDatabase:
    """Gestionnaire thread-safe de la base PostgreSQL (Render / Production)."""

    def __init__(self, database_url: str) -> None:
        # Render fournit parfois le préfixe historique postgres://
        if database_url.startswith("postgres://"):
            database_url = "postgresql://" + database_url[len("postgres://") :]
        self.database_url = database_url
        self._lock = threading.Lock()
        print("  [DB] Connexion PostgreSQL (timeout 10 s)...", flush=True)
        self._conn = psycopg2.connect(
            self.database_url,
            cursor_factory=psycopg2.extras.RealDictCursor,
            connect_timeout=10,
        )
        print("  [DB] Connexion PostgreSQL établie, vérification du schéma...", flush=True)
        self._init_schema()
        print("  [DB] Schéma PostgreSQL prêt.", flush=True)

    def _ensure_conn(self) -> None:
        if self._conn.closed:
            self._conn = psycopg2.connect(
                self.database_url,
                cursor_factory=psycopg2.extras.RealDictCursor,
                connect_timeout=10,
            )

    def _init_schema(self) -> None:
        with self._lock:
            self._ensure_conn()
            with self._conn.cursor() as cur:
                # Exécute chaque instruction DDL séparément pour un diagnostic précis
                for stmt in PG_SCHEMA_SQL.split(";"):
                    clean = stmt.strip()
                    if clean:
                        cur.execute(clean)
                cur.execute("ALTER TABLE shares ADD COLUMN IF NOT EXISTS can_export BOOLEAN NOT NULL DEFAULT TRUE")
                cur.execute("ALTER TABLE users ADD COLUMN IF NOT EXISTS email_verified BOOLEAN NOT NULL DEFAULT TRUE")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            if not self._conn.closed:
                self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[Any]:
        with self._lock:
            self._ensure_conn()
            try:
                with self._conn.cursor() as cur:
                    yield cur
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    def _fetchone(self, sql: str, params: tuple[Any, ...] = ()) -> dict[str, Any] | None:
        with self._lock:
            self._ensure_conn()
            with self._conn.cursor() as cur:
                cur.execute(sql, params)
                row = cur.fetchone()
        return _serialize_row(row) if row else None

    def _fetchall(self, sql: str, params: tuple[Any, ...] = ()) -> list[dict[str, Any]]:
        with self._lock:
            self._ensure_conn()
            with self._conn.cursor() as cur:
                cur.execute(sql, params)
                rows = cur.fetchall()
        return [_serialize_row(r) for r in rows]

    # -------- Email OTP Verification --------
    def save_email_otp(self, email: str, code_hash: str, expires_at: int) -> None:
        with self.tx() as cur:
            cur.execute(
                """INSERT INTO email_verifications (email, code_hash, expires_at, attempts, created_at)
                   VALUES (%s, %s, %s, 0, NOW())
                   ON CONFLICT (email) DO UPDATE SET code_hash=EXCLUDED.code_hash,
                   expires_at=EXCLUDED.expires_at, attempts=0, created_at=NOW()""",
                (email.strip().lower(), code_hash, int(expires_at)),
            )

    def get_email_otp(self, email: str) -> dict[str, Any] | None:
        return self._fetchone("SELECT * FROM email_verifications WHERE LOWER(email) = %s", (email.strip().lower(),))

    def increment_otp_attempts(self, email: str) -> None:
        with self.tx() as cur:
            cur.execute("UPDATE email_verifications SET attempts = attempts + 1 WHERE LOWER(email) = %s", (email.strip().lower(),))

    def delete_email_otp(self, email: str) -> None:
        with self.tx() as cur:
            cur.execute("DELETE FROM email_verifications WHERE LOWER(email) = %s", (email.strip().lower(),))

    # -------- Users --------
    def create_user(
        self, first_name: str, last_name: str, email: str, password_hash: str, role: str = "user"
    ) -> dict[str, Any]:
        uid = _new_id()
        with self.tx() as cur:
            cur.execute(
                """INSERT INTO users (id, first_name, last_name, email, password_hash, role, is_active)
                   VALUES (%s, %s, %s, %s, %s, %s, TRUE)""",
                (uid, first_name.strip(), last_name.strip(), email.strip().lower(), password_hash, role),
            )
        return self.get_user_by_id(uid) or {}

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        return self._fetchone("SELECT * FROM users WHERE LOWER(email) = %s", (email.strip().lower(),))

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        return self._fetchone("SELECT * FROM users WHERE id = %s", (user_id,))

    def list_users_admin(self) -> list[dict[str, Any]]:
        return self._fetchall(
            """SELECT u.id, u.first_name, u.last_name, u.email, u.role, u.is_active, u.created_at,
                      (SELECT COUNT(*) FROM projects p WHERE p.owner_id = u.id) AS project_count,
                      (SELECT COUNT(*) FROM ai_call_logs l WHERE l.user_id = u.id) AS ai_calls_count
               FROM users u ORDER BY u.created_at DESC"""
        )

    def set_user_active(self, user_id: str, is_active: bool) -> dict[str, Any] | None:
        with self.tx() as cur:
            cur.execute(
                "UPDATE users SET is_active = %s, updated_at = NOW() WHERE id = %s",
                (bool(is_active), user_id),
            )
        return self.get_user_by_id(user_id)

    # -------- Projects --------
    def create_project(self, owner_id: str, name: str, description: str = "") -> dict[str, Any]:
        pid = _new_id()
        with self.tx() as cur:
            cur.execute(
                "INSERT INTO projects (id, owner_id, name, description) VALUES (%s, %s, %s, %s)",
                (pid, owner_id, name.strip(), description.strip()),
            )
        return self.get_project(pid) or {}

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        return self._fetchone("SELECT * FROM projects WHERE id = %s", (project_id,))

    def list_projects_by_owner(self, owner_id: str) -> list[dict[str, Any]]:
        return self._fetchall(
            """SELECT p.*, (SELECT COUNT(*) FROM diagrams d WHERE d.project_id = p.id) AS diagram_count
               FROM projects p WHERE p.owner_id = %s ORDER BY p.updated_at DESC""",
            (owner_id,),
        )

    def update_project(self, project_id: str, name: str | None, description: str | None) -> dict[str, Any] | None:
        cur_p = self.get_project(project_id)
        if not cur_p:
            return None
        with self.tx() as cur:
            cur.execute(
                "UPDATE projects SET name = %s, description = %s, updated_at = NOW() WHERE id = %s",
                (
                    name.strip() if name is not None else cur_p["name"],
                    description.strip() if description is not None else cur_p["description"],
                    project_id,
                ),
            )
        return self.get_project(project_id)

    def delete_project(self, project_id: str) -> bool:
        with self.tx() as cur:
            cur.execute("DELETE FROM projects WHERE id = %s", (project_id,))
            return cur.rowcount > 0

    # -------- Diagrams & Versions --------
    def create_diagram(
        self,
        project_id: str,
        title: str,
        diagram_type: str,
        content_json: dict[str, Any],
        created_by: str,
        source: str = "ai_generate",
        change_summary: str = "Création initiale",
    ) -> dict[str, Any]:
        did = _new_id()
        serialized = json.dumps(content_json, ensure_ascii=False)
        with self.tx() as cur:
            cur.execute(
                """INSERT INTO diagrams (id, project_id, title, type, content_json, current_version)
                   VALUES (%s, %s, %s, %s, %s::jsonb, 1)""",
                (did, project_id, title.strip(), diagram_type, serialized),
            )
            cur.execute(
                """INSERT INTO diagram_versions (id, diagram_id, version_number, content_json, source, change_summary, created_by)
                   VALUES (%s, %s, 1, %s::jsonb, %s, %s, %s)""",
                (_new_id(), did, serialized, source, change_summary, created_by),
            )
            cur.execute("UPDATE projects SET updated_at = NOW() WHERE id = %s", (project_id,))
        return self.get_diagram(did) or {}

    def get_diagram(self, diagram_id: str) -> dict[str, Any] | None:
        item = self._fetchone(
            """SELECT d.*, p.owner_id, p.name AS project_name
               FROM diagrams d JOIN projects p ON p.id = d.project_id
               WHERE d.id = %s""",
            (diagram_id,),
        )
        if item and isinstance(item.get("content_json"), str):
            item["content_json"] = json.loads(item["content_json"])
        return item

    def list_diagrams_by_project(self, project_id: str) -> list[dict[str, Any]]:
        return self._fetchall(
            """SELECT id, project_id, title, type, current_version, created_at, updated_at
               FROM diagrams WHERE project_id = %s ORDER BY updated_at DESC""",
            (project_id,),
        )

    def save_diagram_version(
        self,
        diagram_id: str,
        content_json: dict[str, Any],
        created_by: str,
        source: str,
        change_summary: str,
        title: str | None = None,
    ) -> dict[str, Any] | None:
        existing = self.get_diagram(diagram_id)
        if not existing:
            return None
        new_version = int(existing["current_version"]) + 1
        new_title = title.strip() if title else existing["title"]
        serialized = json.dumps(content_json, ensure_ascii=False)
        with self.tx() as cur:
            cur.execute(
                """UPDATE diagrams SET title = %s, content_json = %s::jsonb, current_version = %s, updated_at = NOW()
                   WHERE id = %s""",
                (new_title, serialized, new_version, diagram_id),
            )
            cur.execute(
                """INSERT INTO diagram_versions (id, diagram_id, version_number, content_json, source, change_summary, created_by)
                   VALUES (%s, %s, %s, %s::jsonb, %s, %s, %s)""",
                (_new_id(), diagram_id, new_version, serialized, source, change_summary, created_by),
            )
            cur.execute("UPDATE projects SET updated_at = NOW() WHERE id = %s", (existing["project_id"],))
        return self.get_diagram(diagram_id)

    def rename_diagram(self, diagram_id: str, title: str) -> dict[str, Any] | None:
        with self.tx() as cur:
            cur.execute(
                "UPDATE diagrams SET title = %s, updated_at = NOW() WHERE id = %s",
                (title.strip(), diagram_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_diagram(diagram_id)

    def delete_diagram(self, diagram_id: str) -> bool:
        with self.tx() as cur:
            cur.execute("DELETE FROM diagrams WHERE id = %s", (diagram_id,))
            return cur.rowcount > 0

    def list_versions(self, diagram_id: str) -> list[dict[str, Any]]:
        return self._fetchall(
            """SELECT v.id, v.version_number, v.source, v.change_summary, v.created_at,
                      u.first_name || ' ' || u.last_name AS author_name
               FROM diagram_versions v JOIN users u ON u.id = v.created_by
               WHERE v.diagram_id = %s ORDER BY v.version_number DESC""",
            (diagram_id,),
        )

    def get_version(self, diagram_id: str, version_number: int) -> dict[str, Any] | None:
        item = self._fetchone(
            "SELECT * FROM diagram_versions WHERE diagram_id = %s AND version_number = %s",
            (diagram_id, version_number),
        )
        if item and isinstance(item.get("content_json"), str):
            item["content_json"] = json.loads(item["content_json"])
        return item

    # -------- Shares (UC9) --------
    def upsert_share(
        self,
        diagram_id: str,
        recipient_id: str,
        granted_by: str,
        permission: str,
        can_export: bool = True,
    ) -> dict[str, Any]:
        with self.tx() as cur:
            cur.execute(
                "SELECT id FROM shares WHERE diagram_id = %s AND recipient_id = %s",
                (diagram_id, recipient_id),
            )
            existing = cur.fetchone()
            if existing:
                share_id = existing["id"]
                cur.execute(
                    "UPDATE shares SET permission = %s, can_export = %s, updated_at = NOW() WHERE id = %s",
                    (permission, bool(can_export), share_id),
                )
            else:
                share_id = _new_id()
                cur.execute(
                    """INSERT INTO shares (id, diagram_id, recipient_id, granted_by, permission, can_export)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (share_id, diagram_id, recipient_id, granted_by, permission, bool(can_export)),
                )
        row = self._fetchone(
            """SELECT s.*, u.email AS recipient_email, u.first_name || ' ' || u.last_name AS recipient_name
               FROM shares s JOIN users u ON u.id = s.recipient_id WHERE s.id = %s""",
            (share_id,),
        )
        return row or {}

    def get_share_record(self, diagram_id: str, user_id: str) -> dict[str, Any] | None:
        row = self._fetchone(
            "SELECT permission, can_export FROM shares WHERE diagram_id = %s AND recipient_id = %s",
            (diagram_id, user_id),
        )
        if not row:
            return None
        return {"permission": row["permission"], "can_export": bool(row["can_export"])}

    def get_share_permission(self, diagram_id: str, user_id: str) -> str | None:
        rec = self.get_share_record(diagram_id, user_id)
        return rec["permission"] if rec else None

    def list_shares_for_diagram(self, diagram_id: str) -> list[dict[str, Any]]:
        rows = self._fetchall(
            """SELECT s.id, s.diagram_id, s.recipient_id, s.permission, s.can_export, s.created_at,
                      u.email AS recipient_email, u.first_name || ' ' || u.last_name AS recipient_name
               FROM shares s JOIN users u ON u.id = s.recipient_id
               WHERE s.diagram_id = %s ORDER BY s.created_at DESC""",
            (diagram_id,),
        )
        for d in rows:
            d["can_export"] = bool(d.get("can_export", True))
        return rows

    def delete_share(self, diagram_id: str, share_id: str) -> bool:
        with self.tx() as cur:
            cur.execute("DELETE FROM shares WHERE id = %s AND diagram_id = %s", (share_id, diagram_id))
            return cur.rowcount > 0

    def list_shared_with_user(self, user_id: str) -> list[dict[str, Any]]:
        rows = self._fetchall(
            """SELECT d.id, d.title, d.type, d.current_version, d.updated_at,
                      s.permission, s.can_export, u.email AS owner_email, u.first_name || ' ' || u.last_name AS owner_name
               FROM shares s
               JOIN diagrams d ON d.id = s.diagram_id
               JOIN projects p ON p.id = d.project_id
               JOIN users u ON u.id = p.owner_id
               WHERE s.recipient_id = %s
               ORDER BY d.updated_at DESC""",
            (user_id,),
        )
        for d in rows:
            d["can_export"] = bool(d.get("can_export", True))
        return rows

    # -------- AI requests, inconsistencies, logs --------
    def record_analysis(
        self,
        user_id: str,
        input_text: str,
        coherent: bool,
        incoherences: list[dict[str, Any]],
        project_id: str | None = None,
        requested_type: str | None = None,
    ) -> str:
        rid = _new_id()
        with self.tx() as cur:
            cur.execute(
                """INSERT INTO ai_requests (id, user_id, project_id, input_text, requested_type, is_coherent)
                   VALUES (%s, %s, %s, %s, %s, %s)""",
                (rid, user_id, project_id, input_text, requested_type, bool(coherent)),
            )
            for inc in incoherences:
                cur.execute(
                    """INSERT INTO inconsistencies (id, request_id, type, severity, excerpt, description, suggestion)
                       VALUES (%s, %s, %s, %s, %s, %s, %s)""",
                    (
                        _new_id(),
                        rid,
                        inc.get("type", "ambiguite"),
                        inc.get("severite", "majeure"),
                        inc.get("extrait", ""),
                        inc.get("description", ""),
                        inc.get("suggestion", ""),
                    ),
                )
        return rid

    def record_ai_call_log(
        self,
        user_id: str | None,
        provider: str,
        model: str,
        operation: str,
        latency_ms: int,
        success: bool,
        used_fallback: bool = False,
        estimated_cost: float = 0.0,
        error_code: str | None = None,
    ) -> None:
        with self.tx() as cur:
            cur.execute(
                """INSERT INTO ai_call_logs (id, user_id, provider, model, operation, latency_ms, success, used_fallback, estimated_cost, error_code)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                (
                    _new_id(),
                    user_id,
                    provider,
                    model,
                    operation,
                    max(0, int(latency_ms)),
                    bool(success),
                    bool(used_fallback),
                    float(estimated_cost),
                    error_code,
                ),
            )

    def get_ai_usage_stats(self) -> dict[str, Any]:
        tot = self._fetchone(
            """SELECT COUNT(*) AS total_calls,
                      COALESCE(SUM(CASE WHEN success THEN 1 ELSE 0 END), 0) AS success_count,
                      COALESCE(SUM(CASE WHEN NOT success THEN 1 ELSE 0 END), 0) AS error_count,
                      COALESCE(SUM(CASE WHEN used_fallback THEN 1 ELSE 0 END), 0) AS fallback_count,
                      COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                      COALESCE(SUM(estimated_cost), 0) AS total_cost
               FROM ai_call_logs"""
        ) or {
            "total_calls": 0, "success_count": 0, "error_count": 0,
            "fallback_count": 0, "avg_latency_ms": 0, "total_cost": 0,
        }
        by_provider = self._fetchall(
            """SELECT provider, model, COUNT(*) AS calls,
                      COALESCE(SUM(CASE WHEN NOT success THEN 1 ELSE 0 END), 0) AS errors,
                      COALESCE(AVG(latency_ms), 0) AS avg_latency_ms
               FROM ai_call_logs GROUP BY provider, model ORDER BY calls DESC"""
        )
        by_op = self._fetchall(
            "SELECT operation, COUNT(*) AS calls FROM ai_call_logs GROUP BY operation ORDER BY calls DESC"
        )
        return {
            "total_calls": int(tot["total_calls"]),
            "success_count": int(tot["success_count"]),
            "error_count": int(tot["error_count"]),
            "fallback_count": int(tot["fallback_count"]),
            "avg_latency_ms": round(float(tot["avg_latency_ms"]), 1),
            "total_estimated_cost": round(float(tot["total_cost"]), 6),
            "by_provider": by_provider,
            "by_operation": by_op,
        }

    # -------- Evaluations & Exports --------
    def save_evaluation(
        self,
        diagram_id: str,
        requested_by: str,
        score: float | None,
        errors: list[str],
        advice: list[str],
        reference_model_id: str | None = None,
    ) -> dict[str, Any]:
        eid = _new_id()
        with self.tx() as cur:
            cur.execute(
                """INSERT INTO evaluations (id, diagram_id, reference_model_id, requested_by, score, errors_json, advice_json)
                   VALUES (%s, %s, %s, %s, %s, %s::jsonb, %s::jsonb)""",
                (eid, diagram_id, reference_model_id, requested_by, score, json.dumps(errors, ensure_ascii=False), json.dumps(advice, ensure_ascii=False)),
            )
        return {"id": eid, "score": score, "errors": errors, "advice": advice}

    def record_export(
        self, diagram_id: str, version_number: int, requested_by: str, fmt: str
    ) -> None:
        with self.tx() as cur:
            cur.execute(
                """INSERT INTO exports (id, diagram_id, version_number, requested_by, format)
                   VALUES (%s, %s, %s, %s, %s)""",
                (_new_id(), diagram_id, version_number, requested_by, fmt),
            )
