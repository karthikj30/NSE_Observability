# Run guide — LLM Monitoring POC

End-to-end commands from installation through offline deployment and traffic generation.

**Recommended path:** Podman on Linux (no Conda, Ollama, or PostgreSQL on the host).  
See also: [LINUX.md](LINUX.md), [PODMAN.md](PODMAN.md), [README.md](README.md).

---

## What you get

| URL | Service |
|-----|---------|
| http://localhost:3080 | NSE portal (API keys, teams, projects, Grafana embed) |
| http://localhost:3000 | Grafana (`admin` / `admin`) |
| http://localhost:4000 | LiteLLM proxy (usage → PostgreSQL) |
| http://localhost:8000 | Exporter (metrics + direct generate) |
| http://localhost:9090 | Prometheus |
| http://localhost:11434 | Ollama |

Pre-seeded **teams, projects, and API keys** load automatically on first PostgreSQL start (`db/seed.sql` via `compose.yaml`).

| Team | Project | Model | API key | Status |
|------|---------|-------|---------|--------|
| Team Alpha | Project A | tinyllama | `sk-tiny-A-1` | active |
| Team Beta | Project B | tinyllama | `sk-tiny-B-2` | **disabled** (skipped by bulk traffic) |
| Team Gamma | Project C | phi3:mini | `sk-phi3-C-1` | active |
| Team Delta | Project D | phi3:mini | `sk-phi3-D-2` | active |

---

## Path A — Linux + Podman (recommended, works offline after prep)

### A1. Install Podman (online machine, one time)

```bash
# Ubuntu / Debian
sudo apt-get update && sudo apt-get install -y podman podman-compose

# Fedora / RHEL
sudo dnf install -y podman podman-compose

# Verify
podman --version
podman compose version    # or: podman-compose version
```

### A2. First-time build and start (needs internet once, ~3–5 GB images + ~1–3 GB models)

```bash
cd /path/to/llm-monitoring-poc
chmod +x scripts/podman/*.sh scripts/*.sh

# Optional: copy env defaults
cp .env.example .env

# Build custom Python image + pull postgres, ollama, prometheus, grafana
./scripts/podman/build.sh

# Start full stack (Postgres, Ollama, Prometheus, Grafana, LiteLLM, exporter, NSE portal)
./scripts/podman/up.sh

# Pull LLM models into Ollama container (tinyllama + phi3:mini)
./scripts/podman/pull-models.sh

# Health check
./scripts/podman/status.sh
```

### A3. Generate traffic and populate dashboards (Podman / Linux)

Traffic scripts default to the **exporter** at `http://localhost:8000`.  
Override with `BASE=...` if you changed `EXPORTER_HOST_PORT` in `.env`.

```bash
# 1) Basic traffic — one request per model (Grafana model dashboards)
./scripts/generate-traffic.sh

# 2) Project / team traffic — one real request per API key (NSE portal + usage DB)
./scripts/generate-project-traffic.sh

# 3) Bulk traffic — 10 requests per key (40 total; Project B skipped — disabled key)
./scripts/generate-bulk-traffic.sh 10
```

**LiteLLM → PostgreSQL** (also updates usage tables; recommended alongside exporter traffic):

```bash
curl -s -X POST http://localhost:4000/chat/completions \
  -H "Authorization: Bearer sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","messages":[{"role":"user","content":"Hello from Project A"}]}'

curl -s -X POST http://localhost:4000/chat/completions \
  -H "Authorization: Bearer sk-phi3-C-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"phi3:mini","messages":[{"role":"user","content":"Hello from Project C"}]}'
```

**Verify:**

- NSE portal → http://localhost:3080 (API Keys & Users tab refreshes every ~5s)
- Grafana → http://localhost:3000 → **LLM — All Models**, **LLM — API Keys & Usage**

### A4. Stop / restart

```bash
./scripts/podman/down.sh          # stop containers (keeps data volumes)
./scripts/podman/up.sh            # start again
./scripts/podman/status.sh
```

---

## Path B — Totally offline Linux system

Prepare everything on a **source machine** that has internet, then copy to the **offline target** (only Podman required on target).

### B1. On source machine (after successful `./scripts/podman/build.sh`)

