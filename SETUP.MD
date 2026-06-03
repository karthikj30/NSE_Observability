# LLM Monitoring POC - Setup Guide

Complete step-by-step setup for the local LLM observability stack on **Windows**. This project uses **Conda + portable binaries only**. **Docker is not used.**

For architecture details and production roadmap, see `README.md` and `OBSERVABILITY_REVIEW.md`.

---

## What this project does

- Runs **Ollama** locally (TinyLlama, Phi-3 Mini, etc.)
- Routes LLM requests through a **Python exporter** on port **8000**
- Exposes **Prometheus** metrics (requests, latency, tokens, health)
- Stores per-request logs (**JSONL + CSV**) and pushes logs to **Loki**
- Visualizes everything in **Grafana** with per-model and all-model dashboards

```text
Client
  -> Exporter :8000
       -> Ollama :11434
       -> Prometheus metrics + CSV/JSONL logs + Loki push

Prometheus :9090 -> Grafana :3000
Loki :3100       -> Grafana (log panels)
```

---

## Prerequisites

| Software | Install link | Purpose |
|----------|--------------|---------|
| **Miniconda or Anaconda** | https://docs.conda.io/en/latest/miniconda.html | Python env for exporter |
| **Ollama** | https://ollama.com/download | Local LLM inference |

### Initialize Conda in PowerShell (once)

After installing Miniconda, open PowerShell and run:

```powershell
conda init powershell
```

Close the terminal and open a **new** PowerShell window before continuing.

### Verify prerequisites

```powershell
conda --version
ollama --version
curl http://localhost:11434/api/tags
```

Ollama must be running before you generate traffic. Start it from the Start menu or run `ollama serve` if needed.

---

## First-time setup (step by step)

All commands assume you are in the project folder:

```powershell
cd C:\Users\Admin\Documents\Codex\2026-06-01\hey-think-as-a-software-devloper\llm-monitoring-poc
```

Adjust the path if your clone lives elsewhere.

### Step 1 - Optional: clean a broken conda env

Only needed if a previous `setup.ps1` failed partway:

```powershell
conda env remove -n llm-monitoring-poc -y
```

### Step 2 - Run full project setup

This creates the conda env, downloads Prometheus/Grafana/Loki into `.tools/`, and generates Grafana dashboards.

```powershell
.\scripts\setup.ps1
```

**What `setup.ps1` does:**

1. Creates conda env `llm-monitoring-poc` (Python 3.11 + `prometheus-client`)
2. Runs `install-tools.ps1` (downloads portable binaries)
3. Runs `build-dashboards.py` (creates dashboard JSON files)

**Expected downloads (first run, several minutes):**

| Tool | Version | Location |
|------|---------|----------|
| Prometheus | 3.12.0 | `.tools/prometheus-3.12.0/` |
| Grafana | 11.4.0 | `.tools/grafana-11.4.0/` |
| Loki | 3.3.2 | `.tools/loki/loki.exe` |

### Step 3 - Pull Ollama models

Two lightweight models are used by the dashboards:

```powershell
ollama pull tinyllama
ollama pull phi3:mini
```

Verify:

```powershell
ollama list
```

### Step 4 - Start the observability stack

```powershell
.\scripts\start-stack.ps1
```

**What `start-stack.ps1` starts:**

| Service | Port | URL |
|---------|------|-----|
| Grafana | 3000 | http://localhost:3000 |
| Prometheus | 9090 | http://localhost:9090 |
| Loki | 3100 | http://localhost:3100 |
| Ollama exporter | 8000 | http://localhost:8000 |

Grafana login: **admin** / **admin**

If binaries are missing, `start-stack.ps1` automatically runs `install-tools.ps1` first.

### Step 5 - Generate sample traffic

```powershell
.\scripts\generate-traffic.ps1
```

This sends test prompts to **tinyllama** and **phi3:mini** so dashboards show data.

### Step 6 - Verify everything is healthy

```powershell
.\scripts\status.ps1
```

You want `[OK]` for Grafana, Prometheus, Loki, Exporter, and Ollama.

### Step 7 - Open Grafana dashboards

1. Open http://localhost:3000
2. Log in: `admin` / `admin`
3. Go to **Dashboards -> LLM Observability**

