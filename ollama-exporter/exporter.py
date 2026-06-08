import csv
import hashlib
import json
import os
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import deque
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from prometheus_client import CONTENT_TYPE_LATEST, Counter, Gauge, Histogram, generate_latest


_PROJECT_ROOT = Path(__file__).resolve().parent.parent
OLLAMA_BASE_URL = os.getenv("OLLAMA_BASE_URL", "http://127.0.0.1:11434").rstrip("/")
DEFAULT_MODEL = os.getenv("DEFAULT_MODEL", "tinyllama")
NSE_PORTAL_URL = os.getenv("NSE_PORTAL_URL", "http://127.0.0.1:3080").rstrip("/")
TIMEOUT_SECONDS = float(os.getenv("OLLAMA_TIMEOUT_SECONDS", "180"))

LOG_DIR = Path(os.getenv("LOG_DIR", str(_PROJECT_ROOT / "logs")))
CSV_LOG_PATH = Path(os.getenv("CSV_LOG_PATH", str(LOG_DIR / "requests.csv")))
JSONL_LOG_PATH = Path(os.getenv("JSONL_LOG_PATH", str(LOG_DIR / "requests.jsonl")))
LOG_PROMPT_TEXT = os.getenv("LOG_PROMPT_TEXT", "true").lower() in {"1", "true", "yes", "on"}
PROMPT_PREVIEW_CHARS = int(os.getenv("PROMPT_PREVIEW_CHARS", "120"))
MAX_RECENT_REQUESTS = int(os.getenv("MAX_RECENT_REQUESTS", "500"))
LOKI_URL = os.getenv("LOKI_URL", "").strip()
USE_LOKI = os.getenv("USE_LOKI", "").lower() in {"1", "true", "yes", "on"}
if not LOKI_URL and USE_LOKI:
    LOKI_URL = "http://127.0.0.1:3100/loki/api/v1/push"
LOKI_TIMEOUT_SECONDS = float(os.getenv("LOKI_TIMEOUT_SECONDS", "2"))

CSV_FIELDS = [
    "timestamp",
    "request_id",
    "model",
    "status",
    "prompt_hash",
    "prompt_preview",
    "prompt",
    "latency_ms",
    "prompt_tokens",
    "completion_tokens",
    "total_tokens",
    "tokens_per_second",
    "reason",
    "error",
]

REQUESTS = Counter(
    "llm_requests_total",
    "Total LLM requests sent through this exporter.",
    ["model", "status"],
)
# Per-API-key counters (also recorded in PostgreSQL via NSE portal).
API_KEY_REQUESTS = Counter(
    "llm_api_key_requests_total",
    "LLM requests attributed to virtual API keys.",
    ["api_key", "team", "project", "model", "status"],
)
FAILURES = Counter(
    "llm_request_failures_total",
    "Total failed LLM requests sent through this exporter.",
    ["model", "reason"],
)
PROMPT_TOKENS = Counter(
    "llm_prompt_tokens_total",
    "Total prompt/input tokens reported by Ollama.",
    ["model"],
)
COMPLETION_TOKENS = Counter(
    "llm_completion_tokens_total",
    "Total completion/output tokens reported by Ollama.",
    ["model"],
)
TOTAL_TOKENS = Counter(
    "llm_total_tokens_total",
    "Total prompt plus completion tokens reported by Ollama.",
    ["model"],
)
REQUEST_DURATION = Histogram(
    "llm_request_duration_seconds",
    "End-to-end request duration measured by the exporter.",
    ["model"],
    buckets=(0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300),
)
PROMPT_REQUEST_DURATION = Histogram(
    "llm_prompt_request_duration_seconds",
    "Request duration by model, prompt hash, and status. Keep this for POC-scale prompt analysis only.",
    ["model", "prompt_hash", "status"],
    buckets=(0.25, 0.5, 1, 2, 5, 10, 30, 60, 120, 300),
)
TOKENS_PER_SECOND = Histogram(
    "llm_output_tokens_per_second",
    "Output tokens per second derived from Ollama eval_count and eval_duration.",
    ["model"],
    buckets=(1, 2, 5, 10, 20, 40, 80, 120, 200),
)
OLLAMA_UP = Gauge("ollama_up", "Whether the Ollama API is reachable. 1 means up, 0 means down.")
IN_FLIGHT = Gauge(
    "llm_requests_in_flight",
    "Current in-flight LLM requests through this exporter.",
    ["model"],
)
LAST_SUCCESS = Gauge(
    "llm_last_success_timestamp_seconds",
    "Unix timestamp of the last successful LLM request through this exporter.",
    ["model"],
)
LAST_REQUEST_LATENCY_MS = Gauge(
    "llm_last_request_latency_ms",
    "Latency in milliseconds for the most recent request by model and status.",
    ["model", "status"],
)

