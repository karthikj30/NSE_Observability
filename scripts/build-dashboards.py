#!/usr/bin/env python3
"""Generate per-model and multi-model Grafana dashboards from shared panel definitions."""

from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT_DIR = ROOT / "grafana" / "dashboards"

# NSE brand palette for panel styling (light theme)
NSE_NAVY = "#3c348b"
NSE_ORANGE = "#f58220"
NSE_RED = "#e31e24"
NSE_GREEN = "#2e9e5b"

NSE_STAT_DEFAULTS = {
    "color": {"mode": "fixed", "fixedColor": NSE_NAVY},
}

MODELS = [
    {
        "id": "tinyllama",
        "title": "TinyLlama",
        "uid": "llm-tinyllama",
        "ollama_pull": "tinyllama",
        "description": "1.1B parameter model — fast baseline for laptop testing.",
    },
    {
        "id": "phi3:mini",
        "title": "Phi-3 Mini",
        "uid": "llm-phi3-mini",
        "ollama_pull": "phi3:mini",
        "description": "3.8B Microsoft Phi-3 — lightweight second model for comparison.",
    },
]


def model_filter(model: str | None) -> str:
    if model is None:
        return ""
    return f'model="{model}"'


def model_label_selector(model: str | None) -> str:
    label = model_filter(model)
    if not label:
        return ""
    return "{" + label + "}"


def model_regex_selector() -> str:
    return '{model=~"$model"}'


def with_labels(*parts: str) -> str:
    labels = ",".join(part for part in parts if part)
    return "{" + labels + "}" if labels else ""


def prom_avg_latency_ms(dur_sum: str, dur_count: str) -> str:
    """Cumulative average in ms — instant query friendly for sparse traffic."""
    return (
        f"(((sum({dur_sum}) / sum({dur_count})) and sum({dur_count}) > 0) * 1000) or vector(0)"
    )


def prom_sum_or_zero(expr: str) -> str:
    return f"({expr}) or vector(0)"


def prom_failed_requests(failure_expr: str) -> str:
    """Always return a scalar (avoids Grafana 'No data' when failure series are absent)."""
    return f"(sum(llm_requests_total{{status=~'failure|error'}}) * 0) + ({failure_expr})"


def prom_quantile_ms(dur_bucket: str, q: float) -> str:
    """Cumulative histogram quantile (works with few samples; increase() often returns NaN)."""
    return f"((histogram_quantile({q}, sum({dur_bucket}) by (le)) or vector(0)) * 1000)"


def prom_tps_p50(tps_bucket: str) -> str:
    return f"histogram_quantile(0.50, sum({tps_bucket}) by (le)) or vector(0)"


NO_FAILURES_MAPPINGS = [
    {
        "type": "value",
        "options": {
            "0": {"text": "✓ No Failed Requests", "color": NSE_GREEN, "index": 0},
        },
    },
    {
        "type": "special",
        "options": {
            "null": {"text": "✓ No Failed Requests", "color": NSE_GREEN, "index": 0},
        },
    },
]


def stat_panel(
    panel_id: int,
    title: str,
    expr: str,
    unit: str,
    x: int,
    y: int,
    w: int = 6,
    h: int = 4,
    extra_fc: dict | None = None,
    *,
    instant: bool = True,
    text_mode: str = "value",
):
    fc = {
        "defaults": {
            "unit": unit,
            "decimals": 1 if unit == "ms" else 0,
            "noValue": "—",
            **NSE_STAT_DEFAULTS,
        },
        "overrides": [],
    }
    if extra_fc:
        fc["defaults"].update(extra_fc)
    return {
        "datasource": {"type": "prometheus", "uid": "prometheus"},
        "fieldConfig": fc,
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "id": panel_id,
        "options": {
            "colorMode": "value",
            "graphMode": "none",
            "justifyMode": "center",
            "orientation": "auto",
            "reduceOptions": {"calcs": ["lastNotNull"], "fields": "", "values": False},
            "textMode": text_mode,
            "wideLayout": True,
            "text": {"titleSize": 14, "valueSize": 28},
        },
        "pluginVersion": "11.0.0",
        "targets": [
            {
                "datasource": {"type": "prometheus", "uid": "prometheus"},
                "expr": expr,
                "legendFormat": title,
                "refId": "A",
                "instant": instant,
                "range": not instant,
                "interval": "",
            }
        ],
        "title": title,
        "type": "stat",
    }