| Dashboard | Use |
|-----------|-----|
| **LLM - TinyLlama** | Metrics filtered to `tinyllama` |
| **LLM - Phi-3 Mini** | Metrics filtered to `phi3:mini` |
| **LLM - All Models** | Cross-model comparison + per-model rows |
| **LLM Observability POC** | Same as All Models (legacy name) |

---

## Daily commands (after setup)

```powershell
# Start stack
.\scripts\start-stack.ps1

# Send test traffic (optional)
.\scripts\generate-traffic.ps1

# Health check
.\scripts\status.ps1

# Stop stack
.\scripts\stop-stack.ps1
```

**Aliases** (same as above):

```powershell
.\scripts\setup-conda.ps1    # same as setup.ps1
.\scripts\start-conda.ps1    # same as start-stack.ps1
.\scripts\stop-conda.ps1     # same as stop-stack.ps1
```

---

## Manual testing commands

### Ollama

```powershell
curl http://localhost:11434/api/tags
ollama run tinyllama
```

### Exporter

```powershell
# Quick test per model
Invoke-RestMethod "http://localhost:8000/test?model=tinyllama"
Invoke-RestMethod "http://localhost:8000/test?model=phi3:mini"

# Custom prompt
Invoke-RestMethod -Method Post -Uri "http://localhost:8000/generate" `
  -ContentType "application/json" `
  -Body '{"model":"phi3:mini","prompt":"Explain LLM observability in two sentences."}'

# Health
Invoke-RestMethod "http://localhost:8000/health"

# Recent requests / slow prompts
Invoke-RestMethod "http://localhost:8000/requests?limit=20"
Invoke-RestMethod "http://localhost:8000/slow-prompts?limit=10"
```

### Prometheus

Open http://localhost:9090/targets and confirm `ollama_exporter` is **UP**.

Example PromQL:

```promql
sum(llm_requests_total) by (model, status)
sum(rate(llm_requests_total[1m])) * 60
histogram_quantile(0.95, sum(rate(llm_request_duration_seconds_bucket[5m])) by (le, model))
ollama_up
```

### Logs on disk

- `logs/requests.jsonl`
- `logs/requests.csv`

---

## Regenerate Grafana dashboards

After editing `scripts/build-dashboards.py` (e.g. adding a new model):

```powershell
py -3 scripts/build-dashboards.py
# or
conda run -n llm-monitoring-poc python scripts/build-dashboards.py

.\scripts\stop-stack.ps1
.\scripts\start-stack.ps1
```

---

## Troubleshooting

### Conda not found

**Symptom:** `Conda is required` or `conda : The term 'conda' is not recognized`

**Fix:**

```powershell
conda init powershell
```

Restart PowerShell. Scripts also search common install paths (`%USERPROFILE%\miniconda3`, etc.).

---

### `prometheus` package not found on conda (Windows)

**Symptom:** `PackagesNotFoundError: prometheus`

**Cause:** Prometheus is **not** published for `win-64` on conda.

**Fix (already in project):** Prometheus is downloaded as a portable binary via `install-tools.ps1`, not from conda. Ensure `environment.yml` does **not** list `prometheus` under conda dependencies.

---

### Grafana `Expand-Archive` / long path errors

**Symptom:** Many `Remove-Item : Cannot find path` errors under `.tools\_extract-grafana\...`

**Cause:** Grafana zip has very deep paths; PowerShell `Expand-Archive` fails under long project paths.

**Fix:**

```powershell
Remove-Item -Recurse -Force .tools\_extract-grafana -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$env:TEMP\lm-graf" -ErrorAction SilentlyContinue
.\scripts\install-tools.ps1
```

Extraction now uses **`tar`** into a short temp folder (`%TEMP%\lm-graf`).

---

### Loki download 404 Not Found

**Symptom:** `Invoke-WebRequest : Not Found` when downloading Loki

**Cause:** Wrong asset name. GitHub uses `loki-windows-amd64.exe.zip`, not `loki-windows-amd64.zip`.

**Fix:** Run `.\scripts\install-tools.ps1` again (script is already corrected).

---

### `start-stack.ps1` parse error (unexpected token `)`)

**Symptom:** Error on line with `Conda — no Docker`

