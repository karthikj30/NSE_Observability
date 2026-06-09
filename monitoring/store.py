"""Usage recording and aggregate queries for API keys, teams, projects, and models."""

from __future__ import annotations

from typing import Any

from monitoring.db import db_cursor, init_schema
from monitoring.infra import read_infra_metrics

# Maps LiteLLM / request headers to seeded key_id rows.
API_KEY_ALIASES = {
    "sk-tiny-a-1": "tinyllama-key-1",
    "sk-tiny-b-2": "tinyllama-key-2",
    "sk-phi3-c-1": "phi3-key-1",
    "sk-phi3-d-2": "phi3-key-2",
    "tinyllama-key-1": "tinyllama-key-1",
    "tinyllama-key-2": "tinyllama-key-2",
    "phi3-key-1": "phi3-key-1",
    "phi3-key-2": "phi3-key-2",
}

# Virtual keys used in curl / exporter (Project A–D).
API_KEY_SECRETS = {
    "tinyllama-key-1": "sk-tiny-A-1",
    "tinyllama-key-2": "sk-tiny-B-2",
    "phi3-key-1": "sk-phi3-C-1",
    "phi3-key-2": "sk-phi3-D-2",
}

PROJECT_TRAFFIC = [
    {"api_key": "sk-tiny-A-1", "model": "tinyllama", "project": "Project A"},
    {"api_key": "sk-tiny-B-2", "model": "tinyllama", "project": "Project B"},
    {"api_key": "sk-phi3-C-1", "model": "phi3:mini", "project": "Project C"},
    {"api_key": "sk-phi3-D-2", "model": "phi3:mini", "project": "Project D"},
]


def ensure_db() -> None:
    init_schema()


def resolve_key_id(raw_key: str | None) -> str | None:
    if not raw_key:
        return None
    normalized = raw_key.strip().lower()
    return API_KEY_ALIASES.get(normalized, raw_key.strip())


def _ph() -> str:
    return "?" if _is_sqlite() else "%s"


def get_key_metadata(api_key: str) -> dict[str, Any] | None:
    key_id = resolve_key_id(api_key)
    if not key_id:
        return None
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(
            f"""
            SELECT k.key_id, k.user_name, k.model, k.status, k.token_limit, k.tokens_used,
                   t.name AS team, p.name AS project
            FROM api_keys k
            JOIN teams t ON t.id = k.team_id
            JOIN projects p ON p.id = k.project_id
            WHERE k.key_id = {ph}
            """,
            (key_id,),
        )
        row = cur.fetchone()
    if not row:
        return None
    if hasattr(row, "keys"):
        data = dict(row)
    else:
        data = {
            "key_id": row[0],
            "user_name": row[1],
            "model": row[2],
            "status": row[3],
            "token_limit": row[4],
            "tokens_used": row[5],
            "team": row[6],
            "project": row[7],
        }
    data["user_name"] = data.get("user_name") or data.get("project") or ""
    data["api_secret"] = API_KEY_SECRETS.get(data["key_id"], "")
    return data


def validate_request(api_key: str | None, model: str) -> tuple[bool, str, dict[str, Any] | None]:
    if not api_key:
        return True, "", None
    meta = get_key_metadata(api_key)
    if not meta:
        return False, "unknown_api_key", None
    if meta["status"] != "active":
        return False, "api_key_disabled", meta
    if meta["model"] != model:
        return False, "model_mismatch", meta
    if int(meta.get("tokens_used") or 0) >= int(meta.get("token_limit") or 0):
        return False, "token_limit_exceeded", meta
    return True, "", meta