def failed_requests_panel(panel_id: int, expr: str, x: int, y: int):
    return stat_panel(
        panel_id,
        "Failed Requests",
        prom_failed_requests(prom_sum_or_zero(expr)),
        "short",
        x,
        y,
        w=6,
        h=4,
        extra_fc={
            "color": {"mode": "fixed", "fixedColor": NSE_GREEN},
            "mappings": NO_FAILURES_MAPPINGS,
            "thresholds": {
                "mode": "absolute",
                "steps": [
                    {"color": NSE_GREEN, "value": None},
                    {"color": NSE_RED, "value": 1},
                ],
            },
        },
        text_mode="value",
    )


def timeseries_panel(panel_id: int, title: str, expr: str, unit: str, x: int, y: int, w: int = 12, h: int = 8):
    return {
        "datasource": {"type": "prometheus", "uid": "prometheus"},
        "fieldConfig": {
            "defaults": {
                "unit": unit,
                "color": {"mode": "palette-classic"},
                "custom": {"lineWidth": 2, "fillOpacity": 12},
            },
            "overrides": [],
        },
        "gridPos": {"h": h, "w": w, "x": x, "y": y},
        "id": panel_id,
        "options": {
            "legend": {"displayMode": "list", "placement": "bottom", "showLegend": True},
            "tooltip": {"mode": "multi", "sort": "none"},
        },
        "targets": [
            {
                "datasource": {"type": "prometheus", "uid": "prometheus"},
                "expr": expr,
                "legendFormat": "{{model}} {{status}}",
                "refId": "A",
            }
        ],
        "title": title,
        "type": "timeseries",
    }


def build_stat_panels(model: str | None, regex: bool = False, start_y: int = 0) -> list[dict]:
    if regex:
        sel = model_regex_selector()
        req = f"llm_requests_total{sel}"
        dur_sum = f"llm_request_duration_seconds_sum{sel}"
        dur_count = f"llm_request_duration_seconds_count{sel}"
        dur_bucket = f"llm_request_duration_seconds_bucket{sel}"
        prompt = f"llm_prompt_tokens_total{sel}"
        completion = f"llm_completion_tokens_total{sel}"
        total = f"llm_total_tokens_total{sel}"
        tps_bucket = f"llm_output_tokens_per_second_bucket{sel}"
        inflight = f"llm_requests_in_flight{sel}"
        success = f'sum(llm_requests_total{{status="success",model=~"$model"}})'
        failure = f'sum(llm_requests_total{{status="failure",model=~"$model"}})'
    elif model:
        sel = model_label_selector(model)
        req = f"llm_requests_total{sel}"
        dur_sum = f"llm_request_duration_seconds_sum{sel}"
        dur_count = f"llm_request_duration_seconds_count{sel}"
        dur_bucket = f"llm_request_duration_seconds_bucket{sel}"
        prompt = f"llm_prompt_tokens_total{sel}"
        completion = f"llm_completion_tokens_total{sel}"
        total = f"llm_total_tokens_total{sel}"
        tps_bucket = f"llm_output_tokens_per_second_bucket{sel}"
        inflight = f"llm_requests_in_flight{sel}"
        success = f'sum(llm_requests_total{{status="success",model="{model}"}})'
        failure = f'sum(llm_requests_total{{status="failure",model="{model}"}})'
    else:
        req = "llm_requests_total"
        dur_sum = "llm_request_duration_seconds_sum"
        dur_count = "llm_request_duration_seconds_count"
        dur_bucket = "llm_request_duration_seconds_bucket"
        prompt = "llm_prompt_tokens_total"
        completion = "llm_completion_tokens_total"
        total = "llm_total_tokens_total"
        tps_bucket = "llm_output_tokens_per_second_bucket"
        inflight = "llm_requests_in_flight"
        success = 'sum(llm_requests_total{status="success"})'
        failure = 'sum(llm_requests_total{status="failure"})'

    return [
        stat_panel(1, "Total Requests", f"sum({req})", "short", 0, start_y),
        stat_panel(2, "Average Latency", prom_avg_latency_ms(dur_sum, dur_count), "ms", 6, start_y),
        stat_panel(3, "P50 Latency", prom_quantile_ms(dur_bucket, 0.50), "ms", 12, start_y),
        stat_panel(4, "P95 Latency", prom_quantile_ms(dur_bucket, 0.95), "ms", 18, start_y),
        stat_panel(5, "P99 Latency", prom_quantile_ms(dur_bucket, 0.99), "ms", 0, start_y + 4),
        stat_panel(6, "Prompt Tokens", f"sum({prompt})", "short", 6, start_y + 4),
        stat_panel(7, "Completion Tokens", f"sum({completion})", "short", 12, start_y + 4),
        stat_panel(8, "Total Tokens", f"sum({total})", "short", 18, start_y + 4),
        stat_panel(9, "Tokens Per Second", prom_tps_p50(tps_bucket), "short", 0, start_y + 8),
        stat_panel(10, "Requests Per Minute", f"sum(rate({req}[1m])) * 60", "short", 6, start_y + 8),
        stat_panel(11, "Success Requests", prom_sum_or_zero(success), "short", 12, start_y + 8),
        failed_requests_panel(12, failure, 18, start_y + 8),
        stat_panel(
            13,
            "Ollama Health",
            "ollama_up",
            "short",
            0,
            start_y + 12,
            extra_fc={
                "color": {"mode": "fixed", "fixedColor": NSE_GREEN},
                "thresholds": {
                    "mode": "absolute",
                    "steps": [{"color": NSE_RED, "value": None}, {"color": NSE_GREEN, "value": 1}],
                },
            },
        ),
        stat_panel(14, "In-Flight Requests", f"sum({inflight})", "short", 6, start_y + 12),
    ]


