"""Rule-based failure analysis and human-readable log interpretation (no external LLM)."""

from __future__ import annotations

import re
from typing import Any

FAILURE_PLAYBOOK: dict[str, dict[str, Any]] = {
    "timeout": {
        "title": "Timeout Error",
        "root_cause": "The model took longer than the configured timeout threshold.",
        "likely_causes": [
            "GPU overload or thermal throttling",
            "Very large prompt or context window",
            "Cold model warmup after idle period",
            "Concurrent requests saturating VRAM",
        ],
        "recommended_fix": "Increase timeout, reduce batch size, or inspect GPU utilization and temperature.",
    },
    "connection": {
        "title": "Connection Refused",
        "root_cause": "The inference server was unavailable when the request was made.",
        "likely_causes": [
            "Ollama service stopped or restarting",
            "Container/pod restart in progress",
            "Host/port mismatch in LiteLLM or exporter config",
            "Firewall blocking localhost port",
        ],
        "recommended_fix": "Verify Ollama is running (`ollama serve`), confirm port 11434, restart the stack.",
    },
    "rate_limit": {
        "title": "Rate Limit Error",
        "root_cause": "The API key exceeded allowed request or token limits.",
        "likely_causes": [
            "Token budget exhausted for the project",
            "Burst traffic from automation scripts",
            "Disabled key still used by a client",
        ],
        "recommended_fix": "Raise token limit in NSE dashboard (+ Tokens) or enable a fresh API key.",
    },
    "model_load": {
        "title": "Model Load Failure",
        "root_cause": "The model could not be loaded into GPU/CPU memory.",
        "likely_causes": [
            "Insufficient VRAM for model weights",
            "Corrupted or missing model pull",
            "Wrong model name in API request",
        ],
        "recommended_fix": "Run `ollama pull <model>`, free GPU memory, or use a smaller model.",
    },
    "api_key": {
        "title": "API Key Rejected",
        "root_cause": "The virtual API key was invalid, disabled, or not authorized for the model.",
        "likely_causes": [
            "Key disabled in NSE dashboard",
            "Wrong X-API-Key header",
            "Model mismatch vs key configuration",
        ],
        "recommended_fix": "Enable the key in Users tab or use the correct project key from seed data.",
    },
    "unknown": {
        "title": "Request Failure",
        "root_cause": "The request failed for an unspecified reason.",
        "likely_causes": [
            "Upstream Ollama error",
            "Malformed request payload",
            "Internal exporter error",
        ],
        "recommended_fix": "Inspect Recent Prompt Logs and exporter `/requests` for the error field.",
    },
}


def classify_failure(reason: str = "", error: str = "") -> str:
    text = f"{reason} {error}".lower()
    if "timeout" in text or "timed out" in text:
        return "timeout"
    if "connection" in text or "refused" in text or "unreachable" in text:
        return "connection"
    if "rate" in text and "limit" in text:
        return "rate_limit"
    if "load" in text and "model" in text:
        return "model_load"
    if "api" in text and "key" in text:
        return "api_key"
    if "disabled" in text or "quota" in text or "limit" in text:
        return "rate_limit"
    return "unknown"


def analyze_failure_record(record: dict[str, Any]) -> dict[str, Any]:
    reason = str(record.get("reason") or "")
    error = str(record.get("error") or "")
    category = classify_failure(reason, error)
    playbook = FAILURE_PLAYBOOK[category]
    return {
        "failure_type": playbook["title"],
        "root_cause": playbook["root_cause"],
        "likely_causes": playbook["likely_causes"],
        "recommended_fix": playbook["recommended_fix"],
        "frequency": 1,
        "affected_model": record.get("model") or "unknown",
        "affected_project": record.get("project") or record.get("team") or "unknown",
        "reason": reason or error or "unknown",
        "category": category,
        "request_id": record.get("request_id"),
        "latency_ms": record.get("latency_ms"),
    }