```bash
cd /path/to/llm-monitoring-poc

# Export all container images (~several GB tarball)
./scripts/podman/export-images.sh llm-monitoring-images.tar

# Optional but recommended: export Ollama models volume so target skips pull-models
./scripts/podman/up.sh
./scripts/podman/pull-models.sh
./scripts/podman/down.sh

podman volume export llm-monitoring_ollama-data -o ollama-data.tar
```

### B2. Copy to offline target

Transfer these to the offline machine (USB, internal share, etc.):

1. `llm-monitoring-images.tar`
2. `ollama-data.tar` (optional — avoids re-downloading models)
3. Full project folder (minimum: `compose.yaml`, `Containerfile`, `prometheus/`, `grafana/`, `db/`, `litellm/`, `nse-portal/`, `ollama-exporter/`, `monitoring/`, `scripts/podman/`, `.env.example`, `requirements.container.txt`)

### B3. On offline target

```bash
# Install Podman from your offline package mirror / RPM/DEB bundle if needed
sudo apt-get install -y podman podman-compose   # or dnf equivalent

cd /path/to/llm-monitoring-poc
chmod +x scripts/podman/*.sh scripts/*.sh

# Load images (no internet)
./scripts/podman/import-images.sh llm-monitoring-images.tar

cp .env.example .env    # optional overrides

# Restore Ollama models volume (skip pull-models if you did this)
podman volume create llm-monitoring_ollama-data
podman volume import llm-monitoring_ollama-data ollama-data.tar

# Start stack
./scripts/podman/up.sh

# Only if you did NOT copy ollama-data.tar (needs network inside Ollama container)
# ./scripts/podman/pull-models.sh

./scripts/podman/status.sh
```

### B4. Populate offline dashboards (same as A3)

```bash
./scripts/generate-traffic.sh
./scripts/generate-project-traffic.sh
./scripts/generate-bulk-traffic.sh 10
```

PostgreSQL seed data (teams, projects, API key metadata) is applied automatically on **first** Postgres volume init via `db/schema.sql` + `db/seed.sql`.  
If you need a fresh DB, remove the postgres volume and start again:

```bash
./scripts/podman/down.sh
podman volume rm llm-monitoring_postgres-data
./scripts/podman/up.sh
```

---

## Path C — Windows + Podman