def record_usage(
    *,
    api_key: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
    request_id: str | None = None,
) -> dict[str, Any] | None:
    key_id = resolve_key_id(api_key)
    if not key_id:
        return None

    meta = get_key_metadata(api_key)
    if meta and meta["status"] != "active":
        return None

    total = int(prompt_tokens or 0) + int(completion_tokens or 0)
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(
            f"""
            SELECT k.id, k.key_id, t.name AS team_name, p.name AS project_name
            FROM api_keys k
            JOIN teams t ON t.id = k.team_id
            JOIN projects p ON p.id = k.project_id
            WHERE k.key_id = {ph}
            """,
            (key_id,),
        )
        row = cur.fetchone()
        if not row:
            return None

        api_key_db_id = row[0] if isinstance(row, tuple) else row["id"]
        team_name = row[2] if isinstance(row, tuple) else row["team_name"]
        project_name = row[3] if isinstance(row, tuple) else row["project_name"]

        cur.execute(
            f"""
            INSERT INTO usage_events (
                api_key_id, team_name, project_name, model,
                prompt_tokens, completion_tokens, total_tokens, latency_ms, request_id
            ) VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph})
            """,
            (
                api_key_db_id,
                team_name,
                project_name,
                model,
                prompt_tokens,
                completion_tokens,
                total,
                latency_ms,
                request_id,
            ),
        )
        updated_at_expr = "datetime('now')" if _is_sqlite() else "NOW()"
        cur.execute(
            f"""
            UPDATE api_keys SET
                prompt_tokens = prompt_tokens + {ph},
                completion_tokens = completion_tokens + {ph},
                total_tokens = total_tokens + {ph},
                tokens_used = tokens_used + {ph},
                request_count = request_count + 1,
                avg_latency_ms = CASE
                    WHEN request_count = 0 THEN {ph}
                    ELSE (avg_latency_ms * request_count + {ph}) / (request_count + 1)
                END,
                updated_at = {updated_at_expr}
            WHERE key_id = {ph}
            """,
            (
                prompt_tokens,
                completion_tokens,
                total,
                total,
                latency_ms,
                latency_ms,
                key_id,
            ),
        )
    return {"key_id": key_id, "team": team_name, "project": project_name, "model": model}


def _is_sqlite() -> bool:
    from monitoring.db import _use_sqlite

    return _use_sqlite()


def _row_to_dict(row: Any) -> dict[str, Any]:
    if hasattr(row, "keys"):
        return dict(row)
    cols = [
        "id",
        "key_id",
        "secret_preview",
        "team",
        "project",
        "user_name",
        "model",
        "token_limit",
        "tokens_used",
        "status",
        "prompt_tokens",
        "completion_tokens",
        "total_tokens",
        "request_count",
        "avg_latency_ms",
    ]
    return dict(zip(cols, row))


def list_api_keys() -> list[dict[str, Any]]:
    infra = read_infra_metrics()
    query = """
        SELECT
            k.id, k.key_id, k.secret_preview,
            t.name AS team, p.name AS project, k.user_name, k.model,
            k.token_limit, k.tokens_used, k.status,
            k.prompt_tokens, k.completion_tokens, k.total_tokens,
            k.request_count, k.avg_latency_ms
        FROM api_keys k
        JOIN teams t ON t.id = k.team_id
        JOIN projects p ON p.id = k.project_id
        ORDER BY k.id
    """
    with db_cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()

    result = []
    for row in rows:
        item = _row_to_dict(row)
        item["user_name"] = item.get("user_name") or item.get("project") or ""
        limit = int(item.get("token_limit") or 0)
        used = int(item.get("tokens_used") or 0)
        item["remaining"] = max(limit - used, 0)
        item["gpu_usage_percent"] = infra["gpu_usage_percent"]
        item["gpu_temp_celsius"] = infra["gpu_temp_celsius"]
        item["cpu_usage_percent"] = infra["cpu_usage_percent"]
        item["ram_usage_percent"] = infra.get("ram_usage_percent", 0)
        item["latency_ms"] = round(float(item.get("avg_latency_ms") or 0), 1)
        item["api_secret"] = API_KEY_SECRETS.get(item.get("key_id", ""), item.get("secret_preview", ""))
        result.append(item)
    return result


def add_token_limit(key_id: str, amount: int) -> dict[str, Any] | None:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(
            f"UPDATE api_keys SET token_limit = token_limit + {ph} WHERE key_id = {ph}",
            (int(amount), key_id),
        )
        if cur.rowcount == 0:
            return None
    return get_key_metadata(key_id) or {"key_id": key_id}


def toggle_key_status(key_id: str) -> dict[str, Any] | None:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"SELECT status FROM api_keys WHERE key_id = {ph}", (key_id,))
        row = cur.fetchone()
        if not row:
            return None
        current = row[0] if isinstance(row, tuple) else row["status"]
        new_status = "disabled" if current == "active" else "active"
        updated = "datetime('now')" if _is_sqlite() else "NOW()"
        cur.execute(
            f"UPDATE api_keys SET status = {ph}, updated_at = {updated} WHERE key_id = {ph}",
            (new_status, key_id),
        )
    return get_key_metadata(key_id)