**Cause:** Unicode em dash broke PowerShell parsing.

**Fix:** Scripts now use ASCII hyphens only. Pull latest `start-stack.ps1`.

---

### Grafana panels empty

1. Confirm stack is running: `.\scripts\status.ps1`
2. Generate traffic: `.\scripts\generate-traffic.ps1`
3. In Prometheus, check `llm_requests_total` has samples
4. Use **Prometheus** datasource in Grafana (not Random Walk)
5. Set dashboard time range to **Last 30 minutes**

---

### Ollama unreachable

**Symptom:** `ollama_up 0` or exporter health 503

**Fix:**

```powershell
ollama serve
curl http://localhost:11434/api/version
```

Exporter expects Ollama at `http://127.0.0.1:11434`.

---

### Reinstall all binaries only

```powershell
.\scripts\install-tools.ps1
```

Skips tools that are already installed unless files are missing.

---

## Important points from project development

### Docker removed entirely

- No `docker-compose.yml`, no containers
- **Conda** = Python exporter only
- **Portable binaries** in `.tools/` = Prometheus, Grafana, Loki

### What the exporter provides

| Feature | Status |
|---------|--------|
| Prometheus metrics (requests, latency, tokens, TPS) | Yes |
| Per-request ID (`UUID` or `X-Request-ID`) | Yes |
| JSONL + CSV logging | Yes |
| Loki log push | Yes (default `http://127.0.0.1:3100/loki/api/v1/push`) |
| In-memory slow-prompt / prompt stats API | Yes |
| OpenTelemetry tracing | Not yet |
| Per-user / API-key tracking | Not yet |

### Metrics exposed (key names)

- `llm_requests_total{model, status}`
- `llm_request_duration_seconds`
- `llm_prompt_tokens_total`, `llm_completion_tokens_total`, `llm_total_tokens_total`
- `llm_output_tokens_per_second`
- `ollama_up`
- `llm_prompt_request_duration_seconds{model, prompt_hash, status}` (PoC only; high cardinality in production)

### Prometheus alerts

Configured in `prometheus/alert-rules.yml`:

- `LLMExporterDown`
- `OllamaDown`
- `LLMHighFailureRate`
- `LLMHighP95Latency`
- `LLMNoRecentSuccess`

View: http://localhost:9090/alerts

### Privacy

To avoid logging full prompt text, set in `scripts/start-stack.ps1` before starting:

```powershell
LOG_PROMPT_TEXT = "false"
```

Logs will still include `prompt_hash` and `prompt_preview`.

### Production warning

Do **not** use `prompt_hash` as a Prometheus label at scale. Use logs (Loki) and traces for prompt-level analysis in production. See `OBSERVABILITY_REVIEW.md`.

---

## Project file reference

```text
llm-monitoring-poc/
  SETUP.MD                  # This guide
  README.md                 # Overview
  OBSERVABILITY_REVIEW.md   # Gaps and production roadmap
  environment.yml           # Conda: Python + prometheus-client only
  ollama-exporter/exporter.py
  prometheus/prometheus.yml
  prometheus/alert-rules.yml
  loki/loki-config.yml
  grafana/provisioning/     # Datasources (localhost)
  grafana/dashboards/       # Generated dashboards
  scripts/
    setup.ps1
    install-tools.ps1
    start-stack.ps1
    stop-stack.ps1
    status.ps1
    generate-traffic.ps1
    build-dashboards.py
    lib/stack.ps1
  .tools/                   # Downloaded binaries (gitignored)
  .data/                    # Prometheus/Grafana/Loki data (gitignored)
  logs/                     # Request logs (gitignored)
```

---

## Quick reference card

```powershell
# First time
conda init powershell          # once, then new terminal
.\scripts\setup.ps1
ollama pull tinyllama
ollama pull phi3:mini
.\scripts\start-stack.ps1
.\scripts\generate-traffic.ps1

# Every session
.\scripts\start-stack.ps1      # start
.\scripts\status.ps1           # check
.\scripts\stop-stack.ps1       # stop

# URLs
# Grafana     http://localhost:3000  (admin/admin)
# Prometheus  http://localhost:9090
# Exporter    http://localhost:8000
# Ollama      http://localhost:11434
```
