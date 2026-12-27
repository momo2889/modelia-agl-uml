-- =============================================================================
-- AGL de modélisation UML piloté par l'IA — Schéma PostgreSQL (Élaboration E2)
-- Aligne le modèle du domaine (Rapport Inception Figure 1) + sécurité + UC16.
-- =============================================================================

CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- Types énumérés
CREATE TYPE user_role AS ENUM ('user', 'admin');
CREATE TYPE diagram_type AS ENUM ('class', 'use_case', 'sequence', 'activity');
CREATE TYPE version_source AS ENUM ('ai_generate', 'ai_chat', 'manual_edit', 'restore');
CREATE TYPE share_permission AS ENUM ('read', 'write');
CREATE TYPE inconsistency_type AS ENUM (
    'contradiction',
    'oubli',
    'ambiguite_terminologique',
    'ambiguite'
);
CREATE TYPE inconsistency_severity AS ENUM ('critique', 'majeure', 'mineure');
CREATE TYPE export_format AS ENUM ('png', 'svg', 'pdf', 'plantuml', 'java');

-- -----------------------------------------------------------------------------
-- 1. Comptes et sécurité (UC11, UC12, UC15)
-- -----------------------------------------------------------------------------
CREATE TABLE users (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    first_name      VARCHAR(100) NOT NULL,
    last_name       VARCHAR(100) NOT NULL,
    email           VARCHAR(255) NOT NULL UNIQUE,
    password_hash   TEXT NOT NULL, -- bcrypt / argon2, jamais en clair
    role            user_role NOT NULL DEFAULT 'user',
    is_active       BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 2. Projets, diagrammes et historique immuable des versions (UC5, UC8)
-- -----------------------------------------------------------------------------
CREATE TABLE projects (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    name            VARCHAR(180) NOT NULL,
    description     TEXT NOT NULL DEFAULT '',
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_projects_owner ON projects(owner_id);

CREATE TABLE diagrams (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    project_id      UUID NOT NULL REFERENCES projects(id) ON DELETE CASCADE,
    title           VARCHAR(200) NOT NULL,
    type            diagram_type NOT NULL DEFAULT 'class',
    content_json    JSONB NOT NULL, -- format pivot UML (ADR-001)
    current_version INTEGER NOT NULL DEFAULT 1 CHECK (current_version >= 1),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_diagrams_project ON diagrams(project_id);

CREATE TABLE diagram_versions (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    diagram_id      UUID NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL CHECK (version_number >= 1),
    content_json    JSONB NOT NULL,
    source          version_source NOT NULL,
    change_summary  VARCHAR(255) NOT NULL DEFAULT '',
    created_by      UUID NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (diagram_id, version_number)
);
CREATE INDEX idx_diagram_versions_diagram ON diagram_versions(diagram_id, version_number DESC);

-- -----------------------------------------------------------------------------
-- 3. Assistant IA : Requêtes, Incohérences, Générations (UC1, UC2, UC4)
-- -----------------------------------------------------------------------------
CREATE TABLE ai_requests (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    project_id      UUID REFERENCES projects(id) ON DELETE SET NULL,
    diagram_id      UUID REFERENCES diagrams(id) ON DELETE SET NULL,
    input_text      TEXT NOT NULL,
    requested_type  diagram_type,
    is_coherent     BOOLEAN,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_ai_requests_user ON ai_requests(user_id, created_at DESC);

CREATE TABLE inconsistencies (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id      UUID NOT NULL REFERENCES ai_requests(id) ON DELETE CASCADE,
    type            inconsistency_type NOT NULL,
    severity        inconsistency_severity NOT NULL,
    excerpt         TEXT NOT NULL DEFAULT '',
    description     TEXT NOT NULL,
    suggestion      TEXT NOT NULL DEFAULT '',
    ignored_by_user BOOLEAN NOT NULL DEFAULT FALSE
);
CREATE INDEX idx_inconsistencies_request ON inconsistencies(request_id);

CREATE TABLE generations (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    request_id      UUID NOT NULL REFERENCES ai_requests(id) ON DELETE CASCADE,
    diagram_id      UUID REFERENCES diagrams(id) ON DELETE SET NULL,
    version_number  INTEGER,
    attempts        INTEGER NOT NULL DEFAULT 1 CHECK (attempts >= 1),
    succeeded       BOOLEAN NOT NULL,
    error_message   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 4. Partage avec droits fins (UC9)
-- -----------------------------------------------------------------------------
CREATE TABLE shares (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    diagram_id      UUID NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    recipient_id    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    granted_by      UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    permission      share_permission NOT NULL DEFAULT 'read',
    can_export      BOOLEAN NOT NULL DEFAULT TRUE,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (diagram_id, recipient_id)
);
CREATE INDEX idx_shares_recipient ON shares(recipient_id);

-- -----------------------------------------------------------------------------
-- 5. Modèles de référence et évaluations IA (UC7)
-- -----------------------------------------------------------------------------
CREATE TABLE reference_models (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    owner_id        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    title           VARCHAR(200) NOT NULL,
    type            diagram_type NOT NULL DEFAULT 'class',
    content_json    JSONB NOT NULL,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE evaluations (
    id                  UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    diagram_id          UUID NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    reference_model_id  UUID REFERENCES reference_models(id) ON DELETE SET NULL,
    requested_by        UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    score               NUMERIC(5,2), -- 0 à 100
    errors_json         JSONB NOT NULL DEFAULT '[]'::jsonb,
    advice_json         JSONB NOT NULL DEFAULT '[]'::jsonb,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 6. Exports et génération de code Java (UC10, UC14)
-- -----------------------------------------------------------------------------
CREATE TABLE exports (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    diagram_id      UUID NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
    version_number  INTEGER NOT NULL,
    requested_by    UUID NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    format          export_format NOT NULL,
    file_path       TEXT, -- stockage local ou objet
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- -----------------------------------------------------------------------------
-- 7. Journal d'usage IA pour l'administrateur (UC16)
--    CONTRAINTE DE SÉCURITÉ : ne stocke JAMAIS le texte ni le contenu UML !
-- -----------------------------------------------------------------------------
CREATE TABLE ai_call_logs (
    id              UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    user_id         UUID REFERENCES users(id) ON DELETE SET NULL,
    provider        VARCHAR(50) NOT NULL,
    model           VARCHAR(100) NOT NULL,
    operation       VARCHAR(60) NOT NULL,
    latency_ms      INTEGER NOT NULL CHECK (latency_ms >= 0),
    success         BOOLEAN NOT NULL,
    used_fallback   BOOLEAN NOT NULL DEFAULT FALSE,
    estimated_cost  NUMERIC(10,6) NOT NULL DEFAULT 0,
    error_code      VARCHAR(100),
    created_at      TIMESTAMPTZ NOT NULL DEFAULT NOW()
);
CREATE INDEX idx_ai_call_logs_created ON ai_call_logs(created_at DESC);
