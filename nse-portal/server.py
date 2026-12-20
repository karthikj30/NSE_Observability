#!/usr/bin/env python3
"""NSE portal: static UI, usage API, Prometheus metrics, Grafana reverse proxy."""

from __future__ import annotations

import json
import os
import sys
from datetime import date, datetime
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse

# Allow imports from repo root (monitoring package).
_ROOT = Path(__file__).resolve().parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

import http.client  # noqa: E402
import re  # noqa: E402

try:
    from prometheus_client import CONTENT_TYPE_LATEST, generate_latest  # noqa: E402

    from monitoring.metrics import observe_api_key_request, sync_metrics_from_db  # noqa: E402

    _METRICS_ENABLED = True
except ImportError:
    CONTENT_TYPE_LATEST = "text/plain"
    generate_latest = None
    observe_api_key_request = lambda **_kwargs: None  # noqa: E731
    sync_metrics_from_db = lambda: None  # noqa: E731
    _METRICS_ENABLED = False
from monitoring.infra import read_infra_metrics  # noqa: E402
from monitoring.db import DATABASE_URL, SQLITE_PATH, _use_sqlite, db_cursor  # noqa: E402
from monitoring.observability import (  # noqa: E402
    build_executive_overview,
    build_intelligence_payload,
    build_summary,
    fetch_exporter_requests,
)
from monitoring.store import (  # noqa: E402
    add_token_limit,
    aggregate_usage,
    create_api_key,
    create_project,
    create_team,
    db_backend_label,
    delete_api_key,
    delete_project,
    delete_team,
    ensure_db,
    list_api_keys,
    list_projects,
    list_request_logs,
    list_teams,
    prompt_stats_from_db,
    recent_usage,
    record_request_log,
    record_usage,
    reset_key_usage,
    toggle_key_status,
    update_project,
    update_team,
)

KEY_ACTION_RE = re.compile(r"^/api/keys/([^/]+)/(add-tokens|toggle|reset)$")
DELETE_KEY_RE = re.compile(r"^/api/keys/([^/]+)$")
TEAM_ID_RE = re.compile(r"^/api/teams/(\d+)$")
PROJECT_ID_RE = re.compile(r"^/api/projects/(\d+)$")

GRAFANA_HOST = os.getenv("GRAFANA_HOST", "127.0.0.1")
GRAFANA_PORT = int(os.getenv("GRAFANA_PORT", "3000"))
PROMETHEUS_HOST = os.getenv("PROMETHEUS_HOST", "127.0.0.1")
PROMETHEUS_PORT = int(os.getenv("PROMETHEUS_PORT", "9090"))
PORT = int(os.getenv("NSE_PORTAL_PORT", "3080"))
BIND_HOST = os.getenv("NSE_BIND_HOST", "0.0.0.0")
PUBLIC_HOST = os.getenv("NSE_PUBLIC_HOST", "localhost:3080")
PORTAL_ROOT = Path(__file__).resolve().parent
GRAFANA_PREFIX = "/grafana"
BASE_TAG = b'<base href="/grafana/">'


def _json_default(value: object) -> str:
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    return str(value)
DASHBOARD_DIRS = (
    _ROOT / "grafana" / "dashboards",
    _ROOT / ".data" / "grafana" / "dashboards",
)
MODEL_EXPR_RE = re.compile(r'model\s*(?:=|=~)\s*"([^"$]+)"')
MODEL_TAG_EXCLUDES = {
    "api-keys",
    "llm",
    "multi-model",
    "nse",
    "ollama",
    "per-model",
}
DATABASE_TABLES = {
    "teams": {"label": "Teams", "order": "id DESC"},
    "projects": {"label": "Projects", "order": "id DESC"},
    "api_keys": {"label": "API Keys / Users", "order": "id DESC"},
    "usage_events": {"label": "Usage History", "order": "id DESC"},
    "request_logs": {"label": "Recent Prompts / Request Logs", "order": "id DESC"},
}

