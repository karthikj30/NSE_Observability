"""Prometheus metrics: per API key / team / project + host infra (shared with Grafana)."""

from __future__ import annotations

import threading

from prometheus_client import Counter, Gauge, Histogram

from monitoring.infra import read_infra_metrics
from monitoring.store import list_api_keys

# Per-identity LLM usage (labels align with Grafana dashboard queries).
API_KEY_PROMPT_TOKENS = Counter(
    "llm_api_key_prompt_tokens_total",
    "Prompt tokens consumed per API key.",
    ["api_key", "team", "project", "model"],
)
API_KEY_COMPLETION_TOKENS = Counter(
    "llm_api_key_completion_tokens_total",
    "Completion tokens consumed per API key.",
    ["api_key", "team", "project", "model"],
)
API_KEY_REQUESTS = Counter(
    "llm_api_key_requests_total",
    "HTTP LLM requests per API key.",
    ["api_key", "team", "project", "model", "status"],
)
API_KEY_LATENCY = Histogram(
    "llm_api_key_request_duration_seconds",
    "Request latency per API key.",
    ["api_key", "team", "project", "model"],
    buckets=(0.1, 0.25, 0.5, 1, 2, 5, 10, 30, 60, 120),
)

TEAM_TOTAL_TOKENS = Gauge(
    "llm_team_total_tokens",
    "Aggregated total tokens per team (synced from DB).",
    ["team"],
)
PROJECT_TOTAL_TOKENS = Gauge(
    "llm_project_total_tokens",
    "Aggregated total tokens per project (synced from DB).",
    ["project", "team"],
)

GPU_USAGE = Gauge("host_gpu_usage_percent", "GPU utilization percent.")
GPU_MEMORY = Gauge("host_gpu_memory_usage_percent", "GPU memory utilization percent.")
GPU_TEMP = Gauge("host_gpu_temperature_celsius", "GPU temperature in Celsius.")
GPU_DEVICE_USAGE = Gauge(
    "host_gpu_device_usage_percent",
    "GPU utilization percent by physical GPU.",
    ["gpu", "name"],
)
GPU_DEVICE_MEMORY = Gauge(
    "host_gpu_device_memory_usage_percent",
    "GPU memory utilization percent by physical GPU.",
    ["gpu", "name"],
)
GPU_DEVICE_TEMP = Gauge(
    "host_gpu_device_temperature_celsius",
    "GPU temperature in Celsius by physical GPU.",
    ["gpu", "name"],
)
CPU_USAGE = Gauge("host_cpu_usage_percent", "CPU utilization percent.")
RAM_USAGE = Gauge("host_ram_usage_percent", "RAM utilization percent.")

_SYNC_LOCK = threading.Lock()
_LAST_SYNC: dict[str, float] = {}


def _clear_labeled_gauge(gauge: Gauge) -> None:
    clear = getattr(gauge, "clear", None)
    if callable(clear):
        clear()


def observe_api_key_request(
    *,
    api_key: str,
    team: str,
    project: str,
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    latency_ms: float,
    status: str = "success",
) -> None:
    labels = dict(api_key=api_key, team=team, project=project, model=model)
    API_KEY_PROMPT_TOKENS.labels(**labels).inc(prompt_tokens)
    API_KEY_COMPLETION_TOKENS.labels(**labels).inc(completion_tokens)
    API_KEY_REQUESTS.labels(**labels, status=status).inc()
    API_KEY_LATENCY.labels(**labels).observe(latency_ms / 1000.0)


def sync_metrics_from_db() -> None:
    """Refresh gauges from DB + host sensors (called on /metrics scrape)."""
    with _SYNC_LOCK:
        infra = read_infra_metrics()
        GPU_USAGE.set(infra["gpu_usage_percent"])
        GPU_MEMORY.set(infra["gpu_memory_percent"])
        GPU_TEMP.set(infra["gpu_temp_celsius"])
        _clear_labeled_gauge(GPU_DEVICE_USAGE)
        _clear_labeled_gauge(GPU_DEVICE_MEMORY)
        _clear_labeled_gauge(GPU_DEVICE_TEMP)
        for gpu in infra.get("gpus") or []:
            label = f"gpu{int(gpu.get('index', 0)) + 1}"
            name = str(gpu.get("name") or label)
            labels = {"gpu": label, "name": name}
            GPU_DEVICE_USAGE.labels(**labels).set(float(gpu.get("usage_percent") or 0))
            GPU_DEVICE_MEMORY.labels(**labels).set(float(gpu.get("memory_percent") or 0))
            GPU_DEVICE_TEMP.labels(**labels).set(float(gpu.get("temp_celsius") or 0))
        CPU_USAGE.set(infra["cpu_usage_percent"])
        RAM_USAGE.set(infra.get("ram_usage_percent", 0))

        team_totals: dict[str, int] = {}
        for row in list_api_keys():
            team = row["team"]
            project = row["project"]
            total = int(row.get("total_tokens") or 0)
            team_totals[team] = team_totals.get(team, 0) + total
            PROJECT_TOTAL_TOKENS.labels(project=project, team=team).set(total)
        for team, total in team_totals.items():
            TEAM_TOTAL_TOKENS.labels(team=team).set(total)
