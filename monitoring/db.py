"""Database connection: PostgreSQL (preferred) or SQLite fallback for local PoC."""

from __future__ import annotations

import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

_PROJECT_ROOT = Path(__file__).resolve().parent.parent
DATABASE_URL = (os.getenv("DATABASE_URL") or os.getenv("LLM_DB_URL") or "").strip()
USE_SQLITE = os.getenv("USE_SQLITE", "").lower() in {"1", "true", "yes", "on"}
SQLITE_PATH = Path(os.getenv("SQLITE_PATH", str(_PROJECT_ROOT / ".data" / "llm_monitoring.db")))


def _use_sqlite() -> bool:
    if USE_SQLITE:
        return True
    return not DATABASE_URL or DATABASE_URL.startswith("sqlite:")


def get_connection() -> Any:
    if _use_sqlite():
        SQLITE_PATH.parent.mkdir(parents=True, exist_ok=True)
        conn = sqlite3.connect(str(SQLITE_PATH), check_same_thread=False)
        conn.row_factory = sqlite3.Row
        return conn
    import psycopg2
    from psycopg2.extras import RealDictCursor

    return psycopg2.connect(DATABASE_URL, cursor_factory=RealDictCursor)


@contextmanager
def db_cursor() -> Iterator[Any]:
    conn = get_connection()
    try:
        if _use_sqlite():
            cur = conn.cursor()
        else:
            cur = conn.cursor()
        yield cur
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_schema() -> None:
    """Apply schema + seed (SQLite inline; PostgreSQL from SQL files)."""
    if _use_sqlite():
        _init_sqlite()
        return
    schema = (_PROJECT_ROOT / "db" / "schema.sql").read_text(encoding="utf-8")
    seed = (_PROJECT_ROOT / "db" / "seed.sql").read_text(encoding="utf-8")
    with db_cursor() as cur:
        cur.execute(schema)
        cur.execute(seed)


def _init_sqlite() -> None:
    with db_cursor() as cur:
        cur.executescript(
            """
            CREATE TABLE IF NOT EXISTS teams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS projects (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                team_id INTEGER NOT NULL REFERENCES teams(id),
                name TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                UNIQUE (team_id, name)
            );
            CREATE TABLE IF NOT EXISTS api_keys (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                key_id TEXT NOT NULL UNIQUE,
                secret_preview TEXT NOT NULL,
                team_id INTEGER NOT NULL REFERENCES teams(id),
                project_id INTEGER NOT NULL REFERENCES projects(id),
                user_name TEXT,
                model TEXT NOT NULL,
                token_limit INTEGER NOT NULL DEFAULT 0,
                tokens_used INTEGER NOT NULL DEFAULT 0,
                status TEXT NOT NULL DEFAULT 'active',
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                request_count INTEGER NOT NULL DEFAULT 0,
                avg_latency_ms REAL NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL DEFAULT (datetime('now')),
                updated_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS usage_events (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                api_key_id INTEGER NOT NULL REFERENCES api_keys(id),
                team_name TEXT NOT NULL,
                project_name TEXT NOT NULL,
                model TEXT NOT NULL,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                latency_ms REAL NOT NULL DEFAULT 0,
                request_id TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE TABLE IF NOT EXISTS request_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                request_id TEXT NOT NULL,
                api_key_id INTEGER REFERENCES api_keys(id),
                team_name TEXT,
                project_name TEXT,
                model TEXT NOT NULL,
                status TEXT NOT NULL,
                prompt_hash TEXT,
                prompt_preview TEXT,
                prompt_text TEXT,
                latency_ms REAL NOT NULL DEFAULT 0,
                prompt_tokens INTEGER NOT NULL DEFAULT 0,
                completion_tokens INTEGER NOT NULL DEFAULT 0,
                total_tokens INTEGER NOT NULL DEFAULT 0,
                tokens_per_second REAL,
                reason TEXT,
                error_message TEXT,
                created_at TEXT NOT NULL DEFAULT (datetime('now'))
            );
            CREATE INDEX IF NOT EXISTS idx_request_logs_created ON request_logs(created_at DESC);
            """
        )
    _ensure_sqlite_user_name_column()
    _seed_sqlite()


def _ensure_sqlite_user_name_column() -> None:
    with db_cursor() as cur:
        cur.execute("PRAGMA table_info(api_keys)")
        columns = {row[1] for row in cur.fetchall()}
        if "user_name" not in columns:
            cur.execute("ALTER TABLE api_keys ADD COLUMN user_name TEXT")
        cur.execute(
            """
            UPDATE api_keys
            SET user_name = (
                SELECT projects.name
                FROM projects
                WHERE projects.id = api_keys.project_id
            )
            WHERE user_name IS NULL OR user_name = ''
            """
        )