def reset_key_usage(key_id: str) -> dict[str, Any] | None:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"SELECT id FROM api_keys WHERE key_id = {ph}", (key_id,))
        row = cur.fetchone()
        if not row:
            return None
        db_id = row[0] if isinstance(row, tuple) else row["id"]
        cur.execute(f"DELETE FROM usage_events WHERE api_key_id = {ph}", (db_id,))
        updated = "datetime('now')" if _is_sqlite() else "NOW()"
        cur.execute(
            f"""
            UPDATE api_keys SET
                tokens_used = 0, prompt_tokens = 0, completion_tokens = 0,
                total_tokens = 0, request_count = 0, avg_latency_ms = 0,
                updated_at = {updated}
            WHERE key_id = {ph}
            """,
            (key_id,),
        )
    secret = API_KEY_SECRETS.get(key_id, key_id)
    return get_key_metadata(secret)


def delete_api_key(key_id: str) -> bool:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"DELETE FROM api_keys WHERE key_id = {ph}", (key_id,))
        return cur.rowcount > 0


def aggregate_usage(group_by: str) -> list[dict[str, Any]]:
    column = {"team": "team_name", "project": "project_name", "model": "model"}.get(
        group_by, "team_name"
    )
    query = f"""
        SELECT {column} AS name,
               SUM(prompt_tokens) AS prompt_tokens,
               SUM(completion_tokens) AS completion_tokens,
               SUM(total_tokens) AS total_tokens,
               COUNT(*) AS request_count,
               AVG(latency_ms) AS avg_latency_ms
        FROM usage_events
        GROUP BY {column}
        ORDER BY total_tokens DESC
    """
    with db_cursor() as cur:
        cur.execute(query)
        rows = cur.fetchall()
    out = []
    for row in rows:
        if hasattr(row, "keys"):
            out.append(dict(row))
        else:
            out.append(
                {
                    "name": row[0],
                    "prompt_tokens": row[1],
                    "completion_tokens": row[2],
                    "total_tokens": row[3],
                    "request_count": row[4],
                    "avg_latency_ms": round(row[5] or 0, 1),
                }
            )
    return out


def recent_usage(limit: int = 20) -> list[dict[str, Any]]:
    ph = "?" if _is_sqlite() else "%s"
    query = f"""
        SELECT e.created_at, k.key_id, e.team_name, e.project_name, e.model,
               e.prompt_tokens, e.completion_tokens, e.total_tokens,
               e.latency_ms, e.request_id
        FROM usage_events e
        JOIN api_keys k ON k.id = e.api_key_id
        ORDER BY e.id DESC
        LIMIT {ph}
    """
    with db_cursor() as cur:
        cur.execute(query, (limit,))
        rows = cur.fetchall()
    out = []
    for row in rows:
        if hasattr(row, "keys"):
            out.append(dict(row))
        else:
            out.append(
                {
                    "created_at": row[0],
                    "key_id": row[1],
                    "team_name": row[2],
                    "project_name": row[3],
                    "model": row[4],
                    "prompt_tokens": row[5],
                    "completion_tokens": row[6],
                    "total_tokens": row[7],
                    "latency_ms": row[8],
                    "request_id": row[9],
                }
            )
    return out


def today_usage_summary() -> dict[str, int]:
    if _is_sqlite():
        query = """
            SELECT COUNT(*) AS request_count,
                   COALESCE(SUM(total_tokens), 0) AS total_tokens
            FROM usage_events
            WHERE date(created_at) = date('now')
        """
    else:
        query = """
            SELECT COUNT(*) AS request_count,
                   COALESCE(SUM(total_tokens), 0) AS total_tokens
            FROM usage_events
            WHERE created_at >= CURRENT_DATE
        """
    with db_cursor() as cur:
        cur.execute(query)
        row = cur.fetchone()
    if not row:
        return {"request_count": 0, "total_tokens": 0}
    if hasattr(row, "keys"):
        return {
            "request_count": int(row["request_count"] or 0),
            "total_tokens": int(row["total_tokens"] or 0),
        }
    return {"request_count": int(row[0] or 0), "total_tokens": int(row[1] or 0)}


# --- Teams & projects CRUD ---


