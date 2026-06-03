# LLM Monitoring POC — Testing Guide

How to verify the observability stack end-to-end: health checks, traffic generation, Prometheus metrics, Grafana dashboards, logs, and alerts.

For initial installation, see `SETUP.MD`. For architecture overview, see `README.md`.

---

## Before you test

1. **Setup completed:** `.\scripts\setup.ps1`
2. **Models pulled:**
   ```powershell
   ollama pull tinyllama
   ollama pull phi3:mini
   ```
3. **Stack running:**
   ```powershell
   .\scripts\start-stack.ps1
   ```
4. **Ollama reachable:**
   ```powershell
   curl http://localhost:11434/api/version
   ```

---

## Quick test flow (recommended order)

```powershell
# 1. Health check all services
.\scripts\status.ps1

# 2. Generate sample traffic (both models)
.\scripts\generate-traffic.ps1

# 3. Optional: bulk traffic for TinyLlama (fills graphs faster)
for ($i=1; $i -le 20; $i++) {
  Invoke-RestMethod `
    -Uri "http://localhost:8000/generate" `
    -Method Post `
    -ContentType "application/json" `
    -Body '{"model":"tinyllama","prompt":"Explain Docker in one sentence"}' | Out-Null
  Write-Host "Request $i done"
}

# 4. Open UIs
# Grafana:     http://localhost:3000  (admin / admin)
# Prometheus:  http://localhost:9090
# Exporter:    http://localhost:8000
```

**Expected:** `status.ps1` shows `[OK]` for Grafana, Prometheus, Loki, Exporter, and Ollama. Grafana dashboards under **Dashboards → LLM Observability** show non-zero values after traffic.

---

## Service endpoints

| Service | Port | URL | What to check |
|---------|------|-----|---------------|
| Grafana | 3000 | http://localhost:3000 | Login, dashboards, datasources |
| Prometheus | 9090 | http://localhost:9090 | Targets UP, PromQL queries, alerts |
| Loki | 3100 | http://localhost:3100 | API only (404 on `/` is normal) |
| Exporter | 8000 | http://localhost:8000 | Health, metrics, generate API |
| Ollama | 11434 | http://localhost:11434 | Model inference |

---

## Step 1 — Stack health check

```powershell
.\scripts\status.ps1
```

**Expected output:**

| Check | Expected |
|-------|----------|
| PID files | `prometheus`, `loki`, `grafana`, `exporter` → **running** |
| Grafana | `[OK] -> 200` |
| Prometheus | `[OK] -> 200` |
| Loki | `[OK] -> 200` |
| Exporter | `[OK] -> 200` |
| Ollama | `[OK] -> 200` |

**Manual checks:**

```powershell
Invoke-RestMethod "http://localhost:8000/health"
Invoke-RestMethod "http://localhost:11434/api/tags"
```

**Exporter health response fields:**

| Field | Meaning |
|-------|---------|
| `ollama_up` | `true` = Ollama reachable |
| `ollama_base_url` | Default `http://127.0.0.1:11434` |
| `log_prompt_text` | Whether full prompts are logged |
| `loki_enabled` | Whether logs are pushed to Loki |

---

## Step 2 — Exporter API tests

Open http://localhost:8000 for endpoint discovery, or run:

### Quick test (GET)

```powershell
Invoke-RestMethod "http://localhost:8000/test?model=tinyllama"
Invoke-RestMethod "http://localhost:8000/test?model=phi3:mini"
```

### Custom generation (POST)

```powershell
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/generate" `
  -ContentType "application/json" `
  -Body '{"model":"phi3:mini","prompt":"Explain LLM observability in two sentences."}'
```

**POST `/generate` body parameters:**

| Parameter | Required | Description |
|-----------|----------|-------------|
| `model` | Yes | Ollama model name (e.g. `tinyllama`, `phi3:mini`) |
| `prompt` | Yes | Text sent to the model |

**Optional header:** `X-Request-ID` — custom request ID (otherwise UUID).

**Successful response fields:**

