# LLM Monitoring POC — Meeting Presentation Guide

> **For:** Team demo / intern-style walkthrough  
> **Goal:** Explain what this project does, how data flows, every API endpoint, and how **Prometheus + LiteLLM + Grafana** and the NSE Dashboard work together.  
> **Note:** We moved **away from Loki**. Logs and usage now go through **LiteLLM callbacks + SQLite/PostgreSQL**. Metrics and GPU status go through **Prometheus**.

---

## 1. What Is This Project? (30-second pitch)

This is a **local LLM monitoring demo**. It runs AI models on your machine (via **Ollama**), sends requests through a small **Python gateway**, and watches everything with **metrics**, **logs**, and **dashboards**.

Think of it like a **control room for AI**:

- You send a prompt → Ollama answers
- The gateway records **how long it took**, **how many tokens**, **success or failure**
- **Prometheus** stores numbers over time
- **Grafana** draws charts from those numbers
- **NSE Portal** (port 3080) is our custom dashboard for teams, API keys, and live usage

**Important:** This project uses **Conda + downloaded binaries**. It does **not** use Docker.

---

## 2. Big Picture Diagram

```mermaid
flowchart TB
  subgraph users [Who sends requests]
    Browser[NSE Portal browser]
    Curl[curl / scripts]
    LiteLLMClient[OpenAI-style clients optional]
  end

  subgraph apps [Our apps]
    Portal[NSE Portal :3080]
    Exporter[Python Exporter :8000]
    LiteLLM[LiteLLM Proxy :4000 optional]
  end

  subgraph ai [AI engine]
    Ollama[Ollama :11434]
  end

  subgraph observability [Observability stack]
    Prom[Prometheus :9090]
    DB[(SQLite or PostgreSQL)]
    Grafana[Grafana :3000]
  end

  Browser --> Portal
  Curl --> Exporter
  LiteLLMClient --> LiteLLM
  LiteLLM --> Ollama
  LiteLLM -->|db_usage callback| DB
  LiteLLM -->|POST /api/usage/record| Portal
  Exporter --> Ollama
  Exporter --> Prom
  Exporter --> DB
  Exporter --> Portal
  Portal --> DB
  Prom -->|scrape /metrics| Exporter
  Prom -->|scrape /metrics| Portal
  Prom --> Grafana
  Portal --> Grafana
```

**In simple words:**

| Piece | Job |
|-------|-----|
| **Ollama** | Runs the AI models (`tinyllama`, `phi3:mini`) |
| **Exporter (:8000)** | Middle layer — calls Ollama, counts metrics, writes logs |
| **Prometheus (:9090)** | Saves metric numbers every 5 seconds (LLM + GPU + API-key stats) |
| **LiteLLM (:4000)** | OpenAI-style proxy; callbacks write usage/logs to DB + portal metrics |
| **Grafana (:3000)** | Shows charts from Prometheus (PromQL) |
| **NSE Portal (:3080)** | Custom UI — API keys, teams, infra, embedded Grafana |

---

## 3. Folder Structure (What Lives Where)

```text
llm-monitoring-poc/
├── ollama-exporter/     → Main gateway (exporter.py) — port 8000
├── nse-portal/          → Custom dashboard UI + API — port 3080
├── monitoring/          → Shared Python: DB, metrics, observability logic
├── litellm/             → Optional OpenAI-compatible proxy + callback
├── prometheus/          → Prometheus config + alert rules
├── loki/                → Legacy Loki config (not used in current stack)
├── grafana/             → Dashboard JSON + datasource provisioning
├── db/                  → schema.sql + seed.sql (teams, projects, API keys)
├── scripts/             → setup, start, stop, traffic generators
├── logs/                → requests.jsonl + requests.csv (per-request logs)
├── .tools/              → Downloaded Prometheus / Grafana binaries
└── .data/               → Runtime data (Prometheus TSDB, Grafana DB, SQLite)
```

---

## 4. All Services and Ports

| Port | Service | URL | What it does |
|------|---------|-----|--------------|
| **3080** | NSE Portal | http://localhost:3080 | Main dashboard (recommended UI) |
| **8000** | Exporter | http://localhost:8000 | LLM gateway + Prometheus metrics |
| **9090** | Prometheus | http://localhost:9090 | Metrics database + alerts |
| **3000** | Grafana | http://localhost:3000 | Charts (login: `admin` / `admin`) |
| **4000** | LiteLLM | http://localhost:4000 | OpenAI-style proxy + usage callbacks |
| **11434** | Ollama | http://localhost:11434 | Local LLM inference |

---

## 5. How a Request Flows (Step by Step)

```mermaid
sequenceDiagram
  participant C as Client
  participant E as Exporter :8000
  participant O as Ollama :11434
  participant P as Prometheus
  participant N as NSE Portal :3080
  participant G as Grafana

  C->>E: POST /generate (optional X-API-Key)
  E->>E: Validate API key in DB
  E->>O: POST /api/generate
  O-->>E: tokens + latency
  E->>E: Update Prometheus counters
  E->>E: Write JSONL/CSV log
  E->>N: POST /api/logs/record
  E->>N: POST /api/usage/record
  P->>E: Scrape /metrics every 5s
  P->>N: Scrape /metrics every 5s
  G->>P: PromQL queries for charts
  N->>G: Embed dashboard in Models tab
```

