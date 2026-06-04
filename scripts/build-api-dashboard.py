#!/usr/bin/env python3
"""Grafana dashboard: usage per API key, team, project + host GPU/CPU metrics."""

from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "grafana" / "dashboards" / "llm-api-keys.json"

DASH = {
    "uid": "llm-api-keys",
    "title": "LLM — API Keys & Usage",
    "tags": ["llm", "nse", "api-keys"],
    "timezone": "browser",
    "schemaVersion": 39,
    "version": 1,
    "refresh": "5s",
    "time": {"from": "now-1h", "to": "now"},
    "panels": [],
}


def panel(pid, title, expr, unit, x, y, w=8, h=6, panel_type="timeseries"):
    return {
        "id": pid,
        "title": title,
        "type": panel_type,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "datasource": {"type": "prometheus", "uid": "prometheus"},
        "targets": [{"expr": expr, "legendFormat": "{{api_key}}", "refId": "A"}],
        "fieldConfig": {"defaults": {"unit": unit}},
    }


DASH["panels"] = [
    panel(1, "Prompt tokens by API key", "sum by (api_key) (llm_api_key_prompt_tokens_total)", "short", 0, 0),
    panel(2, "Completion tokens by API key", "sum by (api_key) (llm_api_key_completion_tokens_total)", "short", 8, 0),
    panel(3, "Requests by API key", "sum by (api_key) (llm_api_key_requests_total)", "short", 0, 6),
    panel(
        4,
        "Latency p95 by API key",
        "histogram_quantile(0.95, sum by (api_key, le) (rate(llm_api_key_request_duration_seconds_bucket[5m])))",
        "s",
        8,
        6,
    ),
    panel(5, "Tokens by team", "llm_team_total_tokens", "short", 0, 12, w=8, h=5, panel_type="stat"),
    panel(6, "Tokens by project", "llm_project_total_tokens", "short", 8, 12, w=8, h=5, panel_type="stat"),
    panel(7, "GPU usage %", "host_gpu_usage_percent", "percent", 0, 17, w=6, h=4, panel_type="stat"),
    panel(8, "GPU temp °C", "host_gpu_temperature_celsius", "celsius", 6, 17, w=6, h=4, panel_type="stat"),
    panel(9, "CPU usage %", "host_cpu_usage_percent", "percent", 12, 17, w=6, h=4, panel_type="stat"),
    panel(10, "RAM usage %", "host_ram_usage_percent", "percent", 18, 17, w=6, h=4, panel_type="stat"),
]

OUT.write_text(json.dumps(DASH, indent=2), encoding="utf-8")
print(f"Wrote {OUT}")