| Field | Description |
|-------|-------------|
| `request_id` | Unique ID for this request |
| `model` | Model used |
| `status` | `success` or `failure` |
| `response` | Ollama completion text (on success) |
| `observability.latency_ms` | End-to-end latency |
| `observability.prompt_tokens` | Input tokens |
| `observability.completion_tokens` | Output tokens |
| `observability.total_tokens` | Sum of prompt + completion |
| `observability.tokens_per_second` | Derived from Ollama eval stats |

### Recent requests and slow prompts

```powershell
Invoke-RestMethod "http://localhost:8000/requests?limit=20"
Invoke-RestMethod "http://localhost:8000/slow-prompts?limit=10"
Invoke-RestMethod "http://localhost:8000/prompts?limit=50"
```

### Raw Prometheus metrics from exporter

```powershell
Invoke-WebRequest "http://localhost:8000/metrics" -UseBasicParsing | Select-Object -ExpandProperty Content
```

Or open http://localhost:8000/metrics in the browser.

---

## Step 3 — Prometheus verification

### Scrape targets

Open http://localhost:9090/targets

| Job | Target | Expected state |
|-----|--------|----------------|
| `ollama_exporter` | `localhost:8000` | **UP** |
| `prometheus` | `localhost:9090` | **UP** |

### Prometheus configuration parameters

From `prometheus/prometheus.yml`:

| Parameter | Value | Meaning |
|-----------|-------|---------|
| `scrape_interval` | `5s` | How often metrics are collected |
| `evaluation_interval` | `5s` | How often alert rules are evaluated |
| `job_name: ollama_exporter` | `localhost:8000` | Exporter scrape target |

### Sanity-check queries (Prometheus → Query tab)

Run each query and click **Execute**:

```promql
# Exporter scrape target healthy
up{job="ollama_exporter"}

# Ollama reachable via exporter
ollama_up

# Total requests (all models)
sum(llm_requests_total)

# Requests by model and status
sum(llm_requests_total) by (model, status)

# TinyLlama only
sum(llm_requests_total{model="tinyllama"})
```

**Expected after at least one successful request:**

| Query | Expected |
|-------|----------|
| `up{job="ollama_exporter"}` | `1` |
| `ollama_up` | `1` |
| `sum(llm_requests_total)` | ≥ `1` (increases with traffic) |

---

## Step 4 — Prometheus metrics reference

All metrics are exposed at http://localhost:8000/metrics and scraped by Prometheus every **5 seconds**.

### Counters

| Metric | Labels | Description |
|--------|--------|-------------|
| `llm_requests_total` | `model`, `status` | Total requests through the exporter (`status`: `success` / `failure`) |
| `llm_request_failures_total` | `model`, `reason` | Failed requests with failure reason |
| `llm_prompt_tokens_total` | `model` | Cumulative prompt/input tokens |
| `llm_completion_tokens_total` | `model` | Cumulative completion/output tokens |
| `llm_total_tokens_total` | `model` | Cumulative prompt + completion tokens |

### Histograms

| Metric | Labels | Description |
|--------|--------|-------------|
| `llm_request_duration_seconds` | `model` | End-to-end request latency (buckets: 0.25s … 300s) |
| `llm_prompt_request_duration_seconds` | `model`, `prompt_hash`, `status` | Per-prompt latency (PoC only — high cardinality) |
| `llm_output_tokens_per_second` | `model` | Output tokens/sec from Ollama eval stats |

Histograms also expose `_bucket`, `_sum`, and `_count` suffix series for PromQL.

### Gauges

| Metric | Labels | Description |
|--------|--------|-------------|
| `ollama_up` | — | `1` = Ollama API reachable, `0` = down |
| `llm_requests_in_flight` | `model` | Currently processing requests |
| `llm_last_success_timestamp_seconds` | `model` | Unix time of last successful request |
| `llm_last_request_latency_ms` | `model`, `status` | Latency of the most recent request |

### Built-in Prometheus metrics

| Metric | Description |
|--------|-------------|
| `up{job="ollama_exporter"}` | Whether Prometheus can scrape the exporter |
| `scrape_duration_seconds` | Time taken to scrape the target |

---

## Step 5 — PromQL queries (copy/paste)