def list_teams() -> list[dict[str, Any]]:
    with db_cursor() as cur:
        cur.execute(
            """
            SELECT t.id, t.name, t.created_at,
                   COUNT(DISTINCT p.id) AS project_count,
                   COUNT(DISTINCT k.id) AS key_count
            FROM teams t
            LEFT JOIN projects p ON p.team_id = t.id
            LEFT JOIN api_keys k ON k.team_id = t.id
            GROUP BY t.id, t.name, t.created_at
            ORDER BY t.name
            """
        )
        rows = cur.fetchall()
    return [dict(r) if hasattr(r, "keys") else {"id": r[0], "name": r[1], "created_at": r[2], "project_count": r[3], "key_count": r[4]} for r in rows]


def create_team(name: str) -> dict[str, Any]:
    ph = _ph()
    with db_cursor() as cur:
        if _is_sqlite():
            cur.execute(f"INSERT OR IGNORE INTO teams (name) VALUES ({ph})", (name.strip(),))
            cur.execute(f"SELECT id, name, created_at FROM teams WHERE name = {ph}", (name.strip(),))
        else:
            cur.execute(
                f"INSERT INTO teams (name) VALUES ({ph}) ON CONFLICT (name) DO NOTHING RETURNING id, name, created_at",
                (name.strip(),),
            )
        row = cur.fetchone()
    if not row:
        with db_cursor() as cur:
            cur.execute(f"SELECT id, name, created_at FROM teams WHERE name = {ph}", (name.strip(),))
            row = cur.fetchone()
    if hasattr(row, "keys"):
        return dict(row)
    return {"id": row[0], "name": row[1], "created_at": row[2]}


def update_team(team_id: int, name: str) -> dict[str, Any] | None:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"UPDATE teams SET name = {ph} WHERE id = {ph}", (name.strip(), team_id))
        if cur.rowcount == 0:
            return None
        cur.execute(f"SELECT id, name, created_at FROM teams WHERE id = {ph}", (team_id,))
        row = cur.fetchone()
    if not row:
        return None
    return dict(row) if hasattr(row, "keys") else {"id": row[0], "name": row[1], "created_at": row[2]}


def delete_team(team_id: int) -> bool:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"DELETE FROM teams WHERE id = {ph}", (team_id,))
        return cur.rowcount > 0


def list_projects(team_id: int | None = None) -> list[dict[str, Any]]:
    ph = _ph()
    if team_id is not None:
        query = f"""
            SELECT p.id, p.team_id, t.name AS team_name, p.name, p.created_at,
                   COUNT(k.id) AS key_count
            FROM projects p
            JOIN teams t ON t.id = p.team_id
            LEFT JOIN api_keys k ON k.project_id = p.id
            WHERE p.team_id = {ph}
            GROUP BY p.id, p.team_id, t.name, p.name, p.created_at
            ORDER BY t.name, p.name
        """
        params: tuple = (team_id,)
    else:
        query = """
            SELECT p.id, p.team_id, t.name AS team_name, p.name, p.created_at,
                   COUNT(k.id) AS key_count
            FROM projects p
            JOIN teams t ON t.id = p.team_id
            LEFT JOIN api_keys k ON k.project_id = p.id
            GROUP BY p.id, p.team_id, t.name, p.name, p.created_at
            ORDER BY t.name, p.name
        """
        params = ()
    with db_cursor() as cur:
        cur.execute(query, params)
        rows = cur.fetchall()
    out = []
    for row in rows:
        if hasattr(row, "keys"):
            out.append(dict(row))
        else:
            out.append(
                {
                    "id": row[0],
                    "team_id": row[1],
                    "team_name": row[2],
                    "name": row[3],
                    "created_at": row[4],
                    "key_count": row[5],
                }
            )
    return out