STATE_LOCK = threading.Lock()
RECENT_REQUESTS = deque(maxlen=MAX_RECENT_REQUESTS)
PROMPT_STATS = {}


def utc_now():
    return datetime.now(timezone.utc)


def utc_now_iso():
    return utc_now().isoformat().replace("+00:00", "Z")


def hash_prompt(prompt):
    return hashlib.sha256(prompt.encode("utf-8")).hexdigest()[:16]


def prompt_preview(prompt):
    clean = " ".join(prompt.split())
    if len(clean) <= PROMPT_PREVIEW_CHARS:
        return clean
    return clean[: PROMPT_PREVIEW_CHARS - 3] + "..."


def request_json(method, path, payload=None):
    data = None
    headers = {}
    if payload is not None:
        data = json.dumps(payload).encode("utf-8")
        headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        f"{OLLAMA_BASE_URL}{path}",
        data=data,
        headers=headers,
        method=method,
    )

    with urllib.request.urlopen(req, timeout=TIMEOUT_SECONDS) as response:
        return json.loads(response.read().decode("utf-8"))


def ensure_log_files():
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    CSV_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)
    JSONL_LOG_PATH.parent.mkdir(parents=True, exist_ok=True)

    if not CSV_LOG_PATH.exists():
        with CSV_LOG_PATH.open("w", newline="", encoding="utf-8") as csv_file:
            writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS)
            writer.writeheader()


def write_jsonl(record):
    with JSONL_LOG_PATH.open("a", encoding="utf-8") as log_file:
        log_file.write(json.dumps(record, ensure_ascii=False) + "\n")


def write_csv(record):
    with CSV_LOG_PATH.open("a", newline="", encoding="utf-8") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writerow(record)


def push_loki(record):
    if not LOKI_URL:
        return

    log_record = dict(record)
    log_record["level"] = "info" if record["status"] == "success" else "error"
    if not log_record.get("error"):
        log_record.pop("error", None)

    labels = {
        "job": "ollama_exporter",
        "model": record["model"],
        "status": record["status"],
    }
    stream = {
        "stream": labels,
        "values": [[str(time.time_ns()), json.dumps(log_record, ensure_ascii=False)]],
    }
    payload = json.dumps({"streams": [stream]}).encode("utf-8")
    req = urllib.request.Request(
        LOKI_URL,
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=LOKI_TIMEOUT_SECONDS):
            return
    except Exception as exc:
        print(json.dumps({"event": "loki_push_failed", "error": str(exc)}), flush=True)


def update_prompt_stats(record):
    key = (record["model"], record["prompt_hash"])
    stats = PROMPT_STATS.setdefault(
        key,
        {
            "model": record["model"],
            "prompt_hash": record["prompt_hash"],
            "prompt_preview": record["prompt_preview"],
            "prompt": record["prompt"],
            "count": 0,
            "success_count": 0,
            "failure_count": 0,
            "total_latency_ms": 0.0,
            "max_latency_ms": 0.0,
            "total_prompt_tokens": 0,
            "total_completion_tokens": 0,
            "total_tokens": 0,
            "last_seen": record["timestamp"],
        },
    )
    stats["count"] += 1
    stats["success_count" if record["status"] == "success" else "failure_count"] += 1
    stats["total_latency_ms"] += record["latency_ms"]
    stats["max_latency_ms"] = max(stats["max_latency_ms"], record["latency_ms"])
    stats["total_prompt_tokens"] += record["prompt_tokens"]
    stats["total_completion_tokens"] += record["completion_tokens"]
    stats["total_tokens"] += record["total_tokens"]
    stats["last_seen"] = record["timestamp"]
    stats["avg_latency_ms"] = stats["total_latency_ms"] / stats["count"]