**What happens inside the exporter after each request:**

1. Check if API key is valid (if provided)
2. Call Ollama to generate text
3. Count tokens, latency, success/failure
4. Update Prometheus metrics (`llm_requests_total`, etc.)
5. Save log to `logs/requests.jsonl` and `logs/requests.csv`
6. Push log + usage to NSE Portal APIs
7. Save usage/logs to DB via NSE Portal (LiteLLM uses the same path through its callback)

---

## 6. Exporter API (Port 8000)

Base URL: `http://localhost:8000`

| Method | Endpoint | Who calls it | What it does |
|--------|----------|--------------|--------------|
| **GET** | `/` | Browser / curl | Lists all available endpoints |
| **GET** | `/health` | `status.sh`, monitoring | Returns `ollama_up`, service status |
| **GET** | `/metrics` | **Prometheus** (scrapes every 5s) | Prometheus-format metrics |
| **GET** | `/test?model=tinyllama&prompt=...&api_key=...` | Test scripts | Quick one-shot generate |
| **POST** | `/generate` | Traffic scripts, apps | Main inference endpoint (JSON body) |
| **GET** | `/requests?limit=50` | NSE Portal (fallback) | Recent in-memory requests |
| **GET** | `/slow-prompts?limit=10` | Debugging | Slowest prompts by avg latency |
| **GET** | `/prompts?limit=50` | Debugging | Prompt statistics |

### POST `/generate` — example

```bash
curl -X POST http://localhost:8000/generate \
  -H "Content-Type: application/json" \
  -H "X-API-Key: sk-tiny-A-1" \
  -d '{"model":"tinyllama","prompt":"Hello, explain Docker in one sentence."}'
```

**JSON body fields:**

| Field | Required | Meaning |
|-------|----------|---------|
| `model` | Yes | e.g. `tinyllama` or `phi3:mini` |
| `prompt` | Yes | Text you send to the LLM |
| `request_id` | No | Custom ID (UUID auto-generated if missing) |

**Headers:**

| Header | Meaning |
|--------|---------|
| `X-API-Key` | Virtual key for Project A–D tracking |

### Key metrics the exporter exposes (for Grafana)

| Metric name | Meaning |
|-------------|---------|
| `llm_requests_total{model, status}` | Count of requests |
| `llm_request_duration_seconds` | Latency histogram |
| `llm_prompt_tokens_total` | Input tokens |
| `llm_completion_tokens_total` | Output tokens |
| `llm_output_tokens_per_second` | Speed of generation |
| `ollama_up` | 1 = Ollama reachable, 0 = down |

---

## 7. NSE Portal API (Port 3080)

Base URL: `http://localhost:3080`  
Backend file: `nse-portal/server.py`  
Frontend files: `dashboard.js`, `observability.js`, `app.js`, `theme.js`

### 7.1 Health & metrics

| Method | Endpoint | Called by | Purpose |
|--------|----------|-----------|---------|
| GET | `/api/health` | `app.js` | Portal alive check |
| GET | `/metrics` | **Prometheus** | API-key + host infra metrics |

### 7.2 Teams, projects, API keys

| Method | Endpoint | Called by | Purpose |
|--------|----------|-----------|---------|
| GET | `/api/teams` | `dashboard.js` | List all teams |
| POST | `/api/teams` | `dashboard.js` | Create team |
| PUT | `/api/teams/{id}` | `dashboard.js` | Rename team |
| DELETE | `/api/teams/{id}` | `dashboard.js` | Delete team |
| GET | `/api/projects` | `dashboard.js` | List projects |
| GET | `/api/projects/{id}` | Server | Single project info |
| POST | `/api/projects` | `dashboard.js` | Create project |
| PUT | `/api/projects/{id}` | `dashboard.js` | Rename project |
| DELETE | `/api/projects/{id}` | `dashboard.js` | Delete project |
| GET | `/api/keys` | `dashboard.js`, `observability.js` | **Main table** — keys + usage |
| POST | `/api/keys` | `dashboard.js` | Create new API key |
| DELETE | `/api/keys/{key_id}` | `dashboard.js` | Delete key |
| POST | `/api/keys/{key_id}/add-tokens` | `dashboard.js` | Increase token limit |
| POST | `/api/keys/{key_id}/toggle` | `dashboard.js` | Enable/disable key |
| POST | `/api/keys/{key_id}/reset` | `dashboard.js` | Reset usage counters |

### 7.3 Usage & logs (callbacks land here)

| Method | Endpoint | Called by | Purpose |
|--------|----------|-----------|---------|
| POST | `/api/usage/record` | **Exporter**, **LiteLLM callback** | Record token usage for an API key |
| GET | `/api/usage/recent?limit=20` | `app.js`, `observability.js` | Recent usage events |
| GET | `/api/usage/aggregate?group_by=team` | `app.js` | Grouped totals |
| POST | `/api/logs/record` | **Exporter** | Save full request log row |
| GET | `/api/logs?limit=40&team=&project=&model=` | `dashboard.js`, `observability.js` | Filtered request logs |
| GET | `/api/prompts?limit=30` | Server | Prompt stats from DB |