def create_project(team_id: int, name: str) -> dict[str, Any] | None:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"SELECT id FROM teams WHERE id = {ph}", (team_id,))
        if not cur.fetchone():
            return None
        if _is_sqlite():
            cur.execute(
                f"INSERT OR IGNORE INTO projects (team_id, name) VALUES ({ph}, {ph})",
                (team_id, name.strip()),
            )
            cur.execute(
                f"""
                SELECT p.id, p.team_id, t.name AS team_name, p.name, p.created_at
                FROM projects p JOIN teams t ON t.id = p.team_id
                WHERE p.team_id = {ph} AND p.name = {ph}
                """,
                (team_id, name.strip()),
            )
        else:
            cur.execute(
                f"""
                INSERT INTO projects (team_id, name) VALUES ({ph}, {ph})
                ON CONFLICT (team_id, name) DO NOTHING
                RETURNING id, team_id, name, created_at
                """,
                (team_id, name.strip()),
            )
        row = cur.fetchone()
        if not row:
            return None
        if hasattr(row, "keys"):
            data = dict(row)
            if "team_name" not in data:
                cur.execute(f"SELECT name FROM teams WHERE id = {ph}", (data["team_id"],))
                t = cur.fetchone()
                data["team_name"] = t["name"] if hasattr(t, "keys") else t[0]
            return data
        return {"id": row[0], "team_id": row[1], "name": row[2], "created_at": row[3]}


def update_project(project_id: int, name: str) -> dict[str, Any] | None:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"UPDATE projects SET name = {ph} WHERE id = {ph}", (name.strip(), project_id))
        if cur.rowcount == 0:
            return None
        cur.execute(
            f"""
            SELECT p.id, p.team_id, t.name AS team_name, p.name, p.created_at
            FROM projects p JOIN teams t ON t.id = p.team_id
            WHERE p.id = {ph}
            """,
            (project_id,),
        )
        row = cur.fetchone()
    return dict(row) if row and hasattr(row, "keys") else None


def delete_project(project_id: int) -> bool:
    ph = _ph()
    with db_cursor() as cur:
        cur.execute(f"DELETE FROM projects WHERE id = {ph}", (project_id,))
        return cur.rowcount > 0


def create_api_key(
    *,
    team_id: int,
    project_id: int,
    model: str,
    user_name: str | None = None,
    token_limit: int = 1_000_000,
    key_id: str | None = None,
    api_secret: str | None = None,
) -> dict[str, Any] | None:
    import secrets
    import uuid

    ph = _ph()
    key_id = (key_id or f"key-{uuid.uuid4().hex[:12]}").strip()
    api_secret = (api_secret or f"sk-{secrets.token_hex(8)}").strip()
    secret_preview = api_secret[:8] + "****" if len(api_secret) > 8 else api_secret + "****"
    user_name = (user_name or "").strip()

    with db_cursor() as cur:
        cur.execute(
            f"""
            SELECT p.id FROM projects p
            JOIN teams t ON t.id = p.team_id
            WHERE p.id = {ph} AND t.id = {ph}
            """,
            (project_id, team_id),
        )
        if not cur.fetchone():
            return None
        cur.execute(
            f"""
            INSERT INTO api_keys (
                key_id, secret_preview, team_id, project_id, user_name, model, token_limit, status
            ) VALUES ({ph}, {ph}, {ph}, {ph}, {ph}, {ph}, {ph}, 'active')
            """,
            (key_id, secret_preview, team_id, project_id, user_name, model.strip(), int(token_limit)),
        )
    API_KEY_SECRETS[key_id] = api_secret
    API_KEY_ALIASES[api_secret.lower()] = key_id
    API_KEY_ALIASES[key_id] = key_id
    meta = get_key_metadata(api_secret)
    if meta:
        meta["api_secret"] = api_secret
    return meta


def record_request_log(
    *,
    request_id: str,
    model: str,
    status: str,
    prompt: str = "",
    prompt_hash: str = "",
    prompt_preview: str = "",
    latency_ms: float = 0,
    prompt_tokens: int = 0,
    completion_tokens: int = 0,
    tokens_per_second: float | None = None,
    reason: str = "",
    error: str = "",
    api_key: str | None = None,
    team: str | None = None,
    project: str | None = None,
) -> dict[str, Any] | None:
    total = int(prompt_tokens or 0) + int(completion_tokens or 0)
    api_key_db_id = None
    team_name = team
    project_name = project

    if api_key:
        meta = get_key_metadata(api_key)
        if meta:
            team_name = team_name or meta.get("team")
            project_name = project_name or meta.get("project")
            ph = _ph()
            with db_cursor() as cur:
                cur.execute(f"SELECT id FROM api_keys WHERE key_id = {ph}", (meta["key_id"],))
                row = cur.fetchone()
                if row:
                    api_key_db_id = row[0] if isinstance(row, tuple) else row["id"]

    ph = _ph()
    with db_cursor() as cur:
        cur.execute(
            f"""
            INSERT INTO request_logs (
                request_id, api_key_id, team_name, project_name, model, status,
                prompt_hash, prompt_preview, prompt_text,
                latency_ms, prompt_tokens, completion_tokens, total_tokens,
                tokens_per_second, reason, error_message
            ) VALUES (
                {ph}, {ph}, {ph}, {ph}, {ph}, {ph},
                {ph}, {ph}, {ph},
                {ph}, {ph}, {ph}, {ph},
                {ph}, {ph}, {ph}
            )
            """,
            (
                request_id,
                api_key_db_id,
                team_name,
                project_name,
                model,
                status,
                prompt_hash,
                prompt_preview,
                prompt,
                latency_ms,
                prompt_tokens,
                completion_tokens,
                total,
                tokens_per_second,
                reason or None,
                error or None,
            ),
        )
    return {
        "request_id": request_id,
        "model": model,
        "status": status,
        "team": team_name,
        "project": project_name,
    }


