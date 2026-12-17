# Local LLM Monitoring POC

Observability stack for local Ollama inference: **Prometheus**, **Grafana**, **LiteLLM**, **PostgreSQL**, and a custom **Python exporter**.

| Mode | Prerequisites | Start |
|------|---------------|-------|
| **Podman (recommended)** | [Podman](https://podman.io/) only | [LINUX.md](LINUX.md) / [PODMAN.md](PODMAN.md) |
| **Conda + binaries (local dev)** | Conda, Ollama, portable binaries | [LINUX.md](LINUX.md) or [SETUP.MD](SETUP.MD) (Windows) |

| Platform | Setup guide |
|----------|-------------|
| **Linux** | **[LINUX.md](LINUX.md)** — Podman (portable) or native Conda |
| **Windows** | [SETUP.MD](SETUP.MD) or [PODMAN.md](PODMAN.md) |
| **Architecture** | [architecture.md](architecture.md) |

**Full setup guide:** see [SETUP.MD](SETUP.MD) for Windows step-by-step commands, troubleshooting, and notes from implementation.

<!-- ARCH-OVERVIEW:START -->
## 🏗️ Architecture at a Glance

**Live demo:** [nse-llm-observability.vercel.app](https://nse-llm-observability.vercel.app) · Full design in [architecture.md](architecture.md)

### Architecture diagram

```mermaid
flowchart LR
    CL["Clients<br/>NSE portal · curl · OpenAI SDK clients"] --> LL["LiteLLM gateway :4000<br/>API keys · routing · usage callback"]
    CL --> EX["Python exporter :8000<br/>/generate · llm_* metrics"]
    LL --> OL["Ollama :11434<br/>tinyllama · phi3:mini"]
    EX --> OL
    LL --> DB[("PostgreSQL / SQLite<br/>teams · api_keys · usage_events · request_logs")]
    P["NSE portal :3080<br/>server.py · keys · logs · infra"] --> DB
    EX -->|scrape 5 s| PR[("Prometheus :9090<br/>TSDB + alert rules")]
    P -->|scrape 5 s| PR
    PR --> GF["Grafana :3000<br/>dashboards"]
    GF -.embedded via /grafana proxy.-> P
```

### Basic workflow

1. Clients call local models through **LiteLLM** (OpenAI-compatible, per-team API keys) or through the **exporter**.
2. **Ollama** runs the models on the local machine (CPU or GPU).
3. The exporter and portal expose Prometheus metrics: request count, latency histograms, tokens per second, errors, GPU, CPU and RAM.
4. **Prometheus** scrapes every 5 seconds and evaluates alert rules. **Grafana** shows the dashboards inside the portal.
5. LiteLLM callbacks write usage, prompts and request logs to **PostgreSQL** so the portal can report cost and usage per team and API key.
6. The whole stack starts with Podman Compose, or with Conda and portable binaries.

### Tech stack

| Layer | Technologies |
|---|---|
| Inference | Ollama (tinyllama, phi3:mini) |
| Gateway | LiteLLM proxy |
| Metrics | Prometheus, custom Python exporter (`prometheus-client`), alert rules |
| Dashboards | Grafana (provisioned JSON dashboards) |
| Data | PostgreSQL or SQLite |
| Portal | Python `server.py`, HTML, CSS, JavaScript |
| Runtime | Podman / Podman Compose, Conda, PowerShell and Bash scripts |
| Hosting | Vercel (demo portal) |

### Algorithms & metrics

| Technique | Purpose |
|---|---|
| **Histogram-based latency quantiles** (p50 / p95) | Model latency SLOs in PromQL |
| **Rate / tokens-per-second calculation** | Throughput per model and per API key |
| **Threshold alert rules** | High latency, error rate, GPU memory and model-down alerts |
| **Per-key usage accounting** | Token and request counts per team, project and key |

No model is trained here; the project monitors local LLM inference.
<!-- ARCH-OVERVIEW:END -->

## Architecture

```text
Client
  -> LiteLLM :4000 (API keys, usage logging)
       -> Ollama :11434
       -> PostgreSQL (request_logs, usage_events)
  -> Exporter :8000 (metrics + direct generate)
       -> Ollama :11434
       -> Prometheus metrics + JSONL/CSV logs

Prometheus :9090 -> Grafana :3000
PostgreSQL     -> NSE portal :3080 (dashboards, API keys)
```

## Quick start (Linux — Podman, portable)

No Conda, Ollama, or PostgreSQL on the host. Full steps: **[LINUX.md](LINUX.md)**.

```bash
cd llm-monitoring-poc
chmod +x scripts/podman/*.sh
./scripts/podman/build.sh
./scripts/podman/up.sh
./scripts/podman/pull-models.sh
./scripts/podman/status.sh
```

## Quick start (Windows — Podman)

```powershell
.\scripts\podman\build.ps1
.\scripts\podman\up.ps1
.\scripts\podman\pull-models.ps1
```

See [PODMAN.md](PODMAN.md) for offline image transfer to another machine.

## Prerequisites (Conda mode only)

| Tool | Purpose |
|------|---------|
| [Conda](https://docs.conda.io/en/latest/miniconda.html) | Python env for the exporter |
| [Ollama](https://ollama.com/download) | Local LLM inference |

After installing Miniconda, initialize PowerShell (once), then **open a new terminal**:

```powershell
conda init powershell
```

## Quick start (Linux)

```bash
cd llm-monitoring-poc
chmod +x scripts/*.sh scripts/lib/stack.sh
./scripts/setup.sh
ollama pull tinyllama && ollama pull phi3:mini
./scripts/start-stack.sh
./scripts/status.sh
./scripts/generate-traffic.sh
```

See [architecture.md](architecture.md) for full Linux commands, diagrams, and component roles.

## Quick start (Windows)

```powershell
cd llm-monitoring-poc
# If the broken partial env exists, remove it first (optional but clean):
conda env remove -n llm-monitoring-poc -y

.\scripts\setup.ps1
.\scripts\start-stack.ps1

# One-time setup (conda env + Grafana download + dashboards)
.\scripts\setup.ps1

# Pull both monitored models
ollama pull tinyllama
ollama pull phi3:mini

# Start everything: Prometheus, Grafana, exporter (+ LiteLLM via start-litellm.ps1)
.\scripts\setup.ps1      # first time only
.\scripts\start-stack.ps1
.\scripts\status.ps1     # verifies Grafana, Prometheus, exporter, Ollama
#.\scripts\start-stack.ps1

# Clean failed Grafana extract (if present)
Remove-Item -Recurse -Force .tools\_extract-grafana -ErrorAction SilentlyContinue
Remove-Item -Recurse -Force "$env:TEMP\lm-graf" -ErrorAction SilentlyContinue

# Reinstall binaries (Grafana may take a few minutes)
.\scripts\install-tools.ps1

# Start stack
.\scripts\start-stack.ps1

# Generate sample traffic for both models
.\scripts\generate-traffic.ps1

# Health check
.\scripts\status.ps1
```

Open **http://localhost:3000** (login `admin` / `admin`).

Dashboards: **Dashboards → LLM Observability**

| Dashboard | Description |
|-----------|-------------|
| **LLM — TinyLlama** | Metrics for `tinyllama` only |
| **LLM — Phi-3 Mini** | Metrics for `phi3:mini` only |
| **LLM — All Models** | Comparison charts + per-model rows + model filter |
| **LLM Observability POC** | Same as All Models (legacy title) |

Stop the stack:

```powershell
.\scripts\stop-stack.ps1
```

If Grafana install failed with long `Remove-Item` / `Expand-Archive` errors, clean up and reinstall tools:

```powershell
Remove-Item -Recurse -Force .tools\_extract-grafana -ErrorAction SilentlyContinue
.\scripts\install-tools.ps1
```

## Per-API-key usage (NSE dashboard + PostgreSQL)

The NSE portal at **http://localhost:3080** shows the **API Keys & Users** table with token usage, request counts, latency, and host GPU/CPU metrics. Use the **Light mode** / **Dark mode** button in the header to switch themes (Models tab Grafana iframe follows the same theme). Data is stored in **PostgreSQL** (or **SQLite** fallback at `.data/llm_monitoring.db` when `USE_SQLITE=true`).

After changing Grafana dashboards, regenerate and restart:

```powershell
py scripts/build-dashboards.py
.\scripts\stop-stack.ps1
.\scripts\start-stack.ps1
```

| Test project | Model | Virtual API key |
|--------------|-------|-----------------|
| Project A | tinyllama | `sk-tiny-A-1` |
| Project B | tinyllama | `sk-tiny-B-2` |
| Project C | phi3:mini | `sk-phi3-C-1` |
| Project D | phi3:mini | `sk-phi3-D-2` |

```powershell
# One-time DB + dashboards (after setup.ps1)
.\scripts\init-db.ps1

# Real traffic for all 4 projects (updates dashboard live)
.\scripts\generate-project-traffic.ps1

# Many parallel requests (default 5 per key; skips disabled keys like Project B)
.\scripts\generate-bulk-traffic.ps1 -CountPerKey 10

# Or single project via curl / PowerShell:
curl -X POST http://localhost:8000/generate -H "X-API-Key: sk-tiny-A-1" -H "Content-Type: application/json" -d "{\"model\":\"tinyllama\",\"prompt\":\"Hello\"}"

Invoke-RestMethod "http://localhost:8000/test?model=tinyllama&api_key=sk-tiny-A-1"

# LiteLLM proxy on :4000 (logs usage to PostgreSQL)
.\scripts\start-litellm.ps1
```

Grafana: **Dashboards → LLM — API Keys & Usage** (`llm-api-keys`)

PostgreSQL (optional):

```powershell
$env:DATABASE_URL = "postgresql://llm:llm@localhost:5432/llm_monitoring"
$env:USE_SQLITE = ""
.\scripts\init-db.ps1
```

## Endpoints

| Service | URL |
|---------|-----|
| NSE Portal (recommended) | http://localhost:3080 |
| NSE API keys | http://localhost:3080/api/keys |
| NSE Prometheus metrics | http://localhost:3080/metrics |
| Grafana | http://localhost:3000 |
| Prometheus | http://localhost:9090 |
| LiteLLM | http://localhost:4000 |
| Exporter | http://localhost:8000 |
| Ollama | http://localhost:11434 |

## Exporter API

```powershell
Invoke-RestMethod "http://localhost:8000/test?model=tinyllama"
Invoke-RestMethod "http://localhost:8000/test?model=phi3:mini"

Invoke-RestMethod -Method Post -Uri "http://localhost:8000/generate" `
  -ContentType "application/json" `
  -Body '{"model":"phi3:mini","prompt":"Explain LLM observability briefly."}'

Invoke-RestMethod "http://localhost:8000/requests?limit=20"
Invoke-RestMethod "http://localhost:8000/slow-prompts?limit=10"
```

Per-request logs: `logs/requests.jsonl`, `logs/requests.csv`

## Project layout

```text
llm-monitoring-poc/
  environment.yml           # Conda: Python + prometheus-client
  monitoring/               # DB store, infra metrics, Prometheus helpers
  db/
    schema.sql
    seed.sql
  litellm/
    config.yaml
    db_usage_callback.py
  nse-portal/
    server.py               # API + /metrics + Grafana proxy
    dashboard.js
    ops-dashboard.css
  ollama-exporter/
    exporter.py             # Gateway, metrics, logs, API-key attribution
    requirements.txt
  prometheus/
    prometheus.yml          # Scrape localhost:8000
    alert-rules.yml
  grafana/
    provisioning/           # Datasources + dashboard provider
    dashboards/             # Generated JSON dashboards
  compose.yaml              # Podman Compose stack
  Containerfile             # Python services image (exporter + portal)
  LINUX.md                  # Linux: Podman (portable) + native Conda
  PODMAN.md                 # Container quick start + offline image export
  scripts/
    podman/                 # build, up, down, export-images, pull-models
    setup.ps1 / setup.sh    # Full one-time setup (Windows / Linux)
    install-tools.ps1|.sh   # Download Prometheus, Grafana to .tools/
    start-stack.ps1|.sh     # Start all services
    stop-stack.ps1|.sh
    status.ps1|.sh
    generate-traffic.ps1|.sh
    lib/stack.ps1|stack.sh  # Shared stack helpers
    build-dashboards.py
  architecture.md           # Diagrams, Prometheus/Grafana/LiteLLM roles, file graph
  logs/                     # Request history (gitignored)
  .tools/                   # Grafana binaries (gitignored)
  .data/                    # TSDB + Grafana data (gitignored)
```

## Regenerate dashboards

After editing `scripts/build-dashboards.py` or adding models in `MODELS`:

```powershell
py -3 scripts/build-dashboards.py
# or: conda run -n llm-monitoring-poc python scripts/build-dashboards.py
```

Restart the stack so Grafana reloads JSON files.

## Prometheus alerts

Loaded from `prometheus/alert-rules.yml`. View at http://localhost:9090/alerts

- `LLMExporterDown`
- `OllamaDown`
- `LLMHighFailureRate`
- `LLMHighP95Latency`
- `LLMNoRecentSuccess`

## Privacy

Set `LOG_PROMPT_TEXT=false` before starting the exporter (in `scripts/start-stack.ps1` or your shell) to log only `prompt_hash` and `prompt_preview`.

## Production note

Replace this PoC exporter with metrics from **LiteLLM**, **vLLM**, or **TGI** on real servers. Keep Prometheus, Grafana, PostgreSQL, and GPU telemetry (DCGM) as the platform layer.

See `OBSERVABILITY_REVIEW.md` for gap analysis and production roadmap.

## Hosted demo (Vercel)

[`Dockerfile.vercel`](Dockerfile.vercel) runs just the NSE portal on Vercel's container runtime,
with SQLite and the built-in sample teams, projects and API keys (no `DATABASE_URL` needed).
Dashboards, key management and the database view work. Ollama, LiteLLM, Prometheus and Grafana
are not part of it — run the full stack with Podman (above) for live inference and metrics.