### 7.4 Observability & infra

| Method | Endpoint | Called by | Purpose |
|--------|----------|-----------|---------|
| GET | `/api/infra` | `dashboard.js`, `observability.js` | CPU, RAM, GPU usage |
| GET | `/api/observability/summary` | Server | Quick health summary |
| GET | `/api/observability/executive` | `observability.js` | Executive KPIs (health score, latency) |
| GET | `/api/observability/intelligence` | `observability.js` | Anomalies + failure analysis |
| GET | `/api/models` | `dashboard.js` | Discover models from Grafana/Prometheus |
| GET | `/api/database` | `dashboard.js` | DB overview (table row counts) |
| GET | `/api/database/table?table=usage_events` | `dashboard.js` | Raw DB rows for viewer tab |

### 7.5 Grafana proxy

| Method | Endpoint | Called by | Purpose |
|--------|----------|-----------|---------|
| GET | `/api/grafana/health` | `theme.js` | Check if Grafana is up + embeddable |
| GET/POST | `/grafana/*` | Browser iframe | Reverse proxy to Grafana :3000 |

The **Models** tab loads: `/grafana/d/llm-all-models` inside an iframe.

---

## 8. LiteLLM (Port 4000 — Primary Proxy Path)

**LiteLLM** = OpenAI-compatible API gateway. This is our **main production-shaped path** instead of Loki.

- Clients send `Authorization: Bearer <key>` to LiteLLM
- LiteLLM routes to Ollama
- The **`db_usage` callback** saves tokens, latency, prompts, and GPU-related portal metrics into Prometheus (via NSE Portal `/metrics`)

| Item | Detail |
|------|--------|
| Config | `litellm/config.yaml` |
| Callback | `litellm/db_usage_callback.py` |
| Start | `./scripts/start-litellm.sh` |

### LiteLLM callback flow

```mermaid
flowchart LR
  Client --> LiteLLM
  LiteLLM --> Ollama
  LiteLLM --> Callback[db_usage_callback.py]
  Callback --> Store[monitoring/store.py]
  Callback --> Metrics[monitoring/metrics.py]
  Callback --> Portal[POST /api/usage/record]
  Store --> DB[(Database)]
```

**On success or failure**, the callback:

1. Calls `record_usage()` → updates DB
2. Calls `record_request_log()` → saves prompt log
3. Calls `observe_api_key_request()` → updates Prometheus metrics on portal
4. POSTs to `http://localhost:3080/api/usage/record`

### LiteLLM client example

```bash
curl http://localhost:4000/v1/chat/completions \
  -H "Authorization: Bearer sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","messages":[{"role":"user","content":"Hi"}]}'
```

### Seed API keys (4 test projects)

| Project | Model | Virtual API key |
|---------|-------|-----------------|
| Project A | tinyllama | `sk-tiny-A-1` |
| Project B | tinyllama | `sk-tiny-B-2` (disabled in seed) |
| Project C | phi3:mini | `sk-phi3-C-1` |
| Project D | phi3:mini | `sk-phi3-D-2` |

---

## 9. Ollama API (External — Port 11434)

The exporter talks to Ollama internally. You can also test Ollama directly:

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/api/version` | Health check |
| GET | `/api/tags` | List installed models |
| POST | `/api/generate` | Raw inference (used by exporter) |

```bash
ollama pull tinyllama
ollama pull phi3:mini
curl http://localhost:11434/api/tags
```

---

## 10. How We Installed Prometheus and Grafana (Linux)

We did **not** use `apt install` for these tools. We download **portable binaries** into `.tools/` using shell scripts.

### One-time setup commands (Linux)

```bash
cd /path/to/llm-monitoring-poc