def aggregate_failures(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    failures = [r for r in records if r.get("status") == "failure"]
    buckets: dict[tuple[str, str], dict[str, Any]] = {}
    for rec in failures:
        analysis = analyze_failure_record(rec)
        key = (analysis["category"], analysis["affected_model"])
        if key not in buckets:
            buckets[key] = {**analysis, "frequency": 0, "samples": []}
        buckets[key]["frequency"] += 1
        buckets[key]["samples"].append(
            {
                "request_id": rec.get("request_id"),
                "latency_ms": rec.get("latency_ms"),
                "error": rec.get("error") or rec.get("reason"),
            }
        )
    rows = sorted(buckets.values(), key=lambda x: x["frequency"], reverse=True)
    return rows


def interpret_log_entry(entry: dict[str, Any]) -> dict[str, Any]:
    status = entry.get("status") or "unknown"
    model = entry.get("model") or "unknown model"
    model_label = model.replace(":", " ").title()
    latency_ms = float(entry.get("latency_ms") or 0)
    prompt_tokens = int(entry.get("prompt_tokens") or 0)
    completion_tokens = int(entry.get("completion_tokens") or 0)
    total_tokens = int(entry.get("total_tokens") or prompt_tokens + completion_tokens)
    tps = entry.get("tokens_per_second")
    reason = entry.get("reason") or entry.get("error") or ""

    lines: list[str] = []
    rating = "Good"
    rating_icon = "✓"
    warnings: list[str] = []
    actions: list[str] = []

    if status == "success":
        lines.append(f"Request succeeded using **{model_label}**.")
        if latency_ms >= 20000:
            lines.append(
                f"Response time was **{latency_ms / 1000:.1f} seconds**, which is significantly higher than the recommended threshold."
            )
            rating = "Slow Response"
            rating_icon = "⚠"
            warnings.append("Latency exceeds 20s — check GPU load and concurrent requests.")
            actions.append("Inspect GPU usage in the status banner and reduce parallel traffic.")
        elif latency_ms >= 8000:
            lines.append(f"Response time was **{latency_ms / 1000:.1f} seconds** (moderate).")
            rating = "Fair"
            rating_icon = "◐"
        else:
            lines.append(f"Response time was **{latency_ms / 1000:.1f} seconds**.")
        lines.append(f"**{total_tokens}** tokens were generated ({prompt_tokens} prompt + {completion_tokens} completion).")
        if tps is not None:
            lines.append(f"Throughput: **{float(tps):.2f}** output tokens/sec.")
    else:
        analysis = analyze_failure_record(entry)
        lines.append(f"The request **failed** ({analysis['failure_type']}).")
        lines.append(analysis["root_cause"])
        lines.append("Possible causes:")
        for cause in analysis["likely_causes"][:3]:
            lines.append(f"- {cause}")
        actions.append(analysis["recommended_fix"])
        rating = "Failed"
        rating_icon = "✕"
        if reason:
            lines.append(f"Error detail: `{reason}`")

    return {
        "request_id": entry.get("request_id"),
        "model": model,
        "status": status,
        "summary": "\n\n".join(lines),
        "performance_rating": rating,
        "performance_icon": rating_icon,
        "warnings": warnings,
        "suggested_actions": actions,
        "raw": entry,
    }


def detect_anomalies(
    *,
    recent_events: list[dict[str, Any]],
    avg_latency_ms: float,
    failure_count: int,
) -> list[dict[str, Any]]:
    anomalies: list[dict[str, Any]] = []
    if not recent_events:
        return anomalies

    latencies = [float(e.get("latency_ms") or 0) for e in recent_events if e.get("latency_ms")]
    tokens = [int(e.get("total_tokens") or 0) for e in recent_events]

    if latencies:
        peak = max(latencies)
        if avg_latency_ms > 0 and peak > avg_latency_ms * 2.5:
            anomalies.append(
                {
                    "type": "latency_spike",
                    "severity": "warning",
                    "message": f"Latency spike detected ({peak:.0f} ms vs avg {avg_latency_ms:.0f} ms).",
                }
            )
        if peak >= 25000:
            anomalies.append(
                {
                    "type": "latency_spike",
                    "severity": "critical",
                    "message": f"Very slow request observed ({peak / 1000:.1f}s).",
                }
            )

    if tokens:
        peak_tok = max(tokens)
        avg_tok = sum(tokens) / len(tokens)
        if avg_tok > 0 and peak_tok > avg_tok * 3:
            anomalies.append(
                {
                    "type": "token_spike",
                    "severity": "info",
                    "message": f"Token usage spike ({peak_tok} vs avg {avg_tok:.0f}).",
                }
            )

    if failure_count > 0:
        anomalies.append(
            {
                "type": "failure_spike",
                "severity": "critical",
                "message": f"{failure_count} failed request(s) in recent window.",
            }
        )

    if len(recent_events) >= 10:
        anomalies.append(
            {
                "type": "traffic_spike",
                "severity": "info",
                "message": f"Elevated traffic: {len(recent_events)} events in recent window.",
            }
        )

    return anomalies
