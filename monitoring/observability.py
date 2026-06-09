"""Aggregated observability, health score, and executive metrics for the NSE portal."""

from __future__ import annotations

import json
import os
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from typing import Any

from monitoring.infra import read_infra_metrics
from monitoring.intelligence import aggregate_failures, detect_anomalies, interpret_log_entry
from monitoring.store import (
    aggregate_usage,
    list_api_keys,
    list_request_logs,
    recent_usage,
    today_usage_summary,
)

EXPORTER_URL = os.getenv("EXPORTER_URL", "http://127.0.0.1:8000")
PROMETHEUS_URL = os.getenv("PROMETHEUS_URL", "http://127.0.0.1:9090")
KNOWN_MODELS = ("tinyllama", "phi3:mini")
COST_PER_1K_TOKENS_USD = float(os.getenv("LLM_COST_PER_1K_TOKENS", "0.002"))


def _fetch_json(url: str, timeout: float = 3.0) -> dict[str, Any] | None:
    try:
        req = urllib.request.Request(url, headers={"Accept": "application/json"})
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except Exception:
        return None


def fetch_request_logs(limit: int = 50) -> list[dict[str, Any]]:
    """Prefer PostgreSQL/SQLite request_logs; fall back to exporter in-memory buffer."""
    logs = list_request_logs(limit)
    if logs:
        return logs
    return fetch_exporter_requests(limit)


def fetch_exporter_requests(limit: int = 50) -> list[dict[str, Any]]:
    data = _fetch_json(f"{EXPORTER_URL}/requests?limit={limit}")
    if not data:
        return []
    return list(data.get("requests") or [])


def prom_query(expr: str) -> float | None:
    data = _fetch_json(f"{PROMETHEUS_URL}/api/v1/query?query={urllib.parse.quote(expr)}")
    if not data or data.get("status") != "success":
        return None
    results = data.get("data", {}).get("result") or []
    if not results:
        return None
    try:
        return float(results[0]["value"][1])
    except (IndexError, TypeError, ValueError):
        return None


def prom_avg_latency_ms(model_regex: str = ".*") -> float:
    expr = (
        f'((sum(llm_request_duration_seconds_sum{{model=~"{model_regex}"}}) / '
        f'sum(llm_request_duration_seconds_count{{model=~"{model_regex}"}})) '
        f'and sum(llm_request_duration_seconds_count{{model=~"{model_regex}"}}) > 0) * 1000'
    )
    val = prom_query(f"({expr}) or vector(0)")
    return round(val or 0, 1)


def prom_quantile_ms(quantile: float, model_regex: str = ".*") -> float:
    q = quantile
    expr = (
        f"(histogram_quantile({q}, sum(llm_request_duration_seconds_bucket"
        f'{{model=~"{model_regex}"}}) by (le)) or vector(0)) * 1000'
    )
    val = prom_query(expr)
    if val is None or val != val:  # NaN
        return 0.0
    return round(val, 1)


def compute_health_score(
    *,
    success_rate: float,
    avg_latency_ms: float,
    failure_count: int,
    tokens_per_sec: float,
    ollama_up: bool,
) -> dict[str, Any]:
    score = 100.0
    if not ollama_up:
        score -= 40
    score -= min(30, failure_count * 10)
    if success_rate < 100:
        score -= (100 - success_rate) * 0.25
    if avg_latency_ms > 30000:
        score -= 25
    elif avg_latency_ms > 15000:
        score -= 15
    elif avg_latency_ms > 8000:
        score -= 8
    if tokens_per_sec < 5 and tokens_per_sec > 0:
        score -= 5
    score = max(0, min(100, round(score)))

    if score >= 90:
        label = "Excellent"
    elif score >= 75:
        label = "Good"
    elif score >= 55:
        label = "Fair"
    else:
        label = "Needs Attention"

    return {"score": int(score), "label": label, "max": 100}