Install [Podman Desktop](https://podman-desktop.io/), then in PowerShell:

```powershell
cd C:\path\to\llm-monitoring-poc

.\scripts\podman\build.ps1
.\scripts\podman\up.ps1
.\scripts\podman\pull-models.ps1
.\scripts\podman\status.ps1
```

**Offline transfer (Windows source → Windows/Linux target):**

```powershell
.\scripts\podman\export-images.ps1 -Output llm-monitoring-images.tar
# Copy tarball + project folder to target, then:
.\scripts\podman\import-images.ps1 -Archive llm-monitoring-images.tar
.\scripts\podman\up.ps1
```

**Traffic (PowerShell):**

```powershell
.\scripts\generate-traffic.ps1
.\scripts\generate-project-traffic.ps1
.\scripts\generate-bulk-traffic.ps1 -CountPerKey 10
```

**Stop:**

```powershell
.\scripts\podman\down.ps1
```

---

## Path D — Native Linux (Conda + host Ollama, no containers)

For local development without Podman.

### D1. Prerequisites

```bash
# Miniconda: https://docs.conda.io/en/latest/miniconda.html
# Ollama:    https://ollama.com/download/linux

conda init bash    # once, then new terminal
conda --version
ollama --version
curl -s http://localhost:11434/api/tags
```

### D2. Setup and run

```bash
cd /path/to/llm-monitoring-poc
chmod +x scripts/*.sh scripts/lib/stack.sh

./scripts/setup.sh
ollama pull tinyllama
ollama pull phi3:mini

./scripts/start-stack.sh
./scripts/start-litellm.sh    # separate terminal or background
./scripts/status.sh
```

### D3. Traffic (native)

```bash
./scripts/generate-traffic.sh
./scripts/generate-project-traffic.sh
./scripts/generate-bulk-traffic.sh 10
```

Default DB is SQLite at `.data/llm_monitoring.db`. For PostgreSQL on host:

```bash
export DATABASE_URL="postgresql://llm:llm@localhost:5432/llm_monitoring"
export USE_SQLITE=""
./scripts/init-db.sh
./scripts/stop-stack.sh
./scripts/start-stack.sh
./scripts/start-litellm.sh
```

**Stop:**

```bash
./scripts/stop-stack.sh
```

---

## Path E — Native Windows (Conda + host Ollama)

See [SETUP.MD](SETUP.MD) for full troubleshooting. Short version:

```powershell
cd C:\path\to\llm-monitoring-poc

conda init powershell    # once, new terminal
conda env remove -n llm-monitoring-poc -y   # optional clean

.\scripts\setup.ps1
ollama pull tinyllama
ollama pull phi3:mini

.\scripts\start-stack.ps1
.\scripts\start-litellm.ps1
.\scripts\status.ps1

.\scripts\generate-traffic.ps1
.\scripts\generate-project-traffic.ps1
.\scripts\generate-bulk-traffic.ps1 -CountPerKey 10

.\scripts\stop-stack.ps1
```

---

## Quick reference — all Podman scripts

| Task | Linux | Windows |
|------|-------|---------|
| Build images | `./scripts/podman/build.sh` | `.\scripts\podman\build.ps1` |
| Start stack | `./scripts/podman/up.sh` | `.\scripts\podman\up.ps1` |
| Stop stack | `./scripts/podman/down.sh` | `.\scripts\podman\down.ps1` |
| Health check | `./scripts/podman/status.sh` | `.\scripts\podman\status.ps1` |
| Pull models | `./scripts/podman/pull-models.sh` | `.\scripts\podman\pull-models.ps1` |
| Export for offline | `./scripts/podman/export-images.sh` | `.\scripts\podman\export-images.ps1` |
| Import offline | `./scripts/podman/import-images.sh FILE` | `.\scripts\podman\import-images.ps1 -Archive FILE` |

---

## Quick reference — traffic scripts

| Script | What it does |
|--------|----------------|
| `generate-traffic` | 1 prompt per model (tinyllama, phi3:mini) → Grafana metrics |
| `generate-project-traffic` | 1 request per project API key → NSE portal + usage DB |
| `generate-bulk-traffic N` | N parallel requests per key (skips disabled Project B) |

Environment variable (bash only):

```bash
BASE=http://localhost:8000 ./scripts/generate-traffic.sh
```

Default base URL is `http://localhost:8000` (matches `EXPORTER_HOST_PORT` in `.env`).

---

## Manual curl examples

**Exporter (metrics + API-key attribution):**

```bash
curl -X POST http://localhost:8000/generate \
  -H "X-API-Key: sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","prompt":"Hello from Team Alpha"}'
```

**LiteLLM (PostgreSQL usage_events):**

```bash
curl -X POST http://localhost:4000/chat/completions \
  -H "Authorization: Bearer sk-phi3-D-2" \
  -H "Content-Type: application/json" \
  -d '{"model":"phi3:mini","messages":[{"role":"user","content":"Team Delta test"}]}'
```

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| `podman: command not found` | Install Podman (see A1) |
| `permission denied` on scripts | `chmod +x scripts/podman/*.sh scripts/*.sh` |
| Port already in use | Change ports in `.env` or stop other stack |
| LiteLLM unhealthy | Wait 30s; `podman logs llm-litellm` |
| Empty Grafana / NSE tables | Run traffic scripts above |
| Project B always skipped | Expected — `sk-tiny-B-2` is seeded as **disabled** |
| Offline: models missing | Copy `ollama-data.tar` volume or run `pull-models` where network exists |
| Regenerate dashboards | `python3 scripts/build-dashboards.py` then restart stack |

---

## Typical happy path (Linux Podman, copy-paste)

```bash
cd /path/to/llm-monitoring-poc
chmod +x scripts/podman/*.sh scripts/*.sh
cp .env.example .env
./scripts/podman/build.sh
./scripts/podman/up.sh
./scripts/podman/pull-models.sh
./scripts/podman/status.sh
./scripts/generate-traffic.sh
./scripts/generate-project-traffic.sh
./scripts/generate-bulk-traffic.sh 10
```

Open http://localhost:3080 and http://localhost:3000.