Use **`sum()`** when aggregating counters that have labels. Filter by model with `{model="tinyllama"}` or `{model="phi3:mini"}`.

### Totals and health

```promql
sum(llm_requests_total)
sum(llm_requests_total{model="tinyllama"})
sum(llm_requests_total{status="success"})
sum(llm_requests_total{status="failure"})
ollama_up
sum(llm_requests_in_flight)
```

### Token metrics

```promql
sum(llm_prompt_tokens_total{model="tinyllama"})
sum(llm_completion_tokens_total{model="tinyllama"})
sum(llm_total_tokens_total{model="tinyllama"})
sum(rate(llm_total_tokens_total[5m]))
```

### Latency

```promql
# Average latency (seconds)
sum(rate(llm_request_duration_seconds_sum{model="tinyllama"}[5m]))
/
sum(rate(llm_request_duration_seconds_count{model="tinyllama"}[5m]))

# P95 latency (seconds)
histogram_quantile(
  0.95,
  sum(rate(llm_request_duration_seconds_bucket{model="tinyllama"}[5m])) by (le)
)
```

### Throughput

```promql
# Requests per minute
sum(rate(llm_requests_total{model="tinyllama"}[1m])) * 60

# Request rate by status (req/s)
sum(rate(llm_requests_total{model="tinyllama"}[5m])) by (status)

# Average output tokens/sec
sum(rate(llm_output_tokens_per_second_sum{model="tinyllama"}[5m]))
/
sum(rate(llm_output_tokens_per_second_count{model="tinyllama"}[5m]))

# Median output tokens/sec (p50)
histogram_quantile(
  0.50,
  sum(rate(llm_output_tokens_per_second_bucket{model="tinyllama"}[5m])) by (le)
)
```

### Cross-model comparison

```promql
sum(rate(llm_requests_total[5m])) by (model, status)
sum(rate(llm_request_duration_seconds_sum[5m])) by (model)
/
sum(rate(llm_request_duration_seconds_count[5m])) by (model)
sum(rate(llm_request_failures_total[5m])) by (model, reason)
```

---

## Step 6 — Grafana verification

### Login and datasources

1. Open http://localhost:3000
2. Login: **admin** / **admin**
3. **Connections → Data sources** — confirm:
   - **Prometheus** → `http://localhost:9090` (default)
   - **Loki** → `http://localhost:3100`

### Dashboards

Go to **Dashboards → LLM Observability**:

| Dashboard | Filter |
|-----------|--------|
| **LLM — TinyLlama** | `model="tinyllama"` |
| **LLM — Phi-3 Mini** | `model="phi3:mini"` |
| **LLM — All Models** | All models + comparison charts |
| **LLM Observability POC** | Same as All Models (legacy title) |

**If dashboards are missing:** restart the stack (`stop-stack.ps1` then `start-stack.ps1`), or import JSON from `grafana/dashboards/`.

**Time range:** set to **Last 15 minutes** or **Last 30 minutes** after generating traffic.

---

## Step 7 — Grafana panels and queries

Each per-model dashboard includes the panels below. Queries shown for **TinyLlama** — replace `tinyllama` with `phi3:mini` for the other dashboard. **All Models** uses `{model=~"$model"}` with a model filter variable.

### Stat panels

| Panel | Visualization | PromQL (TinyLlama) |
|-------|---------------|-------------------|
| Total Requests | Stat | `sum(llm_requests_total{model="tinyllama"})` |
| Requests Per Minute | Stat | `sum(rate(llm_requests_total{model="tinyllama"}[1m])) * 60` |
| Average Latency | Stat | `sum(rate(llm_request_duration_seconds_sum{model="tinyllama"}[5m])) / sum(rate(llm_request_duration_seconds_count{model="tinyllama"}[5m]))` |
| P95 Latency | Stat | `histogram_quantile(0.95, sum(rate(llm_request_duration_seconds_bucket{model="tinyllama"}[5m])) by (le))` |
| Prompt Tokens | Stat | `sum(llm_prompt_tokens_total{model="tinyllama"})` |
| Completion Tokens | Stat | `sum(llm_completion_tokens_total{model="tinyllama"})` |
| Total Tokens | Stat | `sum(llm_total_tokens_total{model="tinyllama"})` |
| Tokens Per Second | Stat | `histogram_quantile(0.50, sum(rate(llm_output_tokens_per_second_bucket{model="tinyllama"}[5m])) by (le))` |
| Success Requests | Stat | `sum(llm_requests_total{status="success",model="tinyllama"})` |
| Failed Requests | Stat | `sum(llm_requests_total{status="failure",model="tinyllama"})` |
| Ollama Health | Stat | `ollama_up` |
| In-Flight Requests | Stat | `sum(llm_requests_in_flight{model="tinyllama"})` |