def loki_panel(panel_id: int, model: str | None, y: int):
    expr = '{job="ollama_exporter"} | json'
    if model:
        expr = f'{{job="ollama_exporter", model="{model}"}} | json'
    return {
        "datasource": {"type": "loki", "uid": "loki"},
        "gridPos": {"h": 8, "w": 12, "x": 12, "y": y},
        "id": panel_id,
        "options": {
            "dedupStrategy": "none",
            "enableLogDetails": True,
            "prettifyLogMessage": False,
            "showCommonLabels": False,
            "showLabels": False,
            "showTime": True,
            "sortOrder": "Descending",
            "wrapLogMessage": True,
        },
        "targets": [{"datasource": {"type": "loki", "uid": "loki"}, "expr": expr, "refId": "A"}],
        "title": "Recent Prompt Logs",
        "type": "logs",
    }


def model_dashboard(model_cfg: dict) -> dict:
    model = model_cfg["id"]
    sel = model_label_selector(model)
    panels = build_stat_panels(model)
    panels.extend(
        [
            timeseries_panel(13, "Request Rate", f"sum(rate(llm_requests_total{sel}[5m])) by (status)", "reqps", 0, 12),
            timeseries_panel(
                14,
                "Average Latency Over Time",
                f"sum(rate(llm_request_duration_seconds_sum{sel}[5m])) / sum(rate(llm_request_duration_seconds_count{sel}[5m]))",
                "s",
                12,
                12,
            ),
            timeseries_panel(15, "Token Rate", f"sum(rate(llm_total_tokens_total{sel}[5m]))", "short", 0, 20),
            loki_panel(16, model, 20),
        ]
    )
    return dashboard_shell(
        title=f"LLM — {model_cfg['title']}",
        uid=model_cfg["uid"],
        tags=["llm", "ollama", model_cfg["id"], "per-model"],
        panels=panels,
        description=model_cfg["description"],
    )


