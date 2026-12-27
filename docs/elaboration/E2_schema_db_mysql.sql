-- =============================================================================
-- AGL de modélisation UML piloté par l'IA (Modelia) — Schéma MySQL 8.0+
-- Équivalent direct de E2_schema_db.sql (compatible XAMPP / phpMyAdmin / MySQL)
-- =============================================================================

CREATE DATABASE IF NOT EXISTS modelia_uml
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_unicode_ci;

USE modelia_uml;

-- -----------------------------------------------------------------------------
-- 1. Comptes et sécurité (UC11, UC12, UC15)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS users (
    id              CHAR(36) PRIMARY KEY,
    first_name      VARCHAR(100) NOT NULL,
    last_name       VARCHAR(100) NOT NULL,
    email           VARCHAR(255) NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL,
    role            ENUM('user', 'admin') NOT NULL DEFAULT 'user',
    is_active       TINYINT(1) NOT NULL DEFAULT 1,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 2. Projets, diagrammes et historique immuable des versions (UC5, UC8)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS projects (
    id              CHAR(36) PRIMARY KEY,
    owner_id        CHAR(36) NOT NULL,
    name            VARCHAR(180) NOT NULL,
    description     TEXT NOT NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_projects_owner (owner_id),
    CONSTRAINT fk_projects_owner FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS diagrams (
    id              CHAR(36) PRIMARY KEY,
    project_id      CHAR(36) NOT NULL,
    title           VARCHAR(200) NOT NULL,
    type            ENUM('class', 'use_case', 'sequence', 'activity', 'state') NOT NULL DEFAULT 'class',
    content_json    JSON NOT NULL,
    current_version INT NOT NULL DEFAULT 1,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    INDEX idx_diagrams_project (project_id),
    CONSTRAINT fk_diagrams_project FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS diagram_versions (
    id              CHAR(36) PRIMARY KEY,
    diagram_id      CHAR(36) NOT NULL,
    version_number  INT NOT NULL,
    content_json    JSON NOT NULL,
    source          ENUM('ai_generate', 'ai_chat', 'manual_edit', 'restore') NOT NULL,
    change_summary  VARCHAR(255) NOT NULL DEFAULT '',
    created_by      CHAR(36) NOT NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    UNIQUE KEY uq_diagram_version (diagram_id, version_number),
    CONSTRAINT fk_versions_diagram FOREIGN KEY (diagram_id) REFERENCES diagrams(id) ON DELETE CASCADE,
    CONSTRAINT fk_versions_user FOREIGN KEY (created_by) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 3. Assistant IA : Requêtes, Incohérences, Générations (UC1, UC2, UC4)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ai_requests (
    id              CHAR(36) PRIMARY KEY,
    user_id         CHAR(36) NOT NULL,
    project_id      CHAR(36) NULL,
    diagram_id      CHAR(36) NULL,
    input_text      TEXT NOT NULL,
    requested_type  ENUM('class', 'use_case', 'sequence', 'activity', 'state') NULL,
    is_coherent     TINYINT(1) NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_ai_requests_user (user_id, created_at),
    CONSTRAINT fk_requests_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_requests_project FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE SET NULL,
    CONSTRAINT fk_requests_diagram FOREIGN KEY (diagram_id) REFERENCES diagrams(id) ON DELETE SET NULL
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS inconsistencies (
    id              CHAR(36) PRIMARY KEY,
    request_id      CHAR(36) NOT NULL,
    type            ENUM('contradiction', 'oubli', 'ambiguite_terminologique', 'ambiguite') NOT NULL,
    severity        ENUM('critique', 'majeure', 'mineure') NOT NULL,
    excerpt         TEXT NOT NULL,
    description     TEXT NOT NULL,
    suggestion      TEXT NOT NULL,
    ignored_by_user TINYINT(1) NOT NULL DEFAULT 0,
    CONSTRAINT fk_inconsistencies_req FOREIGN KEY (request_id) REFERENCES ai_requests(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS generations (
    id              CHAR(36) PRIMARY KEY,
    request_id      CHAR(36) NOT NULL,
    diagram_id      CHAR(36) NULL,
    version_number  INT NULL,
    attempts        INT NOT NULL DEFAULT 1,
    succeeded       TINYINT(1) NOT NULL,
    error_message   TEXT NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_generations_req FOREIGN KEY (request_id) REFERENCES ai_requests(id) ON DELETE CASCADE,
    CONSTRAINT fk_generations_diagram FOREIGN KEY (diagram_id) REFERENCES diagrams(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 4. Partage avec droits fins : lecture, modification et export (UC9)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS shares (
    id              CHAR(36) PRIMARY KEY,
    diagram_id      CHAR(36) NOT NULL,
    recipient_id    CHAR(36) NOT NULL,
    granted_by      CHAR(36) NOT NULL,
    permission      ENUM('read', 'write') NOT NULL DEFAULT 'read',
    can_export      TINYINT(1) NOT NULL DEFAULT 1,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    UNIQUE KEY uq_share_user (diagram_id, recipient_id),
    INDEX idx_shares_recipient (recipient_id),
    CONSTRAINT fk_shares_diagram FOREIGN KEY (diagram_id) REFERENCES diagrams(id) ON DELETE CASCADE,
    CONSTRAINT fk_shares_recipient FOREIGN KEY (recipient_id) REFERENCES users(id) ON DELETE CASCADE,
    CONSTRAINT fk_shares_grantor FOREIGN KEY (granted_by) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 5. Modèles de référence, évaluations (UC7) et exports (UC10, UC14)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS reference_models (
    id              CHAR(36) PRIMARY KEY,
    owner_id        CHAR(36) NOT NULL,
    title           VARCHAR(200) NOT NULL,
    type            ENUM('class', 'use_case', 'sequence', 'activity', 'state') NOT NULL DEFAULT 'class',
    content_json    JSON NOT NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_refmodels_owner FOREIGN KEY (owner_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS evaluations (
    id                  CHAR(36) PRIMARY KEY,
    diagram_id          CHAR(36) NOT NULL,
    reference_model_id  CHAR(36) NULL,
    requested_by        CHAR(36) NOT NULL,
    score               DECIMAL(5,2) NULL,
    errors_json         JSON NOT NULL,
    advice_json         JSON NOT NULL,
    created_at          DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_eval_diagram FOREIGN KEY (diagram_id) REFERENCES diagrams(id) ON DELETE CASCADE,
    CONSTRAINT fk_eval_ref FOREIGN KEY (reference_model_id) REFERENCES reference_models(id) ON DELETE SET NULL,
    CONSTRAINT fk_eval_user FOREIGN KEY (requested_by) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

CREATE TABLE IF NOT EXISTS exports (
    id              CHAR(36) PRIMARY KEY,
    diagram_id      CHAR(36) NOT NULL,
    version_number  INT NOT NULL,
    requested_by    CHAR(36) NOT NULL,
    format          ENUM('png', 'svg', 'pdf', 'plantuml', 'java', 'json') NOT NULL,
    file_path       TEXT NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT fk_exports_diagram FOREIGN KEY (diagram_id) REFERENCES diagrams(id) ON DELETE CASCADE,
    CONSTRAINT fk_exports_user FOREIGN KEY (requested_by) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- -----------------------------------------------------------------------------
-- 6. Journal technique anonymisé IA (UC16 — aucun contenu UML stocké)
-- -----------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS ai_call_logs (
    id              CHAR(36) PRIMARY KEY,
    user_id         CHAR(36) NULL,
    provider        VARCHAR(50) NOT NULL,
    model           VARCHAR(100) NOT NULL,
    operation       VARCHAR(60) NOT NULL,
    latency_ms      INT NOT NULL,
    success         TINYINT(1) NOT NULL,
    used_fallback   TINYINT(1) NOT NULL DEFAULT 0,
    estimated_cost  DECIMAL(10,6) NOT NULL DEFAULT 0,
    error_code      VARCHAR(100) NULL,
    created_at      DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_ai_logs_created (created_at),
    CONSTRAINT fk_logs_user FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;