# Make scripts executable
chmod +x scripts/*.sh scripts/lib/stack.sh

# Enable conda in bash (once, then open new terminal)
conda init bash

# Full setup: conda env + download tools + build dashboards + init DB
./scripts/setup.sh

# Pull AI models
ollama pull tinyllama
ollama pull phi3:mini
```

### What `./scripts/setup.sh` does

1. Creates conda env `llm-monitoring-poc` from `environment.yml`
2. Runs `./scripts/install-tools.sh` → downloads binaries
3. Runs `./scripts/apply-grafana-branding.sh` → NSE branding in Grafana
4. Runs `build-dashboards.py` + `build-api-dashboard.py` → JSON dashboards
5. Runs `./scripts/init-db.sh` → SQLite/PostgreSQL schema + seed data

### What `./scripts/install-tools.sh` downloads (Linux)

| Tool | Version | Download source | Install location |
|------|---------|-----------------|------------------|
| **Prometheus** | 3.12.0 | GitHub releases (`prometheus-3.12.0.linux-amd64.tar.gz`) | `.tools/prometheus-3.12.0.linux-amd64/` |
| **Grafana** | 11.4.0 | grafana.com OSS release | `.tools/grafana-11.4.0/` |

**Behind the scenes**, the script uses:

```bash
curl -fsSL -o archive.tar.gz "<url>"
tar -xzf archive.tar.gz -C extract_folder
chmod +x prometheus   # or grafana-server
```

Logs and usage are stored in **SQLite/PostgreSQL** and on disk (`logs/requests.jsonl`). No separate log server is required.

### Daily run commands (Linux)

```bash
./scripts/start-stack.sh      # Start everything
./scripts/status.sh           # Health check
./scripts/generate-traffic.sh # Send sample prompts
./scripts/stop-stack.sh       # Stop all services
```

### Generate traffic with API keys

```bash
./scripts/init-db.sh
./scripts/generate-project-traffic.sh
./scripts/generate-bulk-traffic.sh 10   # 10 requests per key

curl -X POST http://localhost:8000/generate \
  -H "X-API-Key: sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","prompt":"Hello"}'
```

### Optional LiteLLM

```bash
./scripts/start-litellm.sh
```

---

## 11. What Prometheus Gives to Grafana

```mermaid
flowchart LR
  Exporter["Exporter /metrics"] -->|scrape every 5s| Prom[Prometheus :9090]
  Portal["NSE Portal /metrics"] -->|scrape every 5s| Prom
  Prom -->|PromQL queries| Grafana[Grafana panels]
```

**Prometheus is the numbers engine.**

- It **pulls** (scrapes) metrics from:
  - `localhost:8000/metrics` (exporter — LLM request stats)
  - `localhost:3080/metrics` (portal — per API key + CPU/GPU)
- It stores time-series data in `.data/prometheus/`
- **Grafana never talks to the exporter directly** — it asks Prometheus using **PromQL**

**Example PromQL** (what Grafana panels use):

```promql
sum(llm_requests_total) by (model, status)
sum(rate(llm_requests_total[1m])) * 60
histogram_quantile(0.95, sum(rate(llm_request_duration_seconds_bucket[5m])) by (le, model))
ollama_up
```

**Prometheus alerts** (in `prometheus/alert-rules.yml`):

- `LLMExporterDown`
- `OllamaDown`
- `LLMHighFailureRate`
- `LLMHighP95Latency`
- `LLMNoRecentSuccess`

View at: http://localhost:9090/alerts

---

## 12. Logs Without Loki (LiteLLM + Database)

We **no longer depend on Loki**. Request logs and prompts are stored in:

- **SQLite/PostgreSQL** → `request_logs` table (written by LiteLLM callback or exporter)
- **NSE Portal** → `/api/logs` and **Recent Prompts** tab
- **Disk backup** → `logs/requests.jsonl` and `logs/requests.csv` (from exporter)

```mermaid
flowchart LR
  LiteLLM[LiteLLM :4000] --> Callback[db_usage_callback.py]
  Exporter[Exporter :8000] --> Portal[NSE Portal]
  Callback --> DB[(request_logs table)]
  Callback --> Portal
  Portal --> NSE[NSE Dashboard Logs tab]
```

Grafana **does not** read logs from Loki anymore. It reads **numbers** from Prometheus only.

---

## 13. How Data Shows on the NSE Dashboard

Open: **http://localhost:3080**

### Dashboard layout (top to bottom)

| Section | Data source | API used |
|---------|-------------|----------|
| **Executive Overview** | DB + Prometheus + infra | `/api/observability/executive` |
| **Observability Summary** | Anomaly detection | `/api/observability/intelligence` |
| **Token usage chart** | API keys from DB | `/api/keys` |
| **Infrastructure cards** | Host CPU/RAM/GPU | `/api/infra` (refreshes every 1s) |
| **Database Storage** | SQLite/Postgres stats | `/api/database` |

### Tabs (what each tab shows)

| Tab | What you see | Where data comes from |
|-----|--------------|------------------------|
| **Users** | API keys, teams, token limits, actions | `/api/keys` (every 3s) |
| **Models** | Embedded Grafana charts | iframe → `/grafana/d/llm-all-models` → Prometheus |
| **Intelligence** | Failures, anomalies, insights | `/api/observability/intelligence` |
| **Logs** | Raw JSON log viewer | `/api/logs` |
| **Usage History** | Token events table | `/api/usage/recent` |
| **Recent Prompts** | Prompt text + latency | `/api/logs` → DB `request_logs` |
| **Database** | Raw SQL table viewer | `/api/database/table` |
| **Top Users** | Highest usage keys | `/api/keys` sorted client-side |

### How Grafana appears inside NSE Portal

```mermaid
flowchart TB
  Browser[NSE Portal Models tab]
  Portal[nse-portal/server.py]
  Grafana[Grafana :3000]
  Prom[Prometheus :9090]

  Browser -->|iframe src=/grafana/d/llm-all-models| Portal
  Portal -->|reverse proxy /grafana/*| Grafana
  Grafana -->|PromQL| Prom
  Prom -->|scraped metrics| Exporter[Exporter :8000]
```

- `theme.js` checks `/api/grafana/health` before showing the iframe
- Light/dark theme syncs with Grafana embed
- Header link **Metrics Console** opens Grafana in a new tab

### Grafana dashboards (standalone at :3000)

| Dashboard | UID | Shows |
|-----------|-----|-------|
| LLM — TinyLlama | `llm-tinyllama` | Metrics for `tinyllama` only |
| LLM — Phi-3 Mini | `llm-phi3-mini` | Metrics for `phi3:mini` only |
| LLM — All Models | `llm-all-models` | Compare all models |
| LLM — API Keys & Usage | `llm-api-keys` | Per-key token charts |
| LLM Observability POC | `llm-observability` | Legacy name, similar to All Models |

Folder in Grafana UI: **Dashboards → LLM Observability**

---

## 14. Callback Map (Who Calls Whom)

| From | To | Endpoint | When |
|------|-----|----------|------|
| **Prometheus** | Exporter | `GET /metrics` | Every 5 seconds |
| **Prometheus** | NSE Portal | `GET /metrics` | Every 5 seconds |
| **Exporter** | Ollama | `POST /api/generate` | Every inference request |
| **Exporter** | NSE Portal | `POST /api/usage/record` | After each request with API key |
| **Exporter** | NSE Portal | `POST /api/logs/record` | After each request |
| **LiteLLM callback** | NSE Portal | `POST /api/usage/record` | After each proxy request |
| **LiteLLM callback** | DB via `store.py` | `record_usage`, `record_request_log` | On success/failure |
| **Grafana** | Prometheus | PromQL HTTP API | When panels refresh |
| **observability.py** | Prometheus | `/api/v1/query` | Executive KPIs (P95 latency, etc.) |
| **observability.py** | Exporter | `GET /requests` | Fallback if DB logs empty |
| **dashboard.js** | NSE Portal | Many `/api/*` routes | Every 3–4 seconds (live UI) |

---

## 15. Quick Demo Script for the Meeting

**Before the meeting:**

```bash
./scripts/start-stack.sh
./scripts/status.sh          # All should show [OK]
./scripts/generate-traffic.sh
./scripts/generate-project-traffic.sh
```

**During the meeting — show in this order:**

1. **NSE Portal** → http://localhost:3080  
   - Executive overview, Users tab, infra cards

2. **Send live request:**

   ```bash
   curl -X POST http://localhost:8000/generate \
     -H "X-API-Key: sk-phi3-C-1" \
     -H "Content-Type: application/json" \
     -d '{"model":"phi3:mini","prompt":"Summarize LLM monitoring in one line."}'
   ```

3. **Refresh NSE Portal** → token counts go up on Project C row

4. **Models tab** → Grafana iframe shows latency/token charts

5. **Prometheus** → http://localhost:9090  
   - Targets page: `ollama_exporter` and `nse_portal` should be **UP**
   - Try query: `sum(llm_requests_total) by (model)`

6. **Grafana direct** → http://localhost:3000 (admin/admin)  
   - Open **LLM — All Models**

7. **Optional:** Show `logs/requests.jsonl` or Logs tab in portal

---

## 16. Key Talking Points (Simple Summary)

- We built a **full observability stack without Docker** — Conda for Python, downloaded binaries for Prometheus/Grafana.
- **Ollama** runs the models; the **exporter** is our smart gateway that measures everything.
- **Prometheus** collects numbers; **Grafana** draws graphs; **NSE Portal** adds business view (teams, API keys, quotas).
- **Callbacks** connect the pieces: exporter → portal DB, Prometheus → Grafana, optional LiteLLM → same DB.
- We use **LiteLLM + Prometheus** (not Loki) for metrics, GPU status, and API-key tracking.
- This is a **POC** — in production you keep Prometheus + Grafana + LiteLLM (or vLLM/TGI) as the platform layer.

---

## 17. Related Docs in This Repo

| File | Use |
|------|-----|
| `README.md` | Project overview |
| `SETUP.MD` | Detailed Windows setup |
| `architecture.md` | Deep architecture + file graph |
| `TEST.md` | End-to-end testing checklist |
| `OBSERVABILITY_REVIEW.md` | Production gaps and roadmap |

---

## 18. Prometheus — All Endpoints (Port 9090)

Base URL: **http://localhost:9090**

Prometheus is the **central metrics store**. Grafana never talks to the exporter or LiteLLM directly — it only queries Prometheus.

### 18.1 Web UI & health

| Method | Endpoint | Purpose |
|--------|----------|---------|
| GET | `/` | Prometheus web UI home |
| GET | `/-/healthy` | Health check (used by `status.sh`) |
| GET | `/-/ready` | Ready check |
| GET | `/graph` | PromQL query UI |
| GET | `/alerts` | Active alert rules |
| GET | `/targets` | Scrape target status (UP/DOWN) |
| GET | `/config` | Running config |
| GET | `/flags` | Command-line flags |

### 18.2 HTTP API (what Grafana and our code use)

| Method | Endpoint | Purpose | Example |
|--------|----------|---------|---------|
| GET | `/api/v1/query` | Instant PromQL query | `?query=ollama_up` |
| GET | `/api/v1/query_range` | Range PromQL query | Used by Grafana time-series panels |
| GET | `/api/v1/label/{name}/values` | List label values | `/api/v1/label/model/values` |
| GET | `/api/v1/series` | Match time series | Filter by metric name |
| GET | `/api/v1/targets` | Scrape targets JSON | Check `ollama_exporter`, `nse_portal` |
| GET | `/api/v1/rules` | Alert + recording rules | From `alert-rules.yml` |
| GET | `/api/v1/metadata` | Metric metadata | Metric help text |
| GET | `/api/v1/status/config` | Current config | Debugging |

**Who calls these:**

| Caller | Endpoint | Why |
|--------|----------|-----|
| **Grafana** | `/api/v1/query`, `/api/v1/query_range` | Every dashboard panel (PromQL) |
| **NSE Portal** (`observability.py`) | `/api/v1/query` | Executive KPIs (P95 latency, request rates) |
| **NSE Portal** (`server.py`) | `/api/v1/label/model/values` | Model dropdown discovery |
| **You (browser)** | `/graph`, `/targets`, `/alerts` | Manual debugging |

### 18.3 What Prometheus scrapes (inputs)

Configured in `prometheus/prometheus.yml` — scrape every **5 seconds**:

| Job name | Target | Metrics path | What it collects |
|----------|--------|--------------|------------------|
| `prometheus` | `localhost:9090` | `/metrics` | Prometheus self-metrics |
| `ollama_exporter` | `localhost:8000` | `/metrics` | LLM request metrics per model |
| `nse_portal` | `localhost:3080` | `/metrics` | Per-API-key metrics + **GPU/CPU/RAM** |

```mermaid
flowchart LR
  E[Exporter :8000/metrics] -->|scrape 5s| P[Prometheus]
  N[NSE Portal :3080/metrics] -->|scrape 5s| P
  P -->|PromQL| G[Grafana panels]
  P -->|PromQL| Obs[NSE observability APIs]
```

---

## 19. LiteLLM — All Endpoints (Port 4000)

Base URL: **http://localhost:4000**  
Config: `litellm/config.yaml`  
Callback: `litellm/db_usage_callback.py`  
Start: `./scripts/start-litellm.sh`

LiteLLM does **not** push metrics to Grafana directly. After each request, the **`db_usage` callback** writes to the database and updates Prometheus metrics on the NSE Portal (which Prometheus then scrapes).

### 19.1 Inference endpoints (client-facing)

| Method | Endpoint | Purpose |
|--------|----------|---------|
| **POST** | `/v1/chat/completions` | Main OpenAI-style chat API |
| **POST** | `/v1/completions` | Text completion API |
| **POST** | `/v1/embeddings` | Embeddings (if model supports) |
| **GET** | `/v1/models` | List available models |
| **GET** | `/health` | LiteLLM health check |
| **GET** | `/health/liveliness` | Liveness probe |
| **GET** | `/health/readiness` | Readiness probe |

### 19.2 POST `/v1/chat/completions` — headers & body

**Headers:**

| Header | Required | Meaning |
|--------|----------|---------|
| `Authorization` | Yes | `Bearer sk-tiny-A-1` (virtual API key) |
| `Content-Type` | Yes | `application/json` |

**JSON body (main fields):**

| Field | Required | Meaning |
|-------|----------|---------|
| `model` | Yes | `tinyllama` or `phi3:mini` |
| `messages` | Yes | Array of `{role, content}` objects |
| `stream` | No | `true` for streaming (default `false`) |
| `max_tokens` | No | Max output tokens |
| `temperature` | No | Randomness (0–1) |

**Example:**

```bash
curl http://localhost:4000/v1/chat/completions \
  -H "Authorization: Bearer sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{
    "model": "tinyllama",
    "messages": [{"role": "user", "content": "Explain GPU monitoring briefly."}]
  }'
```

### 19.3 Models configured in this project

From `litellm/config.yaml`:

| LiteLLM model name | Backend | Ollama model |
|--------------------|---------|--------------|
| `tinyllama` | `ollama/tinyllama` | `http://127.0.0.1:11434` |
| `phi3:mini` | `ollama/phi3:mini` | `http://127.0.0.1:11434` |

### 19.4 Callback endpoints LiteLLM calls (outbound)

After each success or failure, `db_usage_callback.py` calls **our** APIs (not LiteLLM endpoints):

| Method | Target | Payload fields |
|--------|--------|----------------|
| POST | `http://localhost:3080/api/usage/record` | `api_key`, `model`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `status`, `request_id` |
| (internal) | `monitoring/store.py` → `record_usage()` | Same + updates `api_keys`, `usage_events` tables |
| (internal) | `monitoring/store.py` → `record_request_log()` | `request_id`, `prompt`, `prompt_hash`, `prompt_preview`, `latency_ms`, tokens, `status`, `error` |
| (internal) | `monitoring/metrics.py` → `observe_api_key_request()` | Updates Prometheus counters on portal `/metrics` |

**Parameters extracted from LiteLLM callback (`kwargs` / response):**

| Parameter | Source | Stored where |
|-----------|--------|--------------|
| `api_key` | `metadata.user_api_key` or `kwargs.api_key` | DB + Prometheus label `api_key` |
| `model` | `kwargs.model` | DB + Prometheus label `model` |
| `prompt_tokens` | `response.usage.prompt_tokens` | DB + `llm_api_key_prompt_tokens_total` |
| `completion_tokens` | `response.usage.completion_tokens` | DB + `llm_api_key_completion_tokens_total` |
| `latency_ms` | `end_time - start_time` | DB + `llm_api_key_request_duration_seconds` |
| `status` | `success` or `failure` | DB + `llm_api_key_requests_total{status=...}` |
| `request_id` | `litellm_call_id` | DB `request_logs.request_id` |
| `prompt` / `prompt_preview` / `prompt_hash` | Extracted from messages | DB `request_logs` (not Prometheus) |

---

## 20. Metrics from Prometheus → Grafana

Grafana datasource: **Prometheus** (`uid: prometheus`, URL `http://localhost:9090`)  
Dashboard JSON: `grafana/dashboards/*.json` (built by `scripts/build-dashboards.py` and `scripts/build-api-dashboard.py`)

### 20.1 Exporter metrics (scraped from `:8000/metrics`)

These track **model-level** LLM performance (exporter or direct `/generate` traffic):

| Metric name | Type | Labels | What it measures | Grafana dashboard |
|-------------|------|--------|----------------|-------------------|
| `llm_requests_total` | Counter | `model`, `status` | Total requests (success/failure) | All Models, TinyLlama, Phi-3 |
| `llm_request_failures_total` | Counter | `model`, `reason` | Failed requests by reason | All Models |
| `llm_prompt_tokens_total` | Counter | `model` | Input tokens | Per-model dashboards |
| `llm_completion_tokens_total` | Counter | `model` | Output tokens | Per-model dashboards |
| `llm_total_tokens_total` | Counter | `model` | Input + output tokens | All Models (token rate panel) |
| `llm_request_duration_seconds` | Histogram | `model` | End-to-end latency | P50/P95 latency panels |
| `llm_prompt_request_duration_seconds` | Histogram | `model`, `prompt_hash`, `status` | Per-prompt latency (POC only) | — |
| `llm_output_tokens_per_second` | Histogram | `model` | Generation speed | Tokens/sec panel |
| `llm_requests_in_flight` | Gauge | `model` | Active requests right now | In-flight panel |
| `llm_last_success_timestamp_seconds` | Gauge | `model` | Last success time | Alert: `LLMNoRecentSuccess` |
| `llm_last_request_latency_ms` | Gauge | `model`, `status` | Most recent request latency | — |
| `ollama_up` | Gauge | — | 1 = Ollama reachable | Stat panel + `OllamaDown` alert |
| `llm_api_key_requests_total` | Counter | `api_key`, `team`, `project`, `model`, `status` | Per-key requests (exporter path) | API Keys dashboard |

**Example PromQL used in Grafana panels:**

| Panel | PromQL |
|-------|--------|
| Request rate | `sum(rate(llm_requests_total[5m])) by (status)` |
| Avg latency | `sum(rate(llm_request_duration_seconds_sum[5m])) / sum(rate(llm_request_duration_seconds_count[5m]))` |
| P95 latency | `histogram_quantile(0.95, sum(rate(llm_request_duration_seconds_bucket[5m])) by (le, model)) * 1000` |
| Token rate | `sum(rate(llm_total_tokens_total[5m])) by (model)` |
| Ollama health | `ollama_up` |

### 20.2 NSE Portal metrics (scraped from `:3080/metrics`)

These come from **LiteLLM callbacks** (and exporter usage pushes) + **host sensors** for GPU:

| Metric name | Type | Labels | What it measures | Grafana dashboard |
|-------------|------|--------|----------------|-------------------|
| `llm_api_key_prompt_tokens_total` | Counter | `api_key`, `team`, `project`, `model` | Prompt tokens per key | **LLM — API Keys & Usage** |
| `llm_api_key_completion_tokens_total` | Counter | `api_key`, `team`, `project`, `model` | Completion tokens per key | API Keys dashboard |
| `llm_api_key_requests_total` | Counter | `api_key`, `team`, `project`, `model`, `status` | Requests per key | API Keys dashboard |
| `llm_api_key_request_duration_seconds` | Histogram | `api_key`, `team`, `project`, `model` | Latency per key | P95 by API key panel |
| `llm_team_total_tokens` | Gauge | `team` | Total tokens per team (from DB sync) | API Keys stat panel |
| `llm_project_total_tokens` | Gauge | `project`, `team` | Total tokens per project | API Keys stat panel |
| **`host_gpu_usage_percent`** | Gauge | — | Overall GPU utilization % | **GPU usage panel** |
| **`host_gpu_memory_usage_percent`** | Gauge | — | GPU memory % | Available in `/metrics` |
| **`host_gpu_temperature_celsius`** | Gauge | — | GPU temperature | Available in `/metrics` |
| **`host_gpu_device_usage_percent`** | Gauge | `gpu`, `name` | Per-GPU utilization | **GPU usage by device** panel |
| **`host_gpu_device_memory_usage_percent`** | Gauge | `gpu`, `name` | Per-GPU memory | `/metrics` |
| **`host_gpu_device_temperature_celsius`** | Gauge | `gpu`, `name` | Per-GPU temperature | `/metrics` |
| **`host_cpu_usage_percent`** | Gauge | — | CPU utilization % | NSE Portal infra cards |
| **`host_ram_usage_percent`** | Gauge | — | RAM utilization % | NSE Portal infra cards |

**GPU data source:** `monitoring/infra.py` reads `nvidia-smi` / `pynvml` (Linux) or Windows perf counters, then `sync_metrics_from_db()` writes gauges on every `/metrics` scrape.

**Grafana PromQL for GPU (from `llm-api-keys` dashboard):**

```promql
host_gpu_device_usage_percent or host_gpu_usage_percent
```

### 20.3 Which Grafana dashboard shows what

| Dashboard | UID | Main Prometheus metrics used |
|-----------|-----|------------------------------|
| **LLM — TinyLlama** | `llm-tinyllama` | `llm_*{model="tinyllama"}`, `ollama_up` |
| **LLM — Phi-3 Mini** | `llm-phi3-mini` | `llm_*{model="phi3:mini"}`, `ollama_up` |
| **LLM — All Models** | `llm-all-models` | All `llm_*` by model; embedded in NSE **Models** tab |
| **LLM — API Keys & Usage** | `llm-api-keys` | `llm_api_key_*`, `llm_team_total_tokens`, **`host_gpu_*`** |
| **LLM Observability POC** | `llm-observability` | Same family as All Models |

### 20.4 Prometheus alerts (also driven by scraped metrics)

From `prometheus/alert-rules.yml`:

| Alert | Metric / expr | Meaning |
|-------|---------------|---------|
| `LLMExporterDown` | `up{job="ollama_exporter"} == 0` | Cannot scrape exporter |
| `OllamaDown` | `ollama_up == 0` | Ollama unreachable |
| `LLMHighFailureRate` | `llm_requests_total{status="failure"}` rate > 5% | Too many failures |
| `LLMHighP95Latency` | `llm_request_duration_seconds_bucket` P95 > 5s | Slow responses |
| `LLMNoRecentSuccess` | `llm_last_success_timestamp_seconds` stale > 10 min | No recent success |

---

## 21. LiteLLM Data → Grafana (Full Path)

LiteLLM has **no direct line to Grafana**. Everything goes through **callback → DB/portal metrics → Prometheus → Grafana**.

```mermaid
flowchart LR
  Client[Client Bearer key] --> LiteLLM[LiteLLM :4000]
  LiteLLM --> Ollama[Ollama :11434]
  LiteLLM --> CB[db_usage_callback.py]
  CB --> DB[(SQLite / PostgreSQL)]
  CB --> Metrics[observe_api_key_request]
  CB --> Portal[POST /api/usage/record]
  Metrics --> PM[/portal :3080/metrics/]
  Portal --> PM
  PM --> Prom[Prometheus scrape]
  Prom --> Grafana[Grafana PromQL panels]
  Infra[infra.py GPU sampler] --> PM
```

**What shows up in Grafana from LiteLLM traffic:**

| Data | Visible in Grafana? | Where |
|------|---------------------|-------|
| Tokens per API key | Yes | `llm_api_key_*` panels |
| Latency per API key | Yes | P95 histogram panel |
| Tokens per team/project | Yes | Stat panels |
| GPU usage during inference | Yes | `host_gpu_device_usage_percent` panel |
| Full prompt text | No (by design) | NSE Portal **Recent Prompts** tab (DB) |
| Request logs JSON | No | NSE Portal **Logs** tab (DB) |

**What shows on NSE Portal (not Grafana):**

| Data | API | Refresh |
|------|-----|---------|
| GPU/CPU/RAM live cards | `/api/infra` | Every 1 second |
| API key table | `/api/keys` | Every 3 seconds |
| Executive KPIs | `/api/observability/executive` | Every 4 seconds (uses Prometheus + DB) |
| Prompt logs | `/api/logs` | On tab load |

---

## 22. Quick Reference — Prometheus vs LiteLLM

| Question | Prometheus | LiteLLM |
|----------|------------|---------|
| **Port** | 9090 | 4000 |
| **Role** | Store time-series numbers | Route LLM requests + fire callbacks |
| **Talks to Grafana?** | Yes (Grafana queries it) | No (indirect via portal metrics) |
| **GPU metrics?** | Yes (scrapes portal `/metrics`) | No (GPU read by `infra.py` on portal) |
| **API-key metrics?** | Yes (from portal `/metrics`) | Writes them via callback |
| **Logs / prompts?** | No | Writes to DB via callback |
| **Main client endpoint** | `/api/v1/query` (PromQL) | `/v1/chat/completions` |
| **Start command** | `./scripts/start-stack.sh` | `./scripts/start-litellm.sh` |

---

*Good luck with your presentation.*
