# Linux guide — run locally or on another machine

Two ways to run on Linux:

| Mode | Host needs | Best for |
|------|------------|----------|
| **Podman (recommended)** | [Podman](https://podman.io/) 4.1+ only | New machines, production-like deploy, **no Conda/Ollama/Postgres install** |
| **Native (Conda)** | Conda, Ollama, curl | Local development on your laptop |

Logs and API-key usage go to **PostgreSQL** (Podman) or **SQLite/PostgreSQL** (native) via **LiteLLM** callbacks — **Loki is not used**.

---

## Option A — Podman (portable, no project dependencies on host)

Everything runs in containers: PostgreSQL, Ollama, Prometheus, Grafana, LiteLLM, exporter, NSE portal.

### A1. First machine (build + run, needs internet once)

```bash
# Install Podman (pick one)
# Ubuntu/Debian:
sudo apt-get update && sudo apt-get install -y podman podman-compose

# Fedora/RHEL:
sudo dnf install -y podman podman-compose

# Verify
podman --version
podman compose version   # or: podman-compose version

# Clone or copy project
cd /path/to/llm-monitoring-poc
chmod +x scripts/podman/*.sh

# Build custom image + pull upstream images (~3–5 GB first time)
./scripts/podman/build.sh

# Start all services
./scripts/podman/up.sh

# Pull LLM models into Ollama container (one-time, ~1–3 GB)
./scripts/podman/pull-models.sh

# Health check
./scripts/podman/status.sh
```

**Open in browser:**

| URL | Service |
|-----|---------|
| http://localhost:3080 | NSE portal (main UI) |
| http://localhost:3000 | Grafana (`admin` / `admin`) |
| http://localhost:4000 | LiteLLM API proxy |
| http://localhost:8000 | Exporter (metrics + direct generate) |
| http://localhost:9090 | Prometheus |
| http://localhost:11434 | Ollama |

**Test LiteLLM → PostgreSQL:**

```bash
curl -s -X POST http://localhost:4000/chat/completions \
  -H "Authorization: Bearer sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","messages":[{"role":"user","content":"Hello from Linux"}]}'
```

**Stop:**

```bash
./scripts/podman/down.sh
```

---

### A2. Another Linux machine (offline / no host dependencies)

On the **source** machine (after a successful `./scripts/podman/build.sh`):

```bash
cd /path/to/llm-monitoring-poc
./scripts/podman/export-images.sh llm-monitoring-images.tar
```

Copy to the **target** machine:

1. `llm-monitoring-images.tar`
2. The project folder (at minimum: `compose.yaml`, `Containerfile`, `prometheus/`, `grafana/`, `db/`, `litellm/`, `scripts/podman/`, `.env.example`)

On the **target** (only Podman required, no internet):

```bash
# Install podman if not present (same as A1)

cd /path/to/llm-monitoring-poc
chmod +x scripts/podman/*.sh

./scripts/podman/import-images.sh llm-monitoring-images.tar
cp .env.example .env    # optional overrides

./scripts/podman/up.sh
./scripts/podman/pull-models.sh   # skip if you also copied the ollama-data volume
./scripts/podman/status.sh
```

> **Tip:** To avoid re-downloading models, export the Podman volume `llm-monitoring_ollama-data` from the source and restore on the target.

---

### A3. Podman quick reference

```bash
./scripts/podman/build.sh          # build + pull images
./scripts/podman/up.sh             # start stack
./scripts/podman/down.sh           # stop (keeps volumes)
./scripts/podman/status.sh         # health checks
./scripts/podman/pull-models.sh    # tinyllama + phi3:mini
./scripts/podman/export-images.sh  # tarball for another host
./scripts/podman/import-images.sh llm-monitoring-images.tar

podman ps                          # running containers
podman compose -f compose.yaml logs -f litellm
```

---

## Option B — Native Linux (Conda + host Ollama)

For developers who want to run processes directly on the host without containers.

### B1. Prerequisites

```bash
# Miniconda: https://docs.conda.io/en/latest/miniconda.html
# Ollama:    https://ollama.com/download/linux

conda init bash          # once, then open a new terminal
conda --version
ollama --version
curl -s http://localhost:11434/api/tags   # Ollama must be running
```

### B2. First-time setup

```bash
cd /path/to/llm-monitoring-poc
chmod +x scripts/*.sh scripts/lib/stack.sh

# Optional: clean broken env
conda env remove -n llm-monitoring-poc -y

./scripts/setup.sh
ollama pull tinyllama
ollama pull phi3:mini
```

### B3. Run the stack

```bash
./scripts/start-stack.sh      # Prometheus, Grafana, exporter, NSE portal
./scripts/start-litellm.sh    # LiteLLM on :4000 (separate terminal or background)
./scripts/status.sh
./scripts/generate-traffic.sh
```

Open **http://localhost:3080** or **http://localhost:3000**.

### B4. API keys and PostgreSQL (optional)

Default native mode uses **SQLite** at `.data/llm_monitoring.db`.

```bash
# PostgreSQL on host instead of SQLite
export DATABASE_URL="postgresql://llm:llm@localhost:5432/llm_monitoring"
export USE_SQLITE=""
./scripts/init-db.sh
./scripts/stop-stack.sh
./scripts/start-stack.sh
./scripts/start-litellm.sh
```

### B5. Stop native stack

```bash
./scripts/stop-stack.sh
# Stop LiteLLM manually if running in foreground (Ctrl+C)
```

---

## Linux script map

| Task | Podman | Native |
|------|--------|--------|
| Setup | `./scripts/podman/build.sh` | `./scripts/setup.sh` |
| Start | `./scripts/podman/up.sh` | `./scripts/start-stack.sh` + `./scripts/start-litellm.sh` |
| Stop | `./scripts/podman/down.sh` | `./scripts/stop-stack.sh` |
| Status | `./scripts/podman/status.sh` | `./scripts/status.sh` |
| Models | `./scripts/podman/pull-models.sh` | `ollama pull ...` on host |
| Traffic | `curl` to :4000 or :8000 | `./scripts/generate-traffic.sh` |

Windows equivalents use `scripts\podman\*.ps1` and `scripts\*.ps1` — see [SETUP.MD](SETUP.MD).

---

## GPU on Linux (Ollama in Podman)

Add to the `ollama` service in `compose.yaml`:

```yaml
devices:
  - nvidia.com/gpu=all
```

Requires NVIDIA drivers + [NVIDIA Container Toolkit](https://docs.nvidia.com/datacenter/cloud-native/container-toolkit/install-guide.html) on the host.

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `podman: command not found` | Install Podman (see A1) |
| `permission denied` on scripts | `chmod +x scripts/podman/*.sh scripts/*.sh` |
| Port already in use | Stop other stack: `./scripts/podman/down.sh` or `./scripts/stop-stack.sh` |
| LiteLLM unhealthy | `podman logs llm-litellm` — wait 30s after start |
| No dashboard data | Run traffic: `curl` to :4000 or `./scripts/generate-traffic.sh` |
| Grafana empty after edit | `python3 scripts/build-dashboards.py` then restart stack |

---

## Further reading

- [PODMAN.md](PODMAN.md) — Podman details (Windows + Linux)
- [README.md](README.md) — architecture overview
- [architecture.md](architecture.md) — component roles and file graph