def all_models_dashboard() -> dict:
    panels = build_stat_panels(None, regex=True)

    comparison_row_y = 16
    panels.extend(
        [
            {
                "collapsed": False,
                "gridPos": {"h": 1, "w": 24, "x": 0, "y": comparison_row_y},
                "id": 100,
                "panels": [],
                "title": "Model Comparison",
                "type": "row",
            },
            timeseries_panel(
                101,
                "Request Rate By Model",
                "sum(rate(llm_requests_total[5m])) by (model, status)",
                "reqps",
                0,
                comparison_row_y + 1,
            ),
            timeseries_panel(
                102,
                "Average Latency By Model",
                "sum(rate(llm_request_duration_seconds_sum[5m])) by (model) / sum(rate(llm_request_duration_seconds_count[5m])) by (model)",
                "s",
                12,
                comparison_row_y + 1,
            ),
            timeseries_panel(
                103,
                "P95 Latency By Model",
                "histogram_quantile(0.95, sum(llm_request_duration_seconds_bucket) by (le, model)) * 1000",
                "s",
                0,
                comparison_row_y + 9,
            ),
            timeseries_panel(
                104,
                "Tokens Per Second By Model",
                "histogram_quantile(0.50, sum(rate(llm_output_tokens_per_second_bucket[5m])) by (le, model))",
                "short",
                12,
                comparison_row_y + 9,
            ),
            timeseries_panel(
                105,
                "Total Tokens Rate By Model",
                "sum(rate(llm_total_tokens_total[5m])) by (model)",
                "short",
                0,
                comparison_row_y + 17,
            ),
            timeseries_panel(
                106,
                "Failures By Model",
                "sum(rate(llm_request_failures_total[5m])) by (model, reason)",
                "short",
                12,
                comparison_row_y + 17,
            ),
            loki_panel(107, None, comparison_row_y + 25),
        ]
    )

    for model_cfg in MODELS:
        model = model_cfg["id"]
        row_y = comparison_row_y + 33 + MODELS.index(model_cfg) * 13
        panels.append(
            {
                "collapsed": False,
                "gridPos": {"h": 1, "w": 24, "x": 0, "y": row_y},
                "id": 200 + MODELS.index(model_cfg),
                "panels": [],
                "title": model_cfg["title"],
                "type": "row",
            }
        )
        sub = build_stat_panels(model, start_y=row_y + 1)
        for p in sub:
            p["id"] = p["id"] + 300 + MODELS.index(model_cfg) * 20
        panels.extend(sub)

    return dashboard_shell(
        title="LLM — All Models",
        uid="llm-all-models",
        tags=["llm", "ollama", "multi-model"],
        panels=panels,
        description="Cross-model comparison with per-model summary rows.",
        templating=[
            {
                "current": {"selected": True, "text": "All", "value": "$__all"},
                "datasource": {"type": "prometheus", "uid": "prometheus"},
                "definition": "label_values(llm_requests_total, model)",
                "includeAll": True,
                "allValue": ".*",
                "multi": True,
                "name": "model",
                "label": "Model",
                "query": "label_values(llm_requests_total, model)",
                "refresh": 2,
                "type": "query",
            }
        ],
    )


def dashboard_shell(*, title: str, uid: str, tags: list[str], panels: list[dict], description: str = "", templating: list | None = None):
    return {
        "annotations": {"list": []},
        "description": description,
        "editable": True,
        "fiscalYearStartMonth": 0,
        "graphTooltip": 1,
        "id": None,
        "links": [],
        "liveNow": False,
        "panels": panels,
        "refresh": "5s",
        "schemaVersion": 39,
        "style": "light",
        "tags": tags + ["nse"],
        "templating": {"list": templating or []},
        "time": {"from": "now-30m", "to": "now"},
        "timezone": "browser",
        "title": title,
        "uid": uid,
        "version": 2,
    }


def write_dashboard(path: Path, dashboard: dict):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(dashboard, indent=2), encoding="utf-8")
    print(f"wrote {path}")


def main():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for model_cfg in MODELS:
        dash = model_dashboard(model_cfg)
        write_dashboard(OUT_DIR / f"llm-{model_cfg['uid'].replace('llm-', '')}.json", dash)
    write_dashboard(OUT_DIR / "llm-all-models.json", all_models_dashboard())
    legacy = deepcopy(all_models_dashboard())
    legacy["title"] = "LLM Observability POC"
    legacy["uid"] = "llm-observability-poc"
    write_dashboard(OUT_DIR / "llm-observability.json", legacy)


if __name__ == "__main__":
    main()
