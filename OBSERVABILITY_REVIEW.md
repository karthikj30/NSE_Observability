# LLM Monitoring POC Review

## Repository structure (Conda-only)

```text
llm-monitoring-poc/
  environment.yml
  README.md
  OBSERVABILITY_REVIEW.md
  ollama-exporter/
    exporter.py
    requirements.txt
  prometheus/
    prometheus.yml
    alert-rules.yml
  loki/
    loki-config.yml
  grafana/
    provisioning/
    dashboards/
  scripts/
    setup.ps1
    install-tools.ps1
    start-stack.ps1
    stop-stack.ps1
    status.ps1
    generate-traffic.ps1
    build-dashboards.py
    lib/stack.ps1
```

Docker, `docker-compose.yml`, and container images have been **removed**. Grafana and Loki run as portable binaries under `.tools/` (downloaded by `install-tools.ps1`).

## Runtime components

| Component | How it runs |
|-----------|-------------|
| Python exporter | `conda run -n llm-monitoring-poc python ollama-exporter/exporter.py` |
| Prometheus | Portable binary in `.tools/prometheus-*` |
| Grafana | Portable OSS zip in `.tools/grafana-*` |
| Loki | Portable binary in `.tools/loki/loki.exe` |
| Ollama | Host install on `127.0.0.1:11434` |

## Request flow

```text
Client
  -> GET /test or POST /generate on exporter:8000
  -> exporter creates or accepts request_id
  -> exporter forwards prompt to Ollama /api/generate
  -> Ollama runs model (tinyllama, phi3:mini, ...)
  -> exporter extracts prompt_eval_count, eval_count, eval_duration
  -> exporter updates Prometheus metrics
  -> exporter writes JSONL and CSV
  -> exporter pushes to Loki http://127.0.0.1:3100
  -> client receives response + observability metadata

Prometheus scrapes /metrics every 5s
Grafana queries Prometheus + Loki
```

## Observability coverage

**Implemented:**

- Request counting, latency histograms, p95, tokens, tokens/sec
- Per-request IDs, JSONL/CSV logs, prompt hash stats
- Loki log exploration in Grafana
- Per-model dashboards (TinyLlama, Phi-3 Mini)
- All-models comparison dashboard
- Prometheus alert rules

**Not yet implemented:**

- OpenTelemetry tracing
- Per-user / API-key attribution
- Streaming metrics
- Alertmanager notifications
- DCGM GPU metrics (optional localhost:9400 scrape commented in prometheus.yml)

## Production roadmap

1. **PoC** — Current Conda stack on laptop
2. **Identity** — Auth, teams, redacted prompts by default
3. **Serving** — LiteLLM / vLLM native metrics
4. **GPU** — DCGM Exporter per node
5. **Traces** — OpenTelemetry + `request_id` correlation
6. **Ops** — Alertmanager, SLOs, retention, RBAC

## Cardinality warning

`llm_prompt_request_duration_seconds` uses `prompt_hash` labels — fine for PoC only. In production, keep prompt detail in Loki/traces, not Prometheus.