HOP_BY_HOP = frozenset(
    {
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailers",
        "transfer-encoding",
        "upgrade",
    }
)

LOCATION_RE = re.compile(
    r"^https?://(?:localhost|127\.0\.0\.1):3000(/.*)?$",
    re.IGNORECASE,
)


def _fetch_http_json(host: str, port: int, path: str, timeout: int = 4) -> object | None:
    conn = http.client.HTTPConnection(host, port, timeout=timeout)
    try:
        conn.request("GET", path)
        resp = conn.getresponse()
        body = resp.read()
        if resp.status != 200:
            return None
        return json.loads(body.decode("utf-8"))
    except Exception:
        return None
    finally:
        conn.close()


def _is_model_candidate(value: object) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text:
        return False
    lowered = text.lower()
    if lowered in MODEL_TAG_EXCLUDES or text in {"$__all", "$model", ".*", "All"}:
        return False
    if text.startswith("$") or any(ch.isspace() for ch in text):
        return False
    return bool(re.match(r"^[A-Za-z0-9][A-Za-z0-9._:/@+-]*$", text))


def _add_model(models: dict[str, str], value: object) -> None:
    if _is_model_candidate(value):
        text = str(value).strip()
        models.setdefault(text.lower(), text)


def _extract_dashboard_models(obj: object, models: dict[str, str]) -> None:
    if isinstance(obj, dict):
        for key, value in obj.items():
            if key == "expr" and isinstance(value, str):
                for match in MODEL_EXPR_RE.finditer(value):
                    _add_model(models, match.group(1))
            elif key == "tags" and isinstance(value, list):
                for tag in value:
                    _add_model(models, tag)
            _extract_dashboard_models(value, models)
    elif isinstance(obj, list):
        for item in obj:
            _extract_dashboard_models(item, models)


def _models_from_grafana_api(models: dict[str, str]) -> bool:
    search = _fetch_http_json(GRAFANA_HOST, GRAFANA_PORT, "/api/search?query=LLM")
    if not isinstance(search, list):
        return False
    found = False
    for item in search:
        if not isinstance(item, dict) or item.get("type") != "dash-db":
            continue
        for tag in item.get("tags") or []:
            before = len(models)
            _add_model(models, tag)
            found = found or len(models) > before
        uid = item.get("uid")
        if not uid:
            continue
        dashboard = _fetch_http_json(
            GRAFANA_HOST,
            GRAFANA_PORT,
            f"/api/dashboards/uid/{quote(str(uid), safe='')}",
        )
        if isinstance(dashboard, dict):
            before = len(models)
            _extract_dashboard_models(dashboard.get("dashboard", dashboard), models)
            found = found or len(models) > before
    return found


def _models_from_dashboard_files(models: dict[str, str]) -> bool:
    found = False
    for dashboard_dir in DASHBOARD_DIRS:
        if not dashboard_dir.exists():
            continue
        for path in dashboard_dir.glob("llm*.json"):
            try:
                dashboard = json.loads(path.read_text(encoding="utf-8"))
            except Exception:
                continue
            before = len(models)
            _extract_dashboard_models(dashboard, models)
            found = found or len(models) > before
    return found


def _models_from_prometheus(models: dict[str, str]) -> bool:
    payload = _fetch_http_json(
        PROMETHEUS_HOST,
        PROMETHEUS_PORT,
        "/api/v1/label/model/values",
    )
    values = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(values, list):
        return False
    before = len(models)
    for value in values:
        _add_model(models, value)
    return len(models) > before


def discover_model_choices() -> dict[str, object]:
    models: dict[str, str] = {}
    sources = []
    if _models_from_grafana_api(models):
        sources.append("grafana_api")
    if _models_from_dashboard_files(models):
        sources.append("grafana_dashboards")
    if _models_from_prometheus(models):
        sources.append("prometheus_label_values")
    return {
        "models": sorted(models.values(), key=lambda item: item.lower()),
        "sources": sources,
    }


