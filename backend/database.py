"""Couche d'accès aux données SQLite alignée sur docs/elaboration/E2_schema_db.sql.

Permet l'exécution immédiate locale avec persistance réelle sans installer PostgreSQL.
Les noms de tables, colonnes et contraintes correspondent au schéma PostgreSQL cible.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def _now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def _new_id() -> str:
    return str(uuid.uuid4())


SCHEMA_SQL = """
PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS users (
    id              TEXT PRIMARY KEY,
    first_name      TEXT NOT NULL,
    last_name       TEXT NOT NULL,
    email           TEXT NOT NULL UNIQUE COLLATE NOCASE,
    password_hash   TEXT NOT NULL,
    role            TEXT NOT NULL DEFAULT 'user' CHECK (role IN ('user', 'admin')),
    is_active       INTEGER NOT NULL DEFAULT 1,
    email_verified  INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS email_verifications (
    email           TEXT PRIMARY KEY COLLATE NOCASE,
    code_hash       TEXT NOT NULL,
    expires_at      INTEGER NOT NULL,
    attempts        INTEGER NOT NULL DEFAULT 0,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS projects (
    id              TEXT PRIMARY KEY,
    owner_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            TEXT NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_projects_owner ON projects(owner_id);

CREATE TABLE IF NOT EXISTS diagrams (
    id              TEXT PRIMARY KEY,
    project_id      TEXT NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    type            TEXT NOT NULL DEFAULT 'class' CHECK (type IN ('class', 'use_case', 'sequence', 'activity', 'state')),
    content_json    TEXT NOT NULL,
    current_version INTEGER NOT NULL DEFAULT 1 CHECK (current_version >= 1),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_diagrams_project ON diagrams(project_id);

CREATE TABLE IF NOT EXISTS diagram_versions (
    id              TEXT PRIMARY KEY,
    diagram_id      TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL CHECK (version_number >= 1),
    content_json    TEXT NOT NULL,
    source          TEXT NOT NULL CHECK (source IN ('ai_generate', 'ai_chat', 'manual_edit', 'restore')),
    change_summary  TEXT NOT NULL DEFAULT '',
    created_by      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    created_at      TEXT NOT NULL,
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
    is_coherent     INTEGER,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS inconsistencies (
    id              TEXT PRIMARY KEY,
    request_id      TEXT NOT NULL REFERENCES ai_requests(id) ON DELETE CASCADE,
    type            TEXT NOT NULL,
    severity        TEXT NOT NULL,
    excerpt         TEXT NOT NULL DEFAULT '',
    description     TEXT NOT NULL,
    suggestion      TEXT NOT NULL DEFAULT '',
    ignored_by_user INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS generations (
    id              TEXT PRIMARY KEY,
    request_id      TEXT NOT NULL REFERENCES ai_requests(id) ON DELETE CASCADE,
    diagram_id      TEXT REFERENCES diagrams(id) ON DELETE SET NULL,
    version_number  INTEGER,
    attempts        INTEGER NOT NULL DEFAULT 1,
    succeeded       INTEGER NOT NULL,
    error_message   TEXT,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS shares (
    id              TEXT PRIMARY KEY,
    diagram_id      TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    recipient_id    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    granted_by      TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permission      TEXT NOT NULL DEFAULT 'read' CHECK (permission IN ('read', 'write')),
    can_export      INTEGER NOT NULL DEFAULT 1,
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    UNIQUE (diagram_id, recipient_id)
);
CREATE INDEX IF NOT EXISTS idx_shares_recipient ON shares(recipient_id);

CREATE TABLE IF NOT EXISTS reference_models (
    id              TEXT PRIMARY KEY,
    owner_id        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title           TEXT NOT NULL,
    type            TEXT NOT NULL DEFAULT 'class',
    content_json    TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS evaluations (
    id                  TEXT PRIMARY KEY,
    diagram_id          TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    reference_model_id  TEXT REFERENCES reference_models(id) ON DELETE SET NULL,
    requested_by        TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    score               REAL,
    errors_json         TEXT NOT NULL DEFAULT '[]',
    advice_json         TEXT NOT NULL DEFAULT '[]',
    created_at          TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS exports (
    id              TEXT PRIMARY KEY,
    diagram_id      TEXT NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL,
    requested_by    TEXT NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    format          TEXT NOT NULL CHECK (format IN ('png', 'svg', 'pdf', 'plantuml', 'java', 'json')),
    file_path       TEXT,
    created_at      TEXT NOT NULL
);

-- Ne stocke JAMAIS le texte utilisateur ni le contenu UML (confidentialité UC16)
CREATE TABLE IF NOT EXISTS ai_call_logs (
    id              TEXT PRIMARY KEY,
    user_id         TEXT REFERENCES users(id) ON DELETE SET NULL,
    provider        TEXT NOT NULL,
    model           TEXT NOT NULL,
    operation       TEXT NOT NULL,
    latency_ms      INTEGER NOT NULL,
    success         INTEGER NOT NULL,
    used_fallback   INTEGER NOT NULL DEFAULT 0,
    estimated_cost  REAL NOT NULL DEFAULT 0,
    error_code      TEXT,
    created_at      TEXT NOT NULL
);
"""


class Database:
    """Gestionnaire thread-safe de la base SQLite locale."""

    def __init__(self, db_path: Path | str) -> None:
        self.db_path = str(db_path)
        self._lock = threading.Lock()
        self._conn = sqlite3.connect(self.db_path, check_same_thread=False)
        self._conn.row_factory = sqlite3.Row
        self._init_schema()

    def _init_schema(self) -> None:
        with self._lock:
            self._conn.executescript(SCHEMA_SQL)
            # Migration douce si une ancienne base SQLite existe sans les colonnes récentes
            cols = {r[1] for r in self._conn.execute("PRAGMA table_info(shares)").fetchall()}
            if "can_export" not in cols:
                self._conn.execute("ALTER TABLE shares ADD COLUMN can_export INTEGER NOT NULL DEFAULT 1")
            ucols = {r[1] for r in self._conn.execute("PRAGMA table_info(users)").fetchall()}
            if "email_verified" not in ucols:
                self._conn.execute("ALTER TABLE users ADD COLUMN email_verified INTEGER NOT NULL DEFAULT 1")
            self._conn.commit()

    def close(self) -> None:
        with self._lock:
            self._conn.close()

    @contextmanager
    def tx(self) -> Iterator[sqlite3.Connection]:
        with self._lock:
            try:
                yield self._conn
                self._conn.commit()
            except Exception:
                self._conn.rollback()
                raise

    # -------- Email OTP Verification --------
    def save_email_otp(self, email: str, code_hash: str, expires_at: int) -> None:
        clean = email.strip().lower()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO email_verifications (email, code_hash, expires_at, attempts, created_at)
                   VALUES (?, ?, ?, 0, ?)
                   ON CONFLICT(email) DO UPDATE SET code_hash=excluded.code_hash,
                   expires_at=excluded.expires_at, attempts=0, created_at=excluded.created_at""",
                (clean, code_hash, int(expires_at), _now_iso()),
            )

    def get_email_otp(self, email: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM email_verifications WHERE email = ?", (email.strip().lower(),)
            ).fetchone()
        return dict(row) if row else None

    def increment_otp_attempts(self, email: str) -> None:
        with self.tx() as conn:
            conn.execute(
                "UPDATE email_verifications SET attempts = attempts + 1 WHERE email = ?",
                (email.strip().lower(),),
            )

    def delete_email_otp(self, email: str) -> None:
        with self.tx() as conn:
            conn.execute("DELETE FROM email_verifications WHERE email = ?", (email.strip().lower(),))

    # -------- Users --------
    def create_user(
        self, first_name: str, last_name: str, email: str, password_hash: str, role: str = "user"
    ) -> dict[str, Any]:
        uid = _new_id()
        now = _now_iso()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO users (id, first_name, last_name, email, password_hash, role, is_active, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, ?, 1, ?, ?)""",
                (uid, first_name.strip(), last_name.strip(), email.strip().lower(), password_hash, role, now, now),
            )
        return self.get_user_by_id(uid) or {}

    def get_user_by_email(self, email: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE email = ?", (email.strip().lower(),)).fetchone()
        return dict(row) if row else None

    def get_user_by_id(self, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        return dict(row) if row else None

    def list_users_admin(self) -> list[dict[str, Any]]:
        """Liste les comptes sans jamais exposer le hash ni les diagrammes."""
        with self._lock:
            rows = self._conn.execute(
                """SELECT u.id, u.first_name, u.last_name, u.email, u.role, u.is_active, u.created_at,
                          (SELECT COUNT(*) FROM projects p WHERE p.owner_id = u.id) AS project_count,
                          (SELECT COUNT(*) FROM ai_call_logs l WHERE l.user_id = u.id) AS ai_calls_count
                   FROM users u ORDER BY u.created_at DESC"""
            ).fetchall()
        return [dict(r) for r in rows]

    def set_user_active(self, user_id: str, is_active: bool) -> dict[str, Any] | None:
        now = _now_iso()
        with self.tx() as conn:
            conn.execute(
                "UPDATE users SET is_active = ?, updated_at = ? WHERE id = ?",
                (1 if is_active else 0, now, user_id),
            )
        return self.get_user_by_id(user_id)

    # -------- Projects --------
    def create_project(self, owner_id: str, name: str, description: str = "") -> dict[str, Any]:
        pid = _new_id()
        now = _now_iso()
        with self.tx() as conn:
            conn.execute(
                "INSERT INTO projects (id, owner_id, name, description, created_at, updated_at) VALUES (?, ?, ?, ?, ?, ?)",
                (pid, owner_id, name.strip(), description.strip(), now, now),
            )
        return self.get_project(pid) or {}

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
        return dict(row) if row else None

    def list_projects_by_owner(self, owner_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT p.*, (SELECT COUNT(*) FROM diagrams d WHERE d.project_id = p.id) AS diagram_count
                   FROM projects p WHERE p.owner_id = ? ORDER BY p.updated_at DESC""",
                (owner_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def update_project(self, project_id: str, name: str | None, description: str | None) -> dict[str, Any] | None:
        cur = self.get_project(project_id)
        if not cur:
            return None
        now = _now_iso()
        with self.tx() as conn:
            conn.execute(
                "UPDATE projects SET name = ?, description = ?, updated_at = ? WHERE id = ?",
                (name.strip() if name is not None else cur["name"], description.strip() if description is not None else cur["description"], now, project_id),
            )
        return self.get_project(project_id)

    def delete_project(self, project_id: str) -> bool:
        with self.tx() as conn:
            cur = conn.execute("DELETE FROM projects WHERE id = ?", (project_id,))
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
        vid = _new_id()
        now = _now_iso()
        serialized = json.dumps(content_json, ensure_ascii=False)
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO diagrams (id, project_id, title, type, content_json, current_version, created_at, updated_at)
                   VALUES (?, ?, ?, ?, ?, 1, ?, ?)""",
                (did, project_id, title.strip(), diagram_type, serialized, now, now),
            )
            conn.execute(
                """INSERT INTO diagram_versions (id, diagram_id, version_number, content_json, source, change_summary, created_by, created_at)
                   VALUES (?, ?, 1, ?, ?, ?, ?, ?)""",
                (vid, did, serialized, source, change_summary, created_by, now),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, project_id))
        return self.get_diagram(did) or {}

    def get_diagram(self, diagram_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                """SELECT d.*, p.owner_id, p.name AS project_name
                   FROM diagrams d JOIN projects p ON p.id = d.project_id
                   WHERE d.id = ?""",
                (diagram_id,),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
        item["content_json"] = json.loads(item["content_json"])
        return item

    def list_diagrams_by_project(self, project_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT id, project_id, title, type, current_version, created_at, updated_at
                   FROM diagrams WHERE project_id = ? ORDER BY updated_at DESC""",
                (project_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def save_diagram_version(
        self,
        diagram_id: str,
        content_json: dict[str, Any],
        created_by: str,
        source: str,
        change_summary: str,
        title: str | None = None,
    ) -> dict[str, Any] | None:
        cur = self.get_diagram(diagram_id)
        if not cur:
            return None
        new_version = int(cur["current_version"]) + 1
        new_title = title.strip() if title else cur["title"]
        now = _now_iso()
        serialized = json.dumps(content_json, ensure_ascii=False)
        with self.tx() as conn:
            conn.execute(
                """UPDATE diagrams SET title = ?, content_json = ?, current_version = ?, updated_at = ?
                   WHERE id = ?""",
                (new_title, serialized, new_version, now, diagram_id),
            )
            conn.execute(
                """INSERT INTO diagram_versions (id, diagram_id, version_number, content_json, source, change_summary, created_by, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (_new_id(), diagram_id, new_version, serialized, source, change_summary, created_by, now),
            )
            conn.execute("UPDATE projects SET updated_at = ? WHERE id = ?", (now, cur["project_id"]))
        return self.get_diagram(diagram_id)

    def rename_diagram(self, diagram_id: str, title: str) -> dict[str, Any] | None:
        now = _now_iso()
        with self.tx() as conn:
            cur = conn.execute(
                "UPDATE diagrams SET title = ?, updated_at = ? WHERE id = ?",
                (title.strip(), now, diagram_id),
            )
            if cur.rowcount == 0:
                return None
        return self.get_diagram(diagram_id)

    def delete_diagram(self, diagram_id: str) -> bool:
        with self.tx() as conn:
            cur = conn.execute("DELETE FROM diagrams WHERE id = ?", (diagram_id,))
            return cur.rowcount > 0

    def list_versions(self, diagram_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT v.id, v.version_number, v.source, v.change_summary, v.created_at,
                          u.first_name || ' ' || u.last_name AS author_name
                   FROM diagram_versions v JOIN users u ON u.id = v.created_by
                   WHERE v.diagram_id = ? ORDER BY v.version_number DESC""",
                (diagram_id,),
            ).fetchall()
        return [dict(r) for r in rows]

    def get_version(self, diagram_id: str, version_number: int) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT * FROM diagram_versions WHERE diagram_id = ? AND version_number = ?",
                (diagram_id, version_number),
            ).fetchone()
        if not row:
            return None
        item = dict(row)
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
        now = _now_iso()
        exp_flag = 1 if can_export else 0
        with self.tx() as conn:
            existing = conn.execute(
                "SELECT id FROM shares WHERE diagram_id = ? AND recipient_id = ?",
                (diagram_id, recipient_id),
            ).fetchone()
            if existing:
                share_id = existing["id"]
                conn.execute(
                    "UPDATE shares SET permission = ?, can_export = ?, updated_at = ? WHERE id = ?",
                    (permission, exp_flag, now, share_id),
                )
            else:
                share_id = _new_id()
                conn.execute(
                    """INSERT INTO shares (id, diagram_id, recipient_id, granted_by, permission, can_export, created_at, updated_at)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                    (share_id, diagram_id, recipient_id, granted_by, permission, exp_flag, now, now),
                )
        with self._lock:
            row = self._conn.execute(
                """SELECT s.*, u.email AS recipient_email, u.first_name || ' ' || u.last_name AS recipient_name
                   FROM shares s JOIN users u ON u.id = s.recipient_id WHERE s.id = ?""",
                (share_id,),
            ).fetchone()
        if not row:
            return {}
        item = dict(row)
        item["can_export"] = bool(item.get("can_export", 1))
        return item

    def get_share_record(self, diagram_id: str, user_id: str) -> dict[str, Any] | None:
        with self._lock:
            row = self._conn.execute(
                "SELECT permission, can_export FROM shares WHERE diagram_id = ? AND recipient_id = ?",
                (diagram_id, user_id),
            ).fetchone()
        if not row:
            return None
        return {"permission": row["permission"], "can_export": bool(row["can_export"])}

    def get_share_permission(self, diagram_id: str, user_id: str) -> str | None:
        rec = self.get_share_record(diagram_id, user_id)
        return rec["permission"] if rec else None

    def list_shares_for_diagram(self, diagram_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT s.id, s.diagram_id, s.recipient_id, s.permission, s.can_export, s.created_at,
                          u.email AS recipient_email, u.first_name || ' ' || u.last_name AS recipient_name
                   FROM shares s JOIN users u ON u.id = s.recipient_id
                   WHERE s.diagram_id = ? ORDER BY s.created_at DESC""",
                (diagram_id,),
            ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["can_export"] = bool(d.get("can_export", 1))
            items.append(d)
        return items

    def delete_share(self, diagram_id: str, share_id: str) -> bool:
        with self.tx() as conn:
            cur = conn.execute("DELETE FROM shares WHERE id = ? AND diagram_id = ?", (share_id, diagram_id))
            return cur.rowcount > 0

    def list_shared_with_user(self, user_id: str) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._conn.execute(
                """SELECT d.id, d.title, d.type, d.current_version, d.updated_at,
                          s.permission, s.can_export, u.email AS owner_email, u.first_name || ' ' || u.last_name AS owner_name
                   FROM shares s
                   JOIN diagrams d ON d.id = s.diagram_id
                   JOIN projects p ON p.id = d.project_id
                   JOIN users u ON u.id = p.owner_id
                   WHERE s.recipient_id = ?
                   ORDER BY d.updated_at DESC""",
                (user_id,),
            ).fetchall()
        items = []
        for r in rows:
            d = dict(r)
            d["can_export"] = bool(d.get("can_export", 1))
            items.append(d)
        return items

    # -------- AI requests, inconsistencies, generations, logs (UC1, UC2, UC16) --------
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
        now = _now_iso()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO ai_requests (id, user_id, project_id, input_text, requested_type, is_coherent, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (rid, user_id, project_id, input_text, requested_type, 1 if coherent else 0, now),
            )
            for inc in incoherences:
                conn.execute(
                    """INSERT INTO inconsistencies (id, request_id, type, severity, excerpt, description, suggestion)
                       VALUES (?, ?, ?, ?, ?, ?, ?)""",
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
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO ai_call_logs (id, user_id, provider, model, operation, latency_ms, success, used_fallback, estimated_cost, error_code, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                (
                    _new_id(),
                    user_id,
                    provider,
                    model,
                    operation,
                    max(0, int(latency_ms)),
                    1 if success else 0,
                    1 if used_fallback else 0,
                    float(estimated_cost),
                    error_code,
                    _now_iso(),
                ),
            )

    def get_ai_usage_stats(self) -> dict[str, Any]:
        """Agrégats anonymisés pour l'administrateur (UC16 — zéro contenu UML)."""
        with self._lock:
            tot = self._conn.execute(
                """SELECT COUNT(*) AS total_calls,
                          COALESCE(SUM(CASE WHEN success = 1 THEN 1 ELSE 0 END), 0) AS success_count,
                          COALESCE(SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END), 0) AS error_count,
                          COALESCE(SUM(CASE WHEN used_fallback = 1 THEN 1 ELSE 0 END), 0) AS fallback_count,
                          COALESCE(AVG(latency_ms), 0) AS avg_latency_ms,
                          COALESCE(SUM(estimated_cost), 0) AS total_cost
                   FROM ai_call_logs"""
            ).fetchone()
            by_provider = self._conn.execute(
                """SELECT provider, model, COUNT(*) AS calls,
                          COALESCE(SUM(CASE WHEN success = 0 THEN 1 ELSE 0 END), 0) AS errors,
                          COALESCE(AVG(latency_ms), 0) AS avg_latency_ms
                   FROM ai_call_logs GROUP BY provider, model ORDER BY calls DESC"""
            ).fetchall()
            by_op = self._conn.execute(
                "SELECT operation, COUNT(*) AS calls FROM ai_call_logs GROUP BY operation ORDER BY calls DESC"
            ).fetchall()
        return {
            "total_calls": tot["total_calls"],
            "success_count": tot["success_count"],
            "error_count": tot["error_count"],
            "fallback_count": tot["fallback_count"],
            "avg_latency_ms": round(float(tot["avg_latency_ms"]), 1),
            "total_estimated_cost": round(float(tot["total_cost"]), 6),
            "by_provider": [dict(r) for r in by_provider],
            "by_operation": [dict(r) for r in by_op],
        }

    # -------- Reference models, evaluations & exports (UC7, UC10, UC14) --------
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
        now = _now_iso()
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO evaluations (id, diagram_id, reference_model_id, requested_by, score, errors_json, advice_json, created_at)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
                (eid, diagram_id, reference_model_id, requested_by, score, json.dumps(errors, ensure_ascii=False), json.dumps(advice, ensure_ascii=False), now),
            )
        return {
            "id": eid,
            "score": score,
            "errors": errors,
            "advice": advice,
            "created_at": now,
        }

    def record_export(
        self, diagram_id: str, version_number: int, requested_by: str, fmt: str
    ) -> None:
        with self.tx() as conn:
            conn.execute(
                """INSERT INTO exports (id, diagram_id, version_number, requested_by, format, created_at)
                   VALUES (?, ?, ?, ?, ?, ?)""",
                (_new_id(), diagram_id, version_number, requested_by, fmt, _now_iso()),
            )