def list_request_logs(
    limit: int = 50,
    *,
    team: str | None = None,
    project: str | None = None,
    model: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    ph = _ph()
    clauses = []
    params: list[Any] = []
    if team:
        clauses.append(f"team_name = {ph}")
        params.append(team)
    if project:
        clauses.append(f"project_name = {ph}")
        params.append(project)
    if model:
        clauses.append(f"model = {ph}")
        params.append(model)
    if status:
        clauses.append(f"status = {ph}")
        params.append(status)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    query = f"""
        SELECT r.created_at AS timestamp, r.request_id, r.model, r.status,
               r.prompt_hash, r.prompt_preview, r.prompt_text AS prompt,
               r.latency_ms, r.prompt_tokens, r.completion_tokens, r.total_tokens,
               r.tokens_per_second, r.reason, r.error_message AS error,
               r.team_name, r.project_name, k.key_id
        FROM request_logs r
        LEFT JOIN api_keys k ON k.id = r.api_key_id
        {where}
        ORDER BY r.id DESC
        LIMIT {ph}
    """
    params.append(limit)
    with db_cursor() as cur:
        cur.execute(query, tuple(params))
        rows = cur.fetchall()
    return [dict(r) if hasattr(r, "keys") else {} for r in rows]


def prompt_stats_from_db(limit: int = 50) -> list[dict[str, Any]]:
    ph = _ph()
    query = f"""
        SELECT model, prompt_hash,
               MAX(prompt_preview) AS prompt_preview,
               MAX(prompt_text) AS prompt,
               COUNT(*) AS count,
               SUM(CASE WHEN status = 'success' THEN 1 ELSE 0 END) AS success_count,
               SUM(CASE WHEN status = 'failure' THEN 1 ELSE 0 END) AS failure_count,
               AVG(latency_ms) AS avg_latency_ms,
               MAX(latency_ms) AS max_latency_ms,
               SUM(prompt_tokens) AS total_prompt_tokens,
               SUM(completion_tokens) AS total_completion_tokens,
               SUM(total_tokens) AS total_tokens,
               MAX(created_at) AS last_seen
        FROM request_logs
        WHERE prompt_hash IS NOT NULL AND prompt_hash != ''
        GROUP BY model, prompt_hash
        ORDER BY avg_latency_ms DESC
        LIMIT {ph}
    """
    with db_cursor() as cur:
        cur.execute(query, (limit,))
        rows = cur.fetchall()
    out = []
    for row in rows:
        if hasattr(row, "keys"):
            item = dict(row)
        else:
            item = {
                "model": row[0],
                "prompt_hash": row[1],
                "prompt_preview": row[2],
                "prompt": row[3],
                "count": row[4],
                "success_count": row[5],
                "failure_count": row[6],
                "avg_latency_ms": row[7],
                "max_latency_ms": row[8],
                "total_prompt_tokens": row[9],
                "total_completion_tokens": row[10],
                "total_tokens": row[11],
                "last_seen": row[12],
            }
        item["avg_latency_ms"] = round(float(item.get("avg_latency_ms") or 0), 1)
        item["max_latency_ms"] = round(float(item.get("max_latency_ms") or 0), 1)
        out.append(item)
    return out


def db_backend_label() -> str:
    from monitoring.db import _use_sqlite

    return "sqlite" if _use_sqlite() else "postgresql"