def build_summary() -> dict[str, Any]:
    keys = list_api_keys()
    events = recent_usage(100)
    exporter_logs = fetch_request_logs(50)

    total_requests = sum(int(k.get("request_count") or 0) for k in keys)
    total_tokens = sum(int(k.get("total_tokens") or 0) for k in keys)
    total_token_limit = sum(int(k.get("token_limit") or 0) for k in keys)
    tokens_remaining = sum(int(k.get("remaining") or 0) for k in keys)
    token_budget_used_percent = (
        round((total_tokens / total_token_limit) * 100, 1) if total_token_limit else 0.0
    )
    today_usage = today_usage_summary()
    success_db = total_requests  # DB only stores successful usage_events today
    failures_from_logs = [r for r in exporter_logs if r.get("status") == "failure"]
    failure_count = len(failures_from_logs)

    prom_success = prom_query('sum(llm_requests_total{status="success"})') or 0
    prom_failure = prom_query('sum(llm_requests_total{status="failure"}) or vector(0)') or 0
    prom_total = (prom_success or 0) + (prom_failure or 0)
    if prom_total > 0:
        success_rate = round(100 * prom_success / prom_total, 1)
        total_requests = int(prom_total)
        failure_count = int(prom_failure)
    else:
        success_rate = 100.0 if total_requests > 0 else 100.0

    avg_latency_ms = prom_avg_latency_ms()
    if avg_latency_ms <= 0 and keys:
        weighted = sum(
            float(k.get("avg_latency_ms") or 0) * int(k.get("request_count") or 0) for k in keys
        )
        count = sum(int(k.get("request_count") or 0) for k in keys)
        avg_latency_ms = round(weighted / count, 1) if count else 0

    p50_ms = prom_quantile_ms(0.50)
    p95_ms = prom_quantile_ms(0.95)
    p99_ms = prom_quantile_ms(0.99)

    tps = prom_query(
        "(histogram_quantile(0.50, sum(llm_output_tokens_per_second_bucket) by (le)) or vector(0))"
    )
    ollama_up = (prom_query("ollama_up") or 0) >= 1

    infra = read_infra_metrics()
    active_keys = sum(1 for k in keys if k.get("status") == "active")
    models_seen = {k.get("model") for k in keys if k.get("model")}
    models_online = len(models_seen) or len(KNOWN_MODELS)

    health = compute_health_score(
        success_rate=success_rate,
        avg_latency_ms=avg_latency_ms,
        failure_count=failure_count,
        tokens_per_sec=float(tps or 0),
        ollama_up=ollama_up,
    )

    failure_rate = round(100 - success_rate, 2) if prom_total else 0.0

    return {
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "total_requests": int(total_requests),
        "total_tokens": int(total_tokens),
        "requests_today": int(today_usage["request_count"]),
        "tokens_today": int(today_usage["total_tokens"]),
        "total_token_limit": int(total_token_limit),
        "tokens_remaining": int(tokens_remaining),
        "token_budget_used_percent": token_budget_used_percent,
        "avg_latency_ms": avg_latency_ms,
        "p50_latency_ms": p50_ms,
        "p95_latency_ms": p95_ms,
        "p99_latency_ms": p99_ms,
        "success_rate": success_rate,
        "failure_rate": failure_rate,
        "failure_count": failure_count,
        "tokens_per_second": round(float(tps or 0), 2),
        "active_models": list(models_seen) or list(KNOWN_MODELS),
        "active_models_count": models_online,
        "health": health,
        "ollama_up": ollama_up,
        "infra": infra,
        "active_api_keys": active_keys,
        "total_api_keys": len(keys),
    }


def build_executive_overview() -> dict[str, Any]:
    summary = build_summary()
    keys = list_api_keys()
    by_team = aggregate_usage("team")
    by_project = aggregate_usage("project")
    by_model = aggregate_usage("model")

    most_team = by_team[0] if by_team else {}
    most_project = by_project[0] if by_project else {}
    most_model = by_model[0] if by_model else {}

    cost_estimate = round((summary["total_tokens"] / 1000) * COST_PER_1K_TOKENS_USD, 4)

    return {
        **summary,
        "requests_today": summary["requests_today"],
        "tokens_today": summary["tokens_today"],
        "cost_estimate_usd": cost_estimate,
        "most_used_model": most_model.get("name") or "—",
        "most_active_team": most_team.get("name") or "—",
        "most_active_project": most_project.get("name") or "—",
        "inference_servers_online": 2 if summary["ollama_up"] else 0,
        "inference_servers_total": 2,
        "models_online": summary["active_models_count"],
        "models_total": len(KNOWN_MODELS),
        "gpu_status": _gpu_status(summary.get("infra") or {}),
        "system_status": "Healthy" if summary["health"]["score"] >= 75 else "Degraded",
    }


def _gpu_status(infra: dict[str, Any]) -> str:
    gpu = infra.get("gpu_usage_percent")
    temp = infra.get("gpu_temp_celsius")
    if gpu is None:
        return "Unknown"
    if temp and temp > 85:
        return "Hot"
    if gpu > 90:
        return "Saturated"
    return "Healthy"


def build_intelligence_payload() -> dict[str, Any]:
    logs = fetch_request_logs(40)
    failures = aggregate_failures(logs)
    interpreted = [interpret_log_entry(e) for e in logs[:15]]
    summary = build_summary()
    anomalies = detect_anomalies(
        recent_events=recent_usage(30),
        avg_latency_ms=summary["avg_latency_ms"],
        failure_count=summary["failure_count"],
    )

    by_project = aggregate_usage("project")
    by_team = aggregate_usage("team")
    by_model = aggregate_usage("model")

    latencies = sorted(by_model, key=lambda r: float(r.get("avg_latency_ms") or 0))
    fastest = latencies[0] if latencies else {}
    slowest = latencies[-1] if latencies else {}

    keys_sorted = sorted(list_api_keys(), key=lambda k: int(k.get("total_tokens") or 0), reverse=True)

    return {
        "failures": failures,
        "interpreted_logs": interpreted,
        "raw_logs": logs,
        "anomalies": anomalies,
        "token_leaders": {
            "projects": by_project[:5],
            "teams": by_team[:5],
            "api_keys": [
                {
                    "key_id": k.get("key_id"),
                    "project": k.get("project"),
                    "total_tokens": k.get("total_tokens"),
                }
                for k in keys_sorted[:5]
            ],
        },
        "latency": {
            "fastest_model": fastest,
            "slowest_model": slowest,
            "avg_ms": summary["avg_latency_ms"],
            "p50_ms": summary["p50_latency_ms"],
            "p95_ms": summary["p95_latency_ms"],
            "p99_ms": summary["p99_latency_ms"],
        },
        "usage": {
            "most_active_team": by_team[0] if by_team else None,
            "most_active_project": by_project[0] if by_project else None,
            "most_active_model": by_model[0] if by_model else None,
            "most_active_key": keys_sorted[0] if keys_sorted else None,
        },
    }
