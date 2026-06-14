# Podman deployment (portable, no local installs)

Run the full LLM monitoring stack in containers so you do **not** need Conda, portable binaries, or a host-installed Ollama/PostgreSQL/Grafana/Prometheus.

| What you need on the host | What runs in containers |
|---------------------------|-------------------------|
| [Podman](https://podman.io/) 4.1+ (`podman compose`) | PostgreSQL, Ollama, Prometheus, Grafana, LiteLLM |
| This repo + `compose.yaml` | Python exporter, NSE portal (custom image) |

**Linux:** see [LINUX.md](LINUX.md) for full install + offline transfer steps.

**Windows:** install [Podman Desktop](https://podman-desktop.io/), then use PowerShell scripts under `scripts/podman/`.

---

## Quick start

### Linux / macOS

```bash
cd llm-monitoring-poc
chmod +x scripts/podman/*.sh

./scripts/podman/build.sh
./scripts/podman/up.sh
./scripts/podman/pull-models.sh
./scripts/podman/status.sh
```

### Windows (PowerShell)

```powershell
cd llm-monitoring-poc

.\scripts\podman\build.ps1
.\scripts\podman\up.ps1
.\scripts\podman\pull-models.ps1
.\scripts\podman\status.ps1
```

Open **http://localhost:3080** (NSE portal) or **http://localhost:3000** (Grafana, `admin` / `admin`).

Stop the stack:

```bash
./scripts/podman/down.sh
# or: .\scripts\podman\down.ps1
```

---

## What gets containerized

```text
┌─────────────────────────────────────────────────────────────┐
│  Podman network (compose.yaml)                              │
│                                                             │
│  postgres:5432  ◄── nse-portal, exporter, litellm         │
│  ollama:11434   ◄── exporter, litellm                       │
│  litellm:4000   ◄── API clients (virtual keys → PostgreSQL) │
│  prometheus:9090 ◄── grafana, nse-portal                     │
│  grafana:3000   ◄── nse-portal (proxy /grafana/)           │
└─────────────────────────────────────────────────────────────┘
         ▲ ports published to host
    :3080 :3000 :9090 :8000 :4000 :11434
```

| Service | Image | Host port |
|---------|-------|-----------|
| NSE Portal | `llm-monitoring-python` (built) | 3080 |
| LiteLLM | `llm-monitoring-python` (built) | 4000 |
| Exporter | `llm-monitoring-python` (built) | 8000 |
| Grafana | `grafana/grafana:11.4.0` | 3000 |
| Prometheus | `prom/prometheus:v3.12.0` | 9090 |
| Ollama | `ollama/ollama:latest` | 11434 |
| PostgreSQL | `postgres:16-alpine` | (internal) |

Request logs and API-key usage are stored in **PostgreSQL** (`request_logs`, `usage_events`) via LiteLLM's `db_usage_callback` and the NSE portal — not in Loki.

Data persists in Podman volumes: `postgres-data`, `ollama-data`, `prometheus-data`, `grafana-data`.

---

## Move to another machine (offline)

On the **source** machine (after `./scripts/podman/build.sh`):

```bash
./scripts/podman/export-images.sh llm-monitoring-images.tar
```

Copy to the target:

- `llm-monitoring-images.tar`
- This project folder (`compose.yaml`, configs, dashboards)

On the **target** machine (only Podman required):

```bash
./scripts/podman/import-images.sh llm-monitoring-images.tar
./scripts/podman/up.sh
./scripts/podman/pull-models.sh   # skip if ollama-data volume was copied too
```

---

## Configuration

Copy `.env.example` to `.env` to override defaults:

```bash
cp .env.example .env
```

| Variable | Default | Purpose |
|----------|---------|---------|
| `DATABASE_URL` | `postgresql://llm:llm@postgres:5432/llm_monitoring` | NSE portal + LiteLLM usage DB |
| `LOG_PROMPT_TEXT` | `true` | Log full prompts in exporter |
| `SIMULATE_GPU` | `false` | Fake GPU metrics in portal |
| `LITELLM_MASTER_KEY` | `sk-master-local` | LiteLLM admin key |

---

## Generate test traffic

Via **LiteLLM** (recommended — writes to PostgreSQL):

```bash
curl -X POST http://localhost:4000/chat/completions \
  -H "Authorization: Bearer sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","messages":[{"role":"user","content":"Hello"}]}'
```

Via **exporter** (direct Ollama + metrics):

```bash
curl -X POST http://localhost:8000/generate \
  -H "X-API-Key: sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","prompt":"Hello from Podman"}'
```

---

## GPU acceleration (Ollama)

On **Linux** with NVIDIA GPU, add to the `ollama` service in `compose.yaml`:

```yaml
devices:
  - nvidia.com/gpu=all
```

On Windows/macOS, Ollama in Podman typically runs on CPU unless you configure GPU passthrough for your platform.

---

## Conda stack vs Podman stack

| | Conda (`scripts/start-stack.*`) | Podman (`scripts/podman/up.*`) |
|--|--------------------------------|--------------------------------|
| Prerequisites | Conda, Ollama, downloaded binaries | Podman only |
| Database | SQLite (default) or host PostgreSQL | PostgreSQL in container |
| LiteLLM | `scripts/start-litellm.ps1` separately | Included in compose |
| Best for | Local dev on one machine | Reproducible deploy / handoff |

Both paths can coexist; use one or the other, not both on the same ports.
