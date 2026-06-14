-- PostgreSQL schema for per-API-key LLM usage tracking (LiteLLM + NSE dashboard).

CREATE TABLE IF NOT EXISTS teams (
    id          SERIAL PRIMARY KEY,
    name        TEXT NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE TABLE IF NOT EXISTS projects (
    id          SERIAL PRIMARY KEY,
    team_id     INTEGER NOT NULL REFERENCES teams(id) ON DELETE CASCADE,
    name        TEXT NOT NULL,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    UNIQUE (team_id, name)
);

CREATE TABLE IF NOT EXISTS api_keys (
    id                  SERIAL PRIMARY KEY,
    key_id              TEXT NOT NULL UNIQUE,
    secret_preview      TEXT NOT NULL,
    team_id             INTEGER NOT NULL REFERENCES teams(id),
    project_id          INTEGER NOT NULL REFERENCES projects(id),
    user_name           TEXT,
    model               TEXT NOT NULL,
    token_limit         BIGINT NOT NULL DEFAULT 0,
    tokens_used         BIGINT NOT NULL DEFAULT 0,
    status              TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'disabled')),
    prompt_tokens       BIGINT NOT NULL DEFAULT 0,
    completion_tokens   BIGINT NOT NULL DEFAULT 0,
    total_tokens        BIGINT NOT NULL DEFAULT 0,
    request_count       BIGINT NOT NULL DEFAULT 0,
    avg_latency_ms      DOUBLE PRECISION NOT NULL DEFAULT 0,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

ALTER TABLE api_keys ADD COLUMN IF NOT EXISTS user_name TEXT;

UPDATE api_keys k
SET user_name = p.name
FROM projects p
WHERE p.id = k.project_id
  AND (k.user_name IS NULL OR k.user_name = '');

CREATE TABLE IF NOT EXISTS usage_events (
    id                  BIGSERIAL PRIMARY KEY,
    api_key_id          INTEGER NOT NULL REFERENCES api_keys(id) ON DELETE CASCADE,
    team_name           TEXT NOT NULL,
    project_name        TEXT NOT NULL,
    model               TEXT NOT NULL,
    prompt_tokens       INTEGER NOT NULL DEFAULT 0,
    completion_tokens   INTEGER NOT NULL DEFAULT 0,
    total_tokens        INTEGER NOT NULL DEFAULT 0,
    latency_ms          DOUBLE PRECISION NOT NULL DEFAULT 0,
    request_id          TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_usage_events_api_key ON usage_events(api_key_id);
CREATE INDEX IF NOT EXISTS idx_usage_events_created ON usage_events(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_usage_events_team ON usage_events(team_name);
CREATE INDEX IF NOT EXISTS idx_usage_events_project ON usage_events(project_name);
CREATE INDEX IF NOT EXISTS idx_usage_events_model ON usage_events(model);

-- Full request logs (prompts, completions, errors) for portal queries and LiteLLM callbacks.
CREATE TABLE IF NOT EXISTS request_logs (
    id                  BIGSERIAL PRIMARY KEY,
    request_id          TEXT NOT NULL,
    api_key_id          INTEGER REFERENCES api_keys(id) ON DELETE SET NULL,
    team_name           TEXT,
    project_name        TEXT,
    model               TEXT NOT NULL,
    status              TEXT NOT NULL CHECK (status IN ('success', 'failure')),
    prompt_hash         TEXT,
    prompt_preview      TEXT,
    prompt_text         TEXT,
    latency_ms          DOUBLE PRECISION NOT NULL DEFAULT 0,
    prompt_tokens       INTEGER NOT NULL DEFAULT 0,
    completion_tokens   INTEGER NOT NULL DEFAULT 0,
    total_tokens        INTEGER NOT NULL DEFAULT 0,
    tokens_per_second   DOUBLE PRECISION,
    reason              TEXT,
    error_message       TEXT,
    created_at          TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

CREATE INDEX IF NOT EXISTS idx_request_logs_created ON request_logs(created_at DESC);
CREATE INDEX IF NOT EXISTS idx_request_logs_request_id ON request_logs(request_id);
CREATE INDEX IF NOT EXISTS idx_request_logs_team ON request_logs(team_name);
CREATE INDEX IF NOT EXISTS idx_request_logs_project ON request_logs(project_name);
CREATE INDEX IF NOT EXISTS idx_request_logs_model ON request_logs(model);
CREATE INDEX IF NOT EXISTS idx_request_logs_status ON request_logs(status);
CREATE INDEX IF NOT EXISTS idx_request_logs_prompt_hash ON request_logs(prompt_hash);
