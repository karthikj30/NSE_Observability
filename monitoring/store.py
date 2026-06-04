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
            SELECT k.key_id, k.model, k.status, k.token_limit, k.tokens_used,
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
            "model": row[1],
            "status": row[2],
            "token_limit": row[3],
            "tokens_used": row[4],
            "team": row[5],
            "project": row[6],
        }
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
            t.name AS team, p.name AS project, k.model,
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