**Ollama Health thresholds:** red when `0`, green when `1`.

### Time series panels

| Panel | Visualization | PromQL (TinyLlama) |
|-------|---------------|-------------------|
| Request Rate | Time series | `sum(rate(llm_requests_total{model="tinyllama"}[5m])) by (status)` |
| Average Latency Over Time | Time series | `sum(rate(llm_request_duration_seconds_sum{model="tinyllama"}[5m])) / sum(rate(llm_request_duration_seconds_count{model="tinyllama"}[5m]))` |
| Token Rate | Time series | `sum(rate(llm_total_tokens_total{model="tinyllama"}[5m]))` |

### All Models — comparison panels

| Panel | PromQL |
|-------|--------|
| Request Rate By Model | `sum(rate(llm_requests_total[5m])) by (model, status)` |
| Average Latency By Model | `sum(rate(llm_request_duration_seconds_sum[5m])) by (model) / sum(rate(llm_request_duration_seconds_count[5m])) by (model)` |
| P95 Latency By Model | `histogram_quantile(0.95, sum(rate(llm_request_duration_seconds_bucket[5m])) by (le, model))` |
| Tokens/sec By Model (p50) | `histogram_quantile(0.50, sum(rate(llm_output_tokens_per_second_bucket[5m])) by (le, model))` |
| Token Rate By Model | `sum(rate(llm_total_tokens_total[5m])) by (model)` |
| Failure Rate By Model | `sum(rate(llm_request_failures_total[5m])) by (model, reason)` |

### Log panel (Loki)

| Panel | Query |
|-------|-------|
| Recent Prompt Logs | `{job="ollama_exporter", model="tinyllama"} \| json` |

---

## Step 8 — Manual Grafana dashboard (8 core panels)

If you prefer building a dashboard yourself:

| # | Title | Viz | PromQL (TinyLlama) |
|---|-------|-----|-------------------|
| 1 | Total Requests | Stat | `sum(llm_requests_total{model="tinyllama"})` |
| 2 | Ollama Health | Stat | `ollama_up` |
| 3 | Prompt Tokens | Stat | `sum(llm_prompt_tokens_total{model="tinyllama"})` |
| 4 | Completion Tokens | Stat | `sum(llm_completion_tokens_total{model="tinyllama"})` |
| 5 | Total Tokens | Gauge | `sum(llm_total_tokens_total{model="tinyllama"})` |
| 6 | Average Latency | Time series | `sum(rate(llm_request_duration_seconds_sum{model="tinyllama"}[5m])) / sum(rate(llm_request_duration_seconds_count{model="tinyllama"}[5m]))` |
| 7 | Requests per Minute | Time series | `sum(rate(llm_requests_total{model="tinyllama"}[1m])) * 60` |
| 8 | Output Tokens/sec | Gauge | `sum(rate(llm_output_tokens_per_second_sum{model="tinyllama"}[5m])) / sum(rate(llm_output_tokens_per_second_count{model="tinyllama"}[5m]))` |

**Expected after ~20 TinyLlama requests:**

| Metric | Rough expectation |
|--------|-------------------|
| Total Requests | ≥ 20 |
| Ollama Health | `1` |
| Prompt / completion tokens | Increase with each request |
| Output tokens/sec | Often ~20–80 on a laptop (varies by hardware) |

---

## Step 9 — Log verification

Per-request logs are written on every `/generate` and `/test` call.