def record_request(record):
    ensure_log_files()
    with STATE_LOCK:
        RECENT_REQUESTS.append(record)
        update_prompt_stats(record)
        write_jsonl(record)
        write_csv(record)

    print(json.dumps({"event": "llm_request", **record}, ensure_ascii=False), flush=True)
    push_loki(record)


def check_ollama():
    try:
        request_json("GET", "/api/version")
        OLLAMA_UP.set(1)
        return True
    except Exception:
        OLLAMA_UP.set(0)
        return False


def build_record(
    *,
    request_id,
    model,
    prompt,
    status,
    duration,
    prompt_tokens=0,
    completion_tokens=0,
    tokens_per_second=None,
    reason="",
    error="",
):
    latency_ms = round(duration * 1000, 3)
    prompt_hash = hash_prompt(prompt)
    return {
        "timestamp": utc_now_iso(),
        "request_id": request_id,
        "model": model,
        "status": status,
        "prompt_hash": prompt_hash,
        "prompt_preview": prompt_preview(prompt),
        "prompt": prompt if LOG_PROMPT_TEXT else "",
        "latency_ms": latency_ms,
        "prompt_tokens": int(prompt_tokens or 0),
        "completion_tokens": int(completion_tokens or 0),
        "total_tokens": int((prompt_tokens or 0) + (completion_tokens or 0)),
        "tokens_per_second": round(tokens_per_second, 3) if tokens_per_second is not None else None,
        "reason": reason,
        "error": error,
    }