def _seed_sqlite() -> None:
    teams = ["Team Alpha", "Team Beta", "Team Gamma", "Team Delta"]
    projects = [
        ("Team Alpha", "Project A"),
        ("Team Beta", "Project B"),
        ("Team Gamma", "Project C"),
        ("Team Delta", "Project D"),
    ]
    keys = [
        (
            "tinyllama-key-1",
            "sk-tiny-A-****",
            "Team Alpha",
            "Project A",
            "tinyllama",
            10_000_000,
            16_977,
            "active",
            12_450,
            4_530,
            16_980,
            142,
            312.5,
        ),
        (
            "tinyllama-key-2",
            "sk-tiny-B-****",
            "Team Beta",
            "Project B",
            "tinyllama",
            5_001_000,
            0,
            "disabled",
            0,
            0,
            0,
            0,
            0,
        ),
        (
            "phi3-key-1",
            "sk-phi3-C-****",
            "Team Gamma",
            "Project C",
            "phi3:mini",
            100_000,
            8_420,
            "active",
            6_100,
            2_320,
            8_420,
            89,
            428.2,
        ),
        (
            "phi3-key-2",
            "sk-phi3-D-****",
            "Team Delta",
            "Project D",
            "phi3:mini",
            10_000_000,
            125_500,
            "active",
            98_200,
            27_200,
            125_400,
            1_204,
            385.7,
        ),
    ]
    with db_cursor() as cur:
        for name in teams:
            cur.execute(
                "INSERT OR IGNORE INTO teams (name) VALUES (?)",
                (name,),
            )
        for team_name, project_name in projects:
            cur.execute("SELECT id FROM teams WHERE name = ?", (team_name,))
            team_row = cur.fetchone()
            if not team_row:
                continue
            cur.execute(
                "INSERT OR IGNORE INTO projects (team_id, name) VALUES (?, ?)",
                (team_row[0], project_name),
            )
        for row in keys:
            (
                key_id,
                secret_preview,
                team_name,
                project_name,
                model,
                token_limit,
                tokens_used,
                status,
                prompt_tokens,
                completion_tokens,
                total_tokens,
                request_count,
                avg_latency_ms,
            ) = row
            cur.execute("SELECT id FROM teams WHERE name = ?", (team_name,))
            team_row = cur.fetchone()
            cur.execute(
                "SELECT id FROM projects WHERE team_id = ? AND name = ?",
                (team_row[0], project_name),
            )
            project_row = cur.fetchone()
            cur.execute(
                """
                INSERT INTO api_keys (
                    key_id, secret_preview, team_id, project_id, user_name, model,
                    token_limit, tokens_used, status,
                    prompt_tokens, completion_tokens, total_tokens,
                    request_count, avg_latency_ms
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(key_id) DO UPDATE SET
                    user_name=COALESCE(NULLIF(api_keys.user_name, ''), excluded.user_name),
                    tokens_used=excluded.tokens_used,
                    prompt_tokens=excluded.prompt_tokens,
                    completion_tokens=excluded.completion_tokens,
                    total_tokens=excluded.total_tokens,
                    request_count=excluded.request_count,
                    avg_latency_ms=excluded.avg_latency_ms,
                    status=excluded.status,
                    updated_at=datetime('now')
                """,
                (
                    key_id,
                    secret_preview,
                    team_row[0],
                    project_row[0],
                    project_name,
                    model,
                    token_limit,
                    tokens_used,
                    status,
                    prompt_tokens,
                    completion_tokens,
                    total_tokens,
                    request_count,
                    avg_latency_ms,
                ),
            )
        _seed_usage_events(cur)


def _seed_usage_events(cur: Any) -> None:
    """Sample usage_events so Usage History / Top Users tabs have data on first load."""
    samples = [
        ("tinyllama-key-1", "Team Alpha", "Project A", "tinyllama", 120, 45, 165, 280.0),
        ("phi3-key-1", "Team Gamma", "Project C", "phi3:mini", 90, 30, 120, 410.0),
        ("phi3-key-2", "Team Delta", "Project D", "phi3:mini", 200, 80, 280, 360.0),
    ]
    for key_id, team, project, model, pt, ct, total, lat in samples:
        cur.execute("SELECT id FROM api_keys WHERE key_id = ?", (key_id,))
        row = cur.fetchone()
        if not row:
            continue
        cur.execute(
            """
            INSERT INTO usage_events (
                api_key_id, team_name, project_name, model,
                prompt_tokens, completion_tokens, total_tokens, latency_ms
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (row[0], team, project, model, pt, ct, total, lat),
        )