def _quote_ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def _masked_database_url(url: str) -> str:
    if not url:
        return ""
    return re.sub(r":([^:@/]+)@", ":****@", url)


def _json_safe(value: object) -> object:
    if value is None or isinstance(value, (str, int, float, bool)):
        return value
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    if hasattr(value, "isoformat"):
        return value.isoformat()  # type: ignore[attr-defined]
    return str(value)


def _row_dict(row: object, columns: list[str]) -> dict[str, object]:
    if hasattr(row, "keys"):
        return {col: _json_safe(row[col]) for col in row.keys()}  # type: ignore[index, union-attr]
    return {col: _json_safe(value) for col, value in zip(columns, row)}  # type: ignore[arg-type]


def _scalar_cell(row: object, index: int = 0, key: str | None = None) -> object:
    """Read one column from SQLite tuples, sqlite3.Row or PostgreSQL RealDictRow."""
    if not row:
        return 0
    if hasattr(row, "keys"):
        # sqlite3.Row has keys() but no values(), and `key in row` checks its
        # values, so go through keys() for both row types.
        keys = list(row.keys())  # type: ignore[union-attr]
        if key and key in keys:
            return row[key]  # type: ignore[index]
        return row[keys[index]] if keys else 0  # type: ignore[index]
    return row[index]  # type: ignore[index]