def push_log_to_portal(record, api_key=None, team=None, project=None):
    if not NSE_PORTAL_URL:
        return
    payload = json.dumps(
        {
            "request_id": record["request_id"],
            "model": record["model"],
            "status": record["status"],
            "prompt": record.get("prompt") or "",
            "prompt_hash": record.get("prompt_hash") or "",
            "prompt_preview": record.get("prompt_preview") or "",
            "latency_ms": record["latency_ms"],
            "prompt_tokens": record["prompt_tokens"],
            "completion_tokens": record["completion_tokens"],
            "tokens_per_second": record.get("tokens_per_second"),
            "reason": record.get("reason") or "",
            "error": record.get("error") or "",
            "api_key": api_key,
            "team": team,
            "project": project,
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{NSE_PORTAL_URL}/api/logs/record",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=3):
            return
    except Exception as exc:
        print(json.dumps({"event": "portal_log_push_failed", "error": str(exc)}), flush=True)


def push_usage_to_portal(record, api_key):
    if not api_key or not NSE_PORTAL_URL:
        return
    payload = json.dumps(
        {
            "api_key": api_key,
            "model": record["model"],
            "status": record["status"],
            "prompt_tokens": record["prompt_tokens"],
            "completion_tokens": record["completion_tokens"],
            "latency_ms": record["latency_ms"],
            "request_id": record["request_id"],
        }
    ).encode("utf-8")
    req = urllib.request.Request(
        f"{NSE_PORTAL_URL}/api/usage/record",
        data=payload,
        headers={"Content-Type": "application/json"},
        method="POST",
    )
    try:
        with urllib.request.urlopen(req, timeout=3):
            return
    except Exception as exc:
        print(json.dumps({"event": "portal_usage_push_failed", "error": str(exc)}), flush=True)


def observe_metrics(record, api_key=None, team=None, project=None):
    model = record["model"]
    status = record["status"]

    REQUESTS.labels(model=model, status=status).inc()
    if api_key:
        API_KEY_REQUESTS.labels(
            api_key=api_key,
            team=team or "unknown",
            project=project or "unknown",
            model=model,
            status=status,
        ).inc()
    REQUEST_DURATION.labels(model=model).observe(record["latency_ms"] / 1000)
    PROMPT_REQUEST_DURATION.labels(
        model=model,
        prompt_hash=record["prompt_hash"],
        status=status,
    ).observe(record["latency_ms"] / 1000)
    LAST_REQUEST_LATENCY_MS.labels(model=model, status=status).set(record["latency_ms"])

    if status == "success":
        PROMPT_TOKENS.labels(model=model).inc(record["prompt_tokens"])
        COMPLETION_TOKENS.labels(model=model).inc(record["completion_tokens"])
        TOTAL_TOKENS.labels(model=model).inc(record["total_tokens"])
        LAST_SUCCESS.labels(model=model).set(time.time())
        OLLAMA_UP.set(1)

        if record["tokens_per_second"] is not None:
            TOKENS_PER_SECOND.labels(model=model).observe(record["tokens_per_second"])
    else:
        FAILURES.labels(model=model, reason=record["reason"]).inc()


def validate_api_key(api_key, model):
    if not api_key:
        return True, "", None
    try:
        _root = Path(__file__).resolve().parent.parent
        if str(_root) not in sys.path:
            sys.path.insert(0, str(_root))
        from monitoring.store import validate_request

        return validate_request(api_key, model)
    except Exception as exc:
        print(json.dumps({"event": "api_key_validate_skipped", "error": str(exc)}), flush=True)
        return True, "", None


def generate(model, prompt, request_id=None, api_key=None):
    request_id = request_id or str(uuid.uuid4())
    ok, reason, meta = validate_api_key(api_key, model)
    if not ok:
        return 403, {
            "request_id": request_id,
            "error": reason,
            "message": f"API key rejected: {reason}",
            "project": (meta or {}).get("project"),
        }

    started = time.monotonic()
    IN_FLIGHT.labels(model=model).inc()
    team = (meta or {}).get("team")
    project = (meta or {}).get("project")
    resolved_key = (meta or {}).get("key_id") or api_key

    try:
        response = request_json(
            "POST",
            "/api/generate",
            {
                "model": model,
                "prompt": prompt,
                "stream": False,
            },
        )
        duration = time.monotonic() - started
        prompt_tokens = int(response.get("prompt_eval_count") or 0)
        completion_tokens = int(response.get("eval_count") or 0)
        eval_duration_ns = int(response.get("eval_duration") or 0)
        tokens_per_second = None

        if eval_duration_ns > 0:
            tokens_per_second = completion_tokens / (eval_duration_ns / 1_000_000_000)

        record = build_record(
            request_id=request_id,
            model=model,
            prompt=prompt,
            status="success",
            duration=duration,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            tokens_per_second=tokens_per_second,
        )
        observe_metrics(record, api_key=resolved_key, team=team, project=project)
        record_request(record)
        push_log_to_portal(record, api_key=api_key or resolved_key, team=team, project=project)
        push_usage_to_portal(record, api_key or resolved_key)

        response["request_id"] = request_id
        response["observability"] = {
            "latency_ms": record["latency_ms"],
            "prompt_hash": record["prompt_hash"],
            "tokens_per_second": record["tokens_per_second"],
            "api_key": resolved_key,
            "project": project,
        }
        return 200, response
    except urllib.error.HTTPError as exc:
        duration = time.monotonic() - started
        reason = f"http_{exc.code}"
        try:
            error = exc.read().decode("utf-8")
        except Exception:
            error = str(exc)

        record = build_record(
            request_id=request_id,
            model=model,
            prompt=prompt,
            status="failure",
            duration=duration,
            reason=reason,
            error=error,
        )
        observe_metrics(record, api_key=resolved_key, team=team, project=project)
        record_request(record)
        push_log_to_portal(record, api_key=api_key or resolved_key, team=team, project=project)
        push_usage_to_portal(record, api_key or resolved_key)
        return exc.code, {"request_id": request_id, "error": error, "reason": reason}
    except Exception as exc:
        duration = time.monotonic() - started
        reason = exc.__class__.__name__
        check_ollama()
        record = build_record(
            request_id=request_id,
            model=model,
            prompt=prompt,
            status="failure",
            duration=duration,
            reason=reason,
            error=str(exc),
        )
        observe_metrics(record, api_key=resolved_key, team=team, project=project)
        record_request(record)
        push_log_to_portal(record, api_key=api_key or resolved_key, team=team, project=project)
        push_usage_to_portal(record, api_key or resolved_key)
        return 500, {"request_id": request_id, "error": str(exc), "reason": reason}
    finally:
        IN_FLIGHT.labels(model=model).dec()


def parse_limit(query, default=50, maximum=500):
    try:
        return min(max(int(query.get("limit", [default])[0]), 1), maximum)
    except Exception:
        return default


def prompt_stats_rows(limit):
    with STATE_LOCK:
        rows = list(PROMPT_STATS.values())

    rows.sort(key=lambda item: item.get("avg_latency_ms", 0), reverse=True)
    return rows[:limit]


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):
        return

    def send_json(self, status, payload):
        body = json.dumps(payload, indent=2, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)

        if parsed.path == "/metrics":
            check_ollama()
            body = generate_latest()
            self.send_response(200)
            self.send_header("Content-Type", CONTENT_TYPE_LATEST)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return

        if parsed.path == "/health":
            is_up = check_ollama()
            self.send_json(
                200 if is_up else 503,
                {
                    "ollama_up": is_up,
                    "ollama_base_url": OLLAMA_BASE_URL,
                    "log_prompt_text": LOG_PROMPT_TEXT,
                    "loki_enabled": bool(LOKI_URL),
                },
            )
            return

        if parsed.path == "/test":
            query = urllib.parse.parse_qs(parsed.query)
            model = query.get("model", [DEFAULT_MODEL])[0]
            prompt = query.get("prompt", ["Say hello in one short sentence."])[0]
            request_id = query.get("request_id", [None])[0]
            api_key = query.get("api_key", [None])[0] or self.headers.get("X-API-Key")
            status, response = generate(model, prompt, request_id=request_id, api_key=api_key)
            self.send_json(status, response)
            return

        if parsed.path == "/requests":
            query = urllib.parse.parse_qs(parsed.query)
            limit = parse_limit(query)
            with STATE_LOCK:
                records = list(RECENT_REQUESTS)[-limit:]
            self.send_json(200, {"count": len(records), "requests": records})
            return

        if parsed.path == "/slow-prompts":
            query = urllib.parse.parse_qs(parsed.query)
            limit = parse_limit(query, default=10, maximum=100)
            rows = prompt_stats_rows(limit)
            self.send_json(200, {"count": len(rows), "prompts": rows})
            return

        if parsed.path == "/prompts":
            query = urllib.parse.parse_qs(parsed.query)
            limit = parse_limit(query, default=50, maximum=500)
            rows = prompt_stats_rows(limit)
            self.send_json(200, {"count": len(rows), "prompts": rows})
            return

        self.send_json(
            200,
            {
                "service": "ollama-prometheus-exporter",
                "endpoints": {
                    "metrics": "/metrics",
                    "health": "/health",
                    "test": f"/test?model={urllib.parse.quote(DEFAULT_MODEL)}",
                    "generate": "POST /generate with JSON body: {\"model\":\"tinyllama\",\"prompt\":\"hello\"}",
                    "requests": "/requests?limit=50",
                    "slow_prompts": "/slow-prompts?limit=10",
                    "prompts": "/prompts?limit=50",
                },
                "logs": {
                    "csv": str(CSV_LOG_PATH),
                    "jsonl": str(JSONL_LOG_PATH),
                    "prompt_text_enabled": LOG_PROMPT_TEXT,
                    "loki_enabled": bool(LOKI_URL),
                },
            },
        )

    def do_POST(self):
        if self.path != "/generate":
            self.send_json(404, {"error": "not found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            payload = json.loads(self.rfile.read(length).decode("utf-8"))
        except Exception as exc:
            self.send_json(400, {"error": f"invalid JSON payload: {exc}"})
            return

        model = payload.get("model", DEFAULT_MODEL)
        prompt = payload.get("prompt")
        if not prompt:
            self.send_json(400, {"error": "field 'prompt' is required"})
            return

        request_id = payload.get("request_id") or self.headers.get("X-Request-ID")
        api_key = payload.get("api_key") or self.headers.get("X-API-Key")
        status, response = generate(model, prompt, request_id=request_id, api_key=api_key)
        self.send_json(status, response)


if __name__ == "__main__":
    ensure_log_files()
    check_ollama()
    print(
        f"Listening on :8000; forwarding to {OLLAMA_BASE_URL}; "
        f"default model {DEFAULT_MODEL}; logs at {LOG_DIR}",
        flush=True,
    )
    ThreadingHTTPServer(("0.0.0.0", 8000), Handler).serve_forever()