| File | Format | Location |
|------|--------|----------|
| `requests.jsonl` | JSON Lines | `logs/requests.jsonl` |
| `requests.csv` | CSV | `logs/requests.csv` |

**Log record fields:**

| Field | Description |
|-------|-------------|
| `timestamp` | UTC ISO timestamp |
| `request_id` | Unique request ID |
| `model` | Model name |
| `status` | `success` or `failure` |
| `prompt_hash` | SHA hash of prompt |
| `prompt_preview` | First 120 chars of prompt |
| `prompt` | Full prompt (only if `LOG_PROMPT_TEXT=true`) |
| `latency_ms` | Request duration in milliseconds |
| `prompt_tokens` | Input token count |
| `completion_tokens` | Output token count |
| `total_tokens` | Sum of prompt + completion |
| `tokens_per_second` | Output throughput |
| `reason` | Failure reason (if failed) |
| `error` | Error message (if failed) |

**Check logs in PowerShell:**

```powershell
Get-Content logs\requests.jsonl -Tail 5
Import-Csv logs\requests.csv | Select-Object -Last 5 | Format-Table
```

---

## Step 10 — Prometheus alerts

View active alerts: http://localhost:9090/alerts

Rules are defined in `prometheus/alert-rules.yml`:

| Alert | Condition | Severity |
|-------|-----------|----------|
| `LLMExporterDown` | `up{job="ollama_exporter"} == 0` for 1m | critical |
| `OllamaDown` | `ollama_up == 0` for 1m | critical |
| `LLMHighFailureRate` | Failure rate > 5% over 5m | warning |
| `LLMHighP95Latency` | P95 latency > 5s for 5m | warning |
| `LLMNoRecentSuccess` | No success in last 10 minutes | warning |

**Test alert firing (optional):** stop Ollama and wait ~1 minute — `OllamaDown` should appear.

---

## Exporter environment parameters

Set in `scripts/start-stack.ps1` or your shell before starting the exporter:

| Variable | Default | Description |
|----------|---------|-------------|
| `OLLAMA_BASE_URL` | `http://127.0.0.1:11434` | Ollama API base URL |
| `DEFAULT_MODEL` | `tinyllama` | Default model for `/test` |
| `OLLAMA_TIMEOUT_SECONDS` | `180` | Request timeout to Ollama |
| `LOG_DIR` | `logs/` | Directory for CSV/JSONL logs |
| `LOG_PROMPT_TEXT` | `true` | Log full prompt text (`false` = hash + preview only) |
| `PROMPT_PREVIEW_CHARS` | `120` | Characters in `prompt_preview` |
| `LOKI_URL` | `http://127.0.0.1:3100/loki/api/v1/push` | Loki push endpoint (empty = disabled) |
| `LOKI_TIMEOUT_SECONDS` | `2` | Loki push timeout |
| `MAX_RECENT_REQUESTS` | `500` | In-memory request history size |

---

## Troubleshooting checklist

| Symptom | What to check | Fix |
|---------|---------------|-----|
| Grafana dashboards empty | No traffic yet | Run `.\scripts\generate-traffic.ps1` |
| Prometheus query returns nothing | Scrape target down | http://localhost:9090/targets → `ollama_exporter` UP |
| `ollama_up` = 0 | Ollama not running | Start Ollama; `curl http://localhost:11434/api/version` |
| Grafana shows no dashboards | Provisioning not loaded | Restart stack; check folder **LLM Observability** |
| Loki URL shows 404 | Normal — Loki is API-only | Use Grafana Explore with Loki datasource |
| Stat panel shows many values | Missing `sum()` | Use queries from this guide |
| Model errors | Model not pulled | `ollama pull tinyllama` / `ollama pull phi3:mini` |

---

## Stop the stack

```powershell
.\scripts\stop-stack.ps1
```

---

## Quick reference

```powershell
.\scripts\status.ps1              # health check
.\scripts\generate-traffic.ps1    # sample traffic
.\scripts\stop-stack.ps1          # stop all services

# URLs
# Grafana     http://localhost:3000  (admin/admin)
# Prometheus  http://localhost:9090
# Exporter    http://localhost:8000
# Ollama      http://localhost:11434
```
