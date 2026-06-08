#!/usr/bin/env python3
"""NSE portal: static UI, usage API, Prometheus metrics, Grafana reverse proxy."""

from __future__ import annotations

import json
import os
import sys
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, urlparse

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
PORT = int(os.getenv("NSE_PORTAL_PORT", "3080"))
PUBLIC_HOST = os.getenv("NSE_PUBLIC_HOST", "localhost:3080")
PORTAL_ROOT = Path(__file__).resolve().parent
GRAFANA_PREFIX = "/grafana"
BASE_TAG = b'<base href="/grafana/">'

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
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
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
        except ConnectionRefusedError:
            self.send_error(502, "Grafana is not running on port 3000. Run .\\scripts\\start-stack.ps1")
        except OSError as exc:
            self.send_error(502, f"Grafana proxy error: {exc}")
        finally:
            conn.close()


def main() -> int:
    ensure_db()
    from monitoring.infra import ensure_sampler_running

    ensure_sampler_running()
    server = ThreadingHTTPServer(("127.0.0.1", PORT), PortalHandler)
    print(f"NSE portal: http://127.0.0.1:{PORT}/")
    print(f"  API keys:  http://127.0.0.1:{PORT}/api/keys")
    print(f"  Metrics:   http://127.0.0.1:{PORT}/metrics")
    print(f"  Grafana:   http://127.0.0.1:{PORT}{GRAFANA_PREFIX}/")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopping NSE portal.")
        return 0


if __name__ == "__main__":
    sys.exit(main())