def database_overview() -> dict[str, object]:
    sqlite = _use_sqlite()
    tables: list[dict[str, object]] = []
    with db_cursor() as cur:
        if sqlite:
            cur.execute(
                """
                SELECT name
                FROM sqlite_master
                WHERE type = 'table'
                  AND name NOT LIKE 'sqlite_%'
                ORDER BY name
                """
            )
            table_names = [row[0] for row in cur.fetchall()]
            for name in table_names:
                cur.execute(f"SELECT COUNT(*) FROM {_quote_ident(name)}")
                row = cur.fetchone()
                tables.append({"name": name, "rows": int(row[0] if row else 0)})
        else:
            cur.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'public'
                  AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """
            )
            table_names = [row[0] if not hasattr(row, "keys") else row["table_name"] for row in cur.fetchall()]
            for name in table_names:
                cur.execute(f"SELECT COUNT(*) FROM {_quote_ident(name)}")
                row = cur.fetchone()
                tables.append({"name": name, "rows": int(_scalar_cell(row))})

    db_file = str(SQLITE_PATH.resolve()) if sqlite else ""
    return {
        "backend": db_backend_label(),
        "storage": "SQLite file" if sqlite else "PostgreSQL",
        "database_file": db_file,
        "database_url": "" if sqlite else _masked_database_url(DATABASE_URL),
        "tables": tables,
        "primary_tables": ["teams", "projects", "api_keys", "usage_events", "request_logs"],
    }


def database_table_rows(table: str, limit: int = 200, offset: int = 0) -> dict[str, object]:
    if table not in DATABASE_TABLES:
        return {
            "error": "unknown table",
            "allowed_tables": list(DATABASE_TABLES.keys()),
        }

    limit = max(1, min(int(limit or 200), 1000))
    offset = max(0, int(offset or 0))
    sqlite = _use_sqlite()
    quoted = _quote_ident(table)
    with db_cursor() as cur:
        if sqlite:
            cur.execute(f"PRAGMA table_info({quoted})")
            columns = [row[1] for row in cur.fetchall()]
        else:
            cur.execute(
                """
                SELECT column_name
                FROM information_schema.columns
                WHERE table_schema = 'public'
                  AND table_name = %s
                ORDER BY ordinal_position
                """,
                (table,),
            )
            columns = [row[0] if not hasattr(row, "keys") else row["column_name"] for row in cur.fetchall()]

        cur.execute(f"SELECT COUNT(*) FROM {quoted}")
        count_row = cur.fetchone()
        total_rows = int(_scalar_cell(count_row))

        order_by = DATABASE_TABLES[table]["order"]
        ph = "?" if sqlite else "%s"
        cur.execute(
            f"SELECT * FROM {quoted} ORDER BY {order_by} LIMIT {ph} OFFSET {ph}",
            (limit, offset),
        )
        rows = [_row_dict(row, columns) for row in cur.fetchall()]

    return {
        "table": table,
        "label": DATABASE_TABLES[table]["label"],
        "columns": columns,
        "rows": rows,
        "total_rows": total_rows,
        "limit": limit,
        "offset": offset,
    }


class PortalHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(PORTAL_ROOT), **kwargs)

    def log_message(self, fmt: str, *args) -> None:
        if args and isinstance(args[0], str) and args[0].startswith(GRAFANA_PREFIX):
            return
        if args and isinstance(args[0], str) and args[0].startswith("/api/"):
            return
        super().log_message(fmt, *args)

    def _send_json(self, status: int, payload: object) -> None:
        body = json.dumps(payload, indent=2, ensure_ascii=False, default=_json_default).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict:
        length = int(self.headers.get("Content-Length", 0))
        if length <= 0:
            return {}
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, PUT, DELETE, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type, Authorization, X-API-Key")
        self.end_headers()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/metrics":
            if not _METRICS_ENABLED:
                self.send_error(503, "prometheus_client not installed; run .\\scripts\\setup.ps1")
                return
            sync_metrics_from_db()
            body = generate_latest()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if path == "/api/health":
            self._send_json(200, {"status": "ok", "service": "nse-portal", "database": db_backend_label()})
            return

        if path == "/api/teams":
            self._send_json(200, {"teams": list_teams()})
            return

        team_match = TEAM_ID_RE.match(path)
        if team_match:
            team_id = int(team_match.group(1))
            projects = list_projects(team_id)
            self._send_json(200, {"team_id": team_id, "projects": projects})
            return

        if path == "/api/projects":
            self._send_json(200, {"projects": list_projects()})
            return

        project_match = PROJECT_ID_RE.match(path)
        if project_match:
            self._send_json(200, {"project_id": int(project_match.group(1))})
            return

        if path == "/api/prompts":
            qs = parse_qs(parsed.query)
            limit = int((qs.get("limit") or ["30"])[0])
            self._send_json(200, {"prompts": prompt_stats_from_db(min(limit, 200))})
            return

        if path == "/api/infra":
            self._send_json(200, read_infra_metrics())
            return

        if path == "/api/keys":
            self._send_json(200, {"keys": list_api_keys()})
            return

        if path == "/api/models":
            self._send_json(200, discover_model_choices())
            return

        if path == "/api/database":
            self._send_json(200, database_overview())
            return

        if path == "/api/database/table":
            qs = parse_qs(parsed.query)
            table = (qs.get("table") or ["usage_events"])[0]
            limit = int((qs.get("limit") or ["200"])[0])
            offset = int((qs.get("offset") or ["0"])[0])
            payload = database_table_rows(table, limit=limit, offset=offset)
            self._send_json(404 if "error" in payload else 200, payload)
            return

        if path.startswith("/api/usage/aggregate"):
            qs = parse_qs(parsed.query)
            group = (qs.get("group_by") or ["team"])[0]
            self._send_json(200, {"group_by": group, "rows": aggregate_usage(group)})
            return

        if path == "/api/usage/recent":
            qs = parse_qs(parsed.query)
            limit = int((qs.get("limit") or ["20"])[0])
            self._send_json(200, {"events": recent_usage(min(limit, 200))})
            return

        if path == "/api/observability/summary":
            self._send_json(200, build_summary())
            return

        if path == "/api/observability/executive":
            self._send_json(200, build_executive_overview())
            return

        if path == "/api/observability/intelligence":
            self._send_json(200, build_intelligence_payload())
            return

        if path == "/api/logs":
            qs = parse_qs(parsed.query)
            limit = int((qs.get("limit") or ["40"])[0])
            logs = list_request_logs(
                min(limit, 200),
                team=(qs.get("team") or [None])[0],
                project=(qs.get("project") or [None])[0],
                model=(qs.get("model") or [None])[0],
                status=(qs.get("status") or [None])[0],
            )
            if logs:
                self._send_json(200, {"count": len(logs), "requests": logs, "source": "database"})
                return
            fallback = fetch_exporter_requests(min(limit, 200))
            self._send_json(200, {"count": len(fallback), "requests": fallback, "source": "exporter"})
            return

        if path == "/api/grafana/health":
            up = False
            embed_ready = False
            try:
                conn = http.client.HTTPConnection(GRAFANA_HOST, GRAFANA_PORT, timeout=3)
                conn.request("GET", "/api/health")
                resp = conn.getresponse()
                up = resp.status == 200
                resp.read()
                conn.close()
                conn = http.client.HTTPConnection(GRAFANA_HOST, GRAFANA_PORT, timeout=5)
                conn.request("GET", "/d/llm-all-models?orgId=1&refresh=5s&kiosk")
                resp = conn.getresponse()
                loc = (resp.getheader("Location") or "").lower()
                if resp.status in (301, 302, 303, 307, 308):
                    embed_ready = "/login" not in loc
                else:
                    embed_ready = resp.status == 200
                conn.close()
            except Exception:
                up = False
                embed_ready = False
            self._send_json(
                200,
                {
                    "up": up,
                    "embed_ready": embed_ready,
                    "url": f"http://{GRAFANA_HOST}:{GRAFANA_PORT}",
                    "dashboard": "http://127.0.0.1:3000/d/llm-all-models",
                },
            )
            return

        if path.startswith(GRAFANA_PREFIX):
            self._proxy("GET")
            return

        super().do_GET()

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path

        if path == "/api/logs/record":
            try:
                payload = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            api_key = (
                payload.get("api_key")
                or self.headers.get("X-API-Key")
                or self.headers.get("Authorization", "").replace("Bearer ", "").strip()
            )
            result = record_request_log(
                request_id=payload.get("request_id") or "",
                model=payload.get("model", ""),
                status=payload.get("status", "success"),
                prompt=payload.get("prompt") or payload.get("prompt_text") or "",
                prompt_hash=payload.get("prompt_hash") or "",
                prompt_preview=payload.get("prompt_preview") or "",
                latency_ms=float(payload.get("latency_ms") or 0),
                prompt_tokens=int(payload.get("prompt_tokens") or 0),
                completion_tokens=int(payload.get("completion_tokens") or 0),
                tokens_per_second=payload.get("tokens_per_second"),
                reason=payload.get("reason") or "",
                error=payload.get("error") or "",
                api_key=api_key or None,
                team=payload.get("team") or payload.get("team_name"),
                project=payload.get("project") or payload.get("project_name"),
            )
            self._send_json(200 if result else 400, {"recorded": bool(result), "detail": result})
            return

        if path == "/api/teams":
            try:
                payload = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            name = (payload.get("name") or "").strip()
            if not name:
                self._send_json(400, {"error": "name is required"})
                return
            team = create_team(name)
            self._send_json(201, {"ok": True, "team": team})
            return

        if path == "/api/projects":
            try:
                payload = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            team_id = int(payload.get("team_id") or 0)
            name = (payload.get("name") or "").strip()
            if not team_id or not name:
                self._send_json(400, {"error": "team_id and name are required"})
                return
            project = create_project(team_id, name)
            self._send_json(201 if project else 404, {"ok": bool(project), "project": project})
            return

        if path == "/api/keys":
            try:
                payload = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            key = create_api_key(
                team_id=int(payload.get("team_id") or 0),
                project_id=int(payload.get("project_id") or 0),
                model=(payload.get("model") or "tinyllama").strip(),
                user_name=(payload.get("user_name") or payload.get("user") or "").strip(),
                token_limit=int(payload.get("token_limit") or 1_000_000),
                key_id=payload.get("key_id"),
                api_secret=payload.get("api_secret"),
            )
            self._send_json(201 if key else 404, {"ok": bool(key), "key": key})
            return

        if path == "/api/usage/record":
            try:
                payload = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": str(exc)})
                return

            api_key = (
                payload.get("api_key")
                or self.headers.get("X-API-Key")
                or self.headers.get("Authorization", "").replace("Bearer ", "").strip()
            )
            status = payload.get("status") or "success"
            result = record_usage(
                api_key=api_key or "",
                model=payload.get("model", ""),
                prompt_tokens=int(payload.get("prompt_tokens") or 0),
                completion_tokens=int(payload.get("completion_tokens") or 0),
                latency_ms=float(payload.get("latency_ms") or 0),
                request_id=payload.get("request_id"),
            )
            if result:
                observe_api_key_request(
                    api_key=result["key_id"],
                    team=result["team"],
                    project=result["project"],
                    model=result["model"],
                    prompt_tokens=int(payload.get("prompt_tokens") or 0),
                    completion_tokens=int(payload.get("completion_tokens") or 0),
                    latency_ms=float(payload.get("latency_ms") or 0),
                    status=status,
                )
            self._send_json(200 if result else 404, {"recorded": bool(result), "detail": result})
            return

        action_match = KEY_ACTION_RE.match(path)
        if action_match:
            key_id, action = action_match.groups()
            try:
                payload = self._read_json_body()
            except json.JSONDecodeError as exc:
                self._send_json(400, {"error": str(exc)})
                return
            if action == "add-tokens":
                amount = int(payload.get("amount") or 10000)
                row = add_token_limit(key_id, amount)
                self._send_json(200 if row else 404, {"ok": bool(row), "key": row})
                return
            if action == "toggle":
                row = toggle_key_status(key_id)
                self._send_json(200 if row else 404, {"ok": bool(row), "key": row})
                return
            if action == "reset":
                row = reset_key_usage(key_id)
                self._send_json(200 if row else 404, {"ok": bool(row), "key": row})
                return

        if path.startswith(GRAFANA_PREFIX):
            self._proxy("POST")
            return

        self.send_error(405, "Method not allowed")

    def do_PUT(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        try:
            payload = self._read_json_body()
        except json.JSONDecodeError as exc:
            self._send_json(400, {"error": str(exc)})
            return

        team_match = TEAM_ID_RE.match(path)
        if team_match:
            name = (payload.get("name") or "").strip()
            if not name:
                self._send_json(400, {"error": "name is required"})
                return
            team = update_team(int(team_match.group(1)), name)
            self._send_json(200 if team else 404, {"ok": bool(team), "team": team})
            return

        project_match = PROJECT_ID_RE.match(path)
        if project_match:
            name = (payload.get("name") or "").strip()
            if not name:
                self._send_json(400, {"error": "name is required"})
                return
            project = update_project(int(project_match.group(1)), name)
            self._send_json(200 if project else 404, {"ok": bool(project), "project": project})
            return

        if path.startswith(GRAFANA_PREFIX):
            self._proxy("PUT")
            return
        self.send_error(405, "Method not allowed")

    def do_DELETE(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        key_match = DELETE_KEY_RE.match(path)
        if key_match:
            ok = delete_api_key(key_match.group(1))
            self._send_json(200 if ok else 404, {"ok": ok})
            return

        team_match = TEAM_ID_RE.match(path)
        if team_match:
            ok = delete_team(int(team_match.group(1)))
            self._send_json(200 if ok else 404, {"ok": ok})
            return

        project_match = PROJECT_ID_RE.match(path)
        if project_match:
            ok = delete_project(int(project_match.group(1)))
            self._send_json(200 if ok else 404, {"ok": ok})
            return

        if path.startswith(GRAFANA_PREFIX):
            self._proxy("DELETE")
            return
        self.send_error(405, "Method not allowed")

    def do_PATCH(self) -> None:
        if self.path.startswith(GRAFANA_PREFIX):
            self._proxy("PATCH")
            return
        self.send_error(405, "Method not allowed")

    def _rewrite_location(self, value: str) -> str:
        value = value.strip()
        match = LOCATION_RE.match(value)
        if match:
            suffix = match.group(1) or "/"
            return f"http://{PUBLIC_HOST}{GRAFANA_PREFIX}{suffix}"
        if value.startswith("/") and not value.startswith(GRAFANA_PREFIX):
            return f"http://{PUBLIC_HOST}{GRAFANA_PREFIX}{value}"
        return value

    def _fix_html(self, body: bytes, content_type: str) -> bytes:
        if "text/html" not in content_type.lower():
            return body
        body = re.sub(rb'src="public/', rb'src="/grafana/public/', body)
        body = re.sub(rb'href="public/', rb'href="/grafana/public/', body)
        if b"<base " not in body.lower() and b"<head>" in body:
            body = body.replace(b"<head>", b"<head>" + BASE_TAG, 1)
        return body

    def _proxy(self, method: str) -> None:
        path = self.path
        if path == GRAFANA_PREFIX:
            path = GRAFANA_PREFIX + "/"
        if path.startswith(GRAFANA_PREFIX):
            path = path[len(GRAFANA_PREFIX) :] or "/"

        conn = http.client.HTTPConnection(GRAFANA_HOST, GRAFANA_PORT, timeout=60)
        try:
            headers = {
                k: v
                for k, v in self.headers.items()
                if k.lower() not in ("host", "connection", "content-length")
            }
            headers["Host"] = f"{GRAFANA_HOST}:{GRAFANA_PORT}"
            headers["X-Forwarded-Host"] = PUBLIC_HOST
            headers["X-Forwarded-Proto"] = "http"

            length = int(self.headers.get("Content-Length", 0))
            body = self.rfile.read(length) if length else None
            conn.request(method, path, body=body, headers=headers)
            resp = conn.getresponse()
            raw = resp.read()
            content_type = resp.getheader("Content-Type", "")
            raw = self._fix_html(raw, content_type)

            self.send_response(resp.status, resp.reason)
            for key, value in resp.getheaders():
                lk = key.lower()
                if lk in HOP_BY_HOP or lk == "x-frame-options":
                    continue
                if lk == "content-length":
                    continue
                if lk == "location":
                    value = self._rewrite_location(value)
                self.send_header(key, value)
            self.send_header("Content-Length", str(len(raw)))
            self.end_headers()
            self.wfile.write(raw)
        except OSError as exc:
            host = (self.headers.get("Host") or "").split(":")[0]
            if host not in ("localhost", "127.0.0.1", "[::1]"):
                # Hosted demo: Grafana is not part of it, so send the visitor to
                # the Models tab, which shows the same numbers from the database.
                self.send_response(302)
                self.send_header("Location", "/#models")
                self.send_header("Content-Length", "0")
                self.end_headers()
            elif isinstance(exc, ConnectionRefusedError):
                self.send_error(502, "Grafana is not running on port 3000. Run .\\scripts\\start-stack.ps1")
            else:
                self.send_error(502, f"Grafana proxy error: {exc}")
        finally:
            conn.close()


def main() -> int:
    ensure_db()
    from monitoring.infra import ensure_sampler_running

    ensure_sampler_running()
    server = ThreadingHTTPServer((BIND_HOST, PORT), PortalHandler)
    print(f"NSE portal: http://{PUBLIC_HOST}/")
    print(f"  API keys:  http://{PUBLIC_HOST}/api/keys")
    print(f"  Metrics:   http://{PUBLIC_HOST}/metrics")
    print(f"  Grafana:   http://{PUBLIC_HOST}{GRAFANA_PREFIX}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping NSE portal.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
