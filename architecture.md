# LLM Monitoring POC — Architecture

This document describes how the observability stack fits together, the role of **Prometheus**, **Grafana**, and **LiteLLM** in this project, how source files connect, and how to run everything on **Linux**.

Windows users continue to use `scripts/*.ps1`. Linux and macOS use the parallel `scripts/*.sh` entry points (same behavior, no Docker).

**Stack decision:** Metrics and GPU status flow through **Prometheus → Grafana**. Usage, logs, and prompts flow through **LiteLLM callbacks + SQLite/PostgreSQL** (Loki is not used in the current stack).

---

## Architecture diagram

```text
┌─────────────────────────────────────────────────────────────────────────────────┐
│                              CLIENTS / USERS                                     │
│   Browser (NSE Portal)    curl / scripts    OpenAI clients (Bearer API key)     │
└───────────────┬─────────────────────┬──────────────────────────┬────────────────┘
                │                     │                          │
                ▼                     ▼                          ▼
┌───────────────────────┐  ┌────────────────────┐  ┌────────────────────────────┐
│   NSE PORTAL  :3080   │  │  EXPORTER  :8000   │  │     LITELLM  :4000         │
│  server.py + UI       │  │  exporter.py       │  │  config.yaml + callback    │
│  /api/*  /metrics     │  │  /generate /metrics│  │  /v1/chat/completions      │
│  /grafana/* proxy     │  └─────────┬──────────┘  └─────────────┬──────────────┘
└───────────┬───────────┘            │                             │
            │                        └──────────────┬──────────────┘
            │                                       ▼
            │                          ┌────────────────────────┐
            │                          │     OLLAMA  :11434      │
            │                          │  tinyllama  phi3:mini   │
            │                          └────────────────────────┘
            │
            ▼
┌─────────────────────────────────────────────────────────────────────────────────┐
│                         DATA LAYER (SQLite / PostgreSQL)                         │
│   teams · projects · api_keys · usage_events · request_logs                     │
└─────────────────────────────────────────────────────────────────────────────────┘
            ▲                          ▲
            │                          │
            │    db_usage_callback     │  POST /api/usage/record
            │    record_usage        │  POST /api/logs/record
            └──────────────────────────┘

┌───────────────────────┐       scrape /metrics every 5s       ┌───────────────────┐
│  EXPORTER  :8000      │ ─────────────────────────────────► │  PROMETHEUS :9090 │
│  llm_* model metrics  │                                    │  TSDB + alerts    │
└───────────────────────┘                                    └─────────┬─────────┘
┌───────────────────────┐       scrape /metrics every 5s               │
│  NSE PORTAL  :3080    │ ─────────────────────────────────►           │ PromQL
│  llm_api_key_*        │                                              ▼
│  host_gpu_* CPU RAM   │                                    ┌───────────────────┐
└───────────────────────┘                                    │   GRAFANA  :3000  │
         ▲                                                   │  dashboards JSON  │
         │ infra.py (nvidia-smi / psutil)                    └─────────┬─────────┘
         └─────────────────────────────────────────────────────────────┘
                              embedded in NSE Portal Models tab (/grafana/*)
```

### System architecture (Mermaid)

```mermaid
flowchart TB
  subgraph clients [Clients]
    Browser[NSE Portal Browser]
    Curl[curl / traffic scripts]
    LiteLLMClient[OpenAI-compatible clients]
  end

  subgraph portal [NSE Portal :3080]
    Server[server.py]
    UI[index.html · dashboard.js · observability.js]
    PortalAPI["/api/keys · /api/logs · /api/infra"]
    PortalMetrics["/metrics\nAPI-key + GPU + CPU + RAM"]
    GrafProxy["/grafana/* reverse proxy"]
    ObsPy[observability.py]
  end

  subgraph gateway [Inference gateways]
    Exporter["Exporter :8000\nollama-exporter/exporter.py"]
    LiteLLM["LiteLLM :4000\nlitellm/config.yaml"]
    Callback["db_usage_callback.py"]
  end

  subgraph inference [Inference engine]
    Ollama["Ollama :11434\ntinyllama · phi3:mini"]
  end

  subgraph storage [Persistence]
    DB[("SQLite / PostgreSQL\nteams · api_keys · request_logs")]
    Disk["logs/requests.jsonl · requests.csv"]
  end

  subgraph observability [Observability]
    Prom["Prometheus :9090\nscrape 5s · alert-rules.yml"]
    Infra["infra.py\nGPU · CPU · RAM sampler"]
    Grafana["Grafana :3000\nPromQL dashboards"]
  end

  Browser --> Server
  Server --> UI
  Server --> PortalAPI
  Server --> PortalMetrics
  Server --> GrafProxy
  Server --> ObsPy
  Server --> DB
  Infra --> PortalMetrics
  GrafProxy --> Grafana

  Curl --> Exporter
  LiteLLMClient --> LiteLLM
  LiteLLM --> Ollama
  LiteLLM --> Callback
  Callback --> DB
  Callback --> PortalMetrics
  Callback -->|POST /api/usage/record| Server

  Exporter --> Ollama
  Exporter --> Disk
  Exporter -->|POST /api/usage/record| Server
  Exporter -->|POST /api/logs/record| Server
  Exporter -->|/metrics| Prom

  PortalMetrics --> Prom
  Prom -->|PromQL| Grafana
  Prom -->|/api/v1/query| ObsPy
```

### Metrics & GPU path (Prometheus → Grafana)

```mermaid
flowchart LR
  subgraph sources [Metric sources]
    E["Exporter :8000\nllm_requests_total\nllm_request_duration_seconds\nollama_up"]
    P3080["NSE Portal :3080\nllm_api_key_*_total\nhost_gpu_device_usage_percent\nhost_cpu_usage_percent"]
  end

  subgraph prom [Prometheus :9090]
    Scrape["scrape_configs\nollama_exporter · nse_portal"]
    TSDB[".data/prometheus TSDB"]
    Alerts["alert-rules.yml"]
  end

  subgraph grafana [Grafana :3000]
    AllModels["llm-all-models\nper-model latency · tokens"]
    ApiKeys["llm-api-keys\nper-key usage · GPU panel"]
    PerModel["llm-tinyllama · llm-phi3-mini"]
  end

  E -->|GET /metrics| Scrape
  P3080 -->|GET /metrics| Scrape
  Scrape --> TSDB
  TSDB --> Alerts
  TSDB -->|PromQL| AllModels
  TSDB -->|PromQL| ApiKeys
  TSDB -->|PromQL| PerModel
```

### LiteLLM request path

```mermaid
sequenceDiagram
  participant C as Client
  participant L as LiteLLM :4000
  participant O as Ollama :11434
  participant CB as db_usage_callback
  participant DB as SQLite / PostgreSQL
  participant N as NSE Portal :3080
  participant P as Prometheus :9090
  participant G as Grafana :3000

  C->>L: POST /v1/chat/completions (Bearer sk-tiny-A-1)
  L->>O: ollama/tinyllama generate
  O-->>L: tokens + latency
  L->>CB: success_callback / failure_callback
  CB->>DB: record_usage + record_request_log
  CB->>N: observe_api_key_request → /metrics gauges
  CB->>N: POST /api/usage/record
  P->>N: scrape /metrics every 5s
  G->>P: PromQL (llm_api_key_*, host_gpu_*)
  C->>N: GET /api/keys (live dashboard)
```

### Exporter request path (direct /generate)

```mermaid
sequenceDiagram
  participant C as Client
  participant E as Exporter :8000
  participant O as Ollama :11434
  participant P as Prometheus :9090
  participant N as NSE Portal :3080
  participant G as Grafana :3000

  C->>E: POST /generate (+ optional X-API-Key)
  E->>O: POST /api/generate
  O-->>E: tokens + latency
  E->>E: llm_* Prometheus counters on /metrics
  E->>N: POST /api/usage/record + /api/logs/record
  E->>E: append logs/requests.jsonl
  P->>E: scrape /metrics every 5s
  P->>N: scrape /metrics every 5s
  G->>P: PromQL queries
  C->>N: GET /api/keys, /grafana/* dashboards
```

---

## Use cases in this project

### Prometheus

| Use case | How this project uses it |
|----------|---------------------------|
| **Time-series metrics store** | Scrapes `localhost:8000` (exporter) and `localhost:3080/metrics` (NSE portal) every 5s per `prometheus/prometheus.yml`. |
| **SLO / alerting** | Loads `prometheus/alert-rules.yml` — exporter down, Ollama down, high failure rate, high P95 latency, no recent success. |
| **Dashboard query engine** | Grafana panels use PromQL (e.g. `sum(llm_requests_total)`, latency histograms, per-model breakdown). |
| **Health after restart** | `./scripts/seed-metrics.sh` or traffic scripts populate series so panels are not empty. |

Prometheus does **not** run inference; it only collects numeric samples the exporter and portal expose.

### Grafana

| Use case | How this project uses it |
|----------|---------------------------|
| **LLM ops dashboards** | JSON under `grafana/dashboards/` (generated by `scripts/build-dashboards.py`, `scripts/build-api-dashboard.py`), provisioned via `grafana/provisioning/`. |
| **Prometheus datasource** | `grafana/provisioning/datasources/datasources.yml` — Prometheus only (`uid: prometheus`). All panels use PromQL. |
| **Per-model and API-key views** | Dashboards: TinyLlama, Phi-3 Mini, All Models, API Keys & Usage. |
| **Embedded in NSE portal** | `nse-portal/server.py` proxies `/grafana/*` so the Models tab embeds dashboards with shared theme. |

Grafana does **not** store business usage rows for API keys; that lives in PostgreSQL/SQLite via `monitoring/store.py`.

### LiteLLM

| Use case | How this project uses it |
|----------|---------------------------|
| **OpenAI-compatible proxy** | `litellm/config.yaml` maps virtual keys to `ollama/tinyllama` and `ollama/phi3:mini` on port **4000**. |
| **Centralized API key routing** | Same seed keys as the NSE dashboard (Project A–D). Clients use `Authorization: Bearer <key>`. |
| **Usage persistence** | `litellm/db_usage_callback.py` writes token/latency/prompt events to DB via `monitoring.store.record_usage` and `record_request_log`. |
| **Prometheus metrics bridge** | Callback calls `observe_api_key_request()` → portal `/metrics` → Prometheus scrape → Grafana API-key + GPU panels. |
| **Production-shaped path** | Primary inference path alongside the PoC exporter; keeps Prometheus + Grafana as the metrics platform. |

Start LiteLLM separately: `./scripts/start-litellm.sh` (stack starts exporter + portal + Prometheus + Grafana via `./scripts/start-stack.sh`).

---

## Component map (ports)

| Port | Service | Main files |
|------|---------|------------|
| 11434 | Ollama | (external install) |
| 8000 | Ollama exporter / gateway | `ollama-exporter/exporter.py` |
| 3080 | NSE portal | `nse-portal/server.py`, `dashboard.js`, `observability.js` |
| 9090 | Prometheus | `prometheus/prometheus.yml`, `prometheus/alert-rules.yml` |
| 3000 | Grafana | `grafana/custom.ini`, `grafana/provisioning/*`, `grafana/dashboards/*.json` |
| 4000 | LiteLLM | `litellm/config.yaml`, `litellm/db_usage_callback.py` |
| 5432 | PostgreSQL (optional) | `db/schema.sql`, `db/seed.sql` |

---

## File integration graph (linked)

Every project file below is linked. Arrows in diagrams use these **edge types**:

| Symbol | Meaning | Example |
|--------|---------|---------|
| solid arrow | imports, sources, or generates | `server.py` → `store.py` |
| dashed arrow | HTTP / scrape / push at runtime | Prometheus → exporter `/metrics` |
| dotted arrow | static assets (CSS, JSON, SQL) | `index.html` → `dashboard.js` |

**Jump to a layer:** [Bootstrap scripts](#layer-1-bootstrap--operations) · [Python imports](#layer-2-python-import-graph) · [Frontend](#layer-3-frontend--portal-ui) · [Config & observability](#layer-4-config--observability-stack) · [Full edge registry](#complete-edge-registry-all-files)

---

### Master linked graph (all layers)

```mermaid
flowchart TB
  subgraph L1 [Layer 1 — Bootstrap]
    envYml["environment.yml"]
    stackLib["scripts/lib/stack.sh"]
    setupSh["scripts/setup.sh"]
    installSh["scripts/install-tools.sh"]
    startSh["scripts/start-stack.sh"]
    buildDash["scripts/build-dashboards.py"]
    buildApi["scripts/build-api-dashboard.py"]
    initDbSh["scripts/init-db.sh"]
    trafficSh["scripts/generate-traffic.sh"]
    brandSh["scripts/apply-grafana-branding.sh"]
  end

  subgraph L2 [Layer 2 — Python]
    exporter["ollama-exporter/exporter.py"]
    portal["nse-portal/server.py"]
    store["monitoring/store.py"]
    dbpy["monitoring/db.py"]
    metrics["monitoring/metrics.py"]
    infra["monitoring/infra.py"]
    obs["monitoring/observability.py"]
    intel["monitoring/intelligence.py"]
    callback["litellm/db_usage_callback.py"]
    litellmCfg["litellm/config.yaml"]
  end

  subgraph L3 [Layer 3 — Portal UI]
    indexHtml["nse-portal/index.html"]
    themeJs["nse-portal/theme.js"]
    dashJs["nse-portal/dashboard.js"]
    obsJs["nse-portal/observability.js"]
    appJs["nse-portal/app.js"]
  end

  subgraph L4 [Layer 4 — Config & data]
    promYml["prometheus/prometheus.yml"]
    alerts["prometheus/alert-rules.yml"]
    grafIni["grafana/custom.ini"]
    grafDS["grafana/provisioning/datasources/datasources.yml"]
    grafProv["grafana/provisioning/dashboards/dashboards.yml"]
    grafJson["grafana/dashboards/*.json"]
    schema["db/schema.sql"]
    seed["db/seed.sql"]
    brandCss["grafana/branding/nse-custom.css"]
  end

  envYml --> setupSh
  stackLib --> setupSh
  stackLib --> startSh
  setupSh --> installSh
  setupSh --> buildDash
  setupSh --> buildApi
  setupSh --> initDbSh
  setupSh --> brandSh
  startSh --> promYml
  startSh --> grafIni
  startSh --> exporter
  startSh --> portal
  buildDash --> grafJson
  buildApi --> grafJson
  initDbSh --> store
  brandSh --> brandCss
  brandSh --> grafIni

  exporter -.->|HTTP POST /api/usage/record| portal
  exporter -.->|import validate_request| store
  portal --> store
  portal --> metrics
  portal --> infra
  portal --> obs
  obs --> intel
  obs --> store
  obs --> infra
  store --> dbpy
  dbpy --> schema
  dbpy --> seed
  metrics --> store
  metrics --> infra
  callback --> store
  callback --> metrics
  litellmCfg --> callback

  indexHtml --> themeJs
  indexHtml --> dashJs
  indexHtml --> obsJs
  indexHtml --> appJs
  dashJs -.->|fetch /api/*| portal
  obsJs -.->|fetch /api/*| portal
  appJs -.->|fetch /api/*| portal
  themeJs -.->|fetch /api/grafana/health| portal
  portal -.->|proxy /grafana/*| grafIni
  portal -.->|fetch :8000 /requests| exporter

  promYml -.->|scrape :8000| exporter
  promYml -.->|scrape :3080/metrics| portal
  alerts --> promYml
  grafDS -.-> promYml
  grafProv --> grafJson
  grafJson -.->|PromQL uid=prometheus| promYml
  callback -.->|POST /api/usage/record| portal
  trafficSh -.->|POST /generate| exporter

  click envYml "environment.yml"
  click stackLib "scripts/lib/stack.sh"
  click setupSh "scripts/setup.sh"
  click startSh "scripts/start-stack.sh"
  click exporter "ollama-exporter/exporter.py"
  click portal "nse-portal/server.py"
  click store "monitoring/store.py"
  click promYml "prometheus/prometheus.yml"
  click grafJson "grafana/dashboards/llm-all-models.json"
```

---

### Layer 1 — Bootstrap & operations

```mermaid
flowchart TD
  env["environment.yml"]
  slib["scripts/lib/stack.sh"]
  slibWin["scripts/lib/stack.ps1"]

  setup["scripts/setup.sh"]
  install["scripts/install-tools.sh"]
  brand["scripts/apply-grafana-branding.sh"]
  b1["scripts/build-dashboards.py"]
  b2["scripts/build-api-dashboard.py"]
  idb["scripts/init-db.sh"]
  start["scripts/start-stack.sh"]
  stop["scripts/stop-stack.sh"]
  stat["scripts/status.sh"]
  seed["scripts/seed-metrics.sh"]
  gen["scripts/generate-traffic.sh"]
  genP["scripts/generate-project-traffic.sh"]
  genB["scripts/generate-bulk-traffic.sh"]
  lit["scripts/start-litellm.sh"]
  sync["scripts/sync-grafana-dashboards.sh"]

  env -->|conda env create| setup
  slib --> setup
  slib --> start
  slib --> stop
  slib --> stat
  setup --> install
  setup --> brand
  setup --> b1
  setup --> b2
  setup --> idb
  start -->|if missing| install
  start -->|sync + brand| brand
  seed --> gen
  genP --> gen
  lit --> idb
  sync --> b1
  sync --> b2

  install --> tools[".tools/prometheus grafana"]
  start --> tools
  start --> pids[".run/*.pid"]
  start --> data[".data/prometheus grafana"]

  click env "environment.yml"
  click slib "scripts/lib/stack.sh"
  click setup "scripts/setup.sh"
  click start "scripts/start-stack.sh"
  click b1 "scripts/build-dashboards.py"
```

| Script | Starts / calls | Key outputs |
|--------|----------------|-------------|
| [scripts/setup.sh](scripts/setup.sh) | [install-tools.sh](scripts/install-tools.sh), [build-dashboards.py](scripts/build-dashboards.py), [build-api-dashboard.py](scripts/build-api-dashboard.py), [init-db.sh](scripts/init-db.sh), [apply-grafana-branding.sh](scripts/apply-grafana-branding.sh) | `.tools/`, dashboard JSON, DB |
| [scripts/start-stack.sh](scripts/start-stack.sh) | Prometheus, Grafana, [exporter.py](ollama-exporter/exporter.py), [server.py](nse-portal/server.py) | `.run/*.pid`, running stack |
| [scripts/lib/stack.sh](scripts/lib/stack.sh) | Shared by all `*.sh`; writes [dashboards.yml](grafana/provisioning/dashboards/dashboards.yml) path | — |

---

### Layer 2 — Python import graph

Solid arrows = `import` / `from … import` at load or call time.

```mermaid
flowchart BT
  dbpy["monitoring/db.py"]
  infra["monitoring/infra.py"]
  intel["monitoring/intelligence.py"]
  store["monitoring/store.py"]
  metrics["monitoring/metrics.py"]
  obs["monitoring/observability.py"]
  portal["nse-portal/server.py"]
  exporter["ollama-exporter/exporter.py"]
  callback["litellm/db_usage_callback.py"]

  dbpy -->|reads| schema["db/schema.sql"]
  dbpy -->|reads| seed["db/seed.sql"]
  store --> dbpy
  store --> infra
  metrics --> infra
  metrics --> store
  obs --> infra
  obs --> intel
  obs --> store
  portal --> store
  portal --> metrics
  portal --> infra
  portal --> obs
  exporter -->|lazy import validate_request| store
  callback --> store
  callback --> metrics

  click store "monitoring/store.py"
  click portal "nse-portal/server.py"
  click exporter "ollama-exporter/exporter.py"
```

| File | Imports from | Exposed to |
|------|----------------|------------|
| [monitoring/db.py](monitoring/db.py) | — (reads [schema.sql](db/schema.sql), [seed.sql](db/seed.sql)) | [store.py](monitoring/store.py) |
| [monitoring/store.py](monitoring/store.py) | `db`, `infra` | [server.py](nse-portal/server.py), [exporter.py](ollama-exporter/exporter.py), [db_usage_callback.py](litellm/db_usage_callback.py) |
| [monitoring/metrics.py](monitoring/metrics.py) | `infra`, `store` | [server.py](nse-portal/server.py), [db_usage_callback.py](litellm/db_usage_callback.py) |
| [monitoring/observability.py](monitoring/observability.py) | `infra`, `intelligence`, `store` | [server.py](nse-portal/server.py) |
| [monitoring/intelligence.py](monitoring/intelligence.py) | — | [observability.py](monitoring/observability.py) |
| [monitoring/infra.py](monitoring/infra.py) | `psutil`, `nvidia-smi` (optional) | `store`, `metrics`, `observability`, [server.py](nse-portal/server.py) |

---

### Layer 3 — Frontend → portal UI

```mermaid
flowchart LR
  idx["nse-portal/index.html"]
  tv["theme-vars.css"]
  st["styles.css"]
  ops["ops-dashboard.css"]
  ent["enterprise.css"]
  th["theme.js"]
  app["app.js"]
  obsj["observability.js"]
  dash["dashboard.js"]
  srv["nse-portal/server.py"]
  assets["nse-portal/assets/*.svg"]

  idx --> tv
  idx --> st
  idx --> ops
  idx --> ent
  idx --> th
  idx --> app
  idx --> obsj
  idx --> dash
  idx --> assets
  srv -->|serves static| idx

  dash -.->|GET /api/keys| srv
  dash -.->|GET /api/infra| srv
  dash -.->|POST /api/keys/...| srv
  obsj -.->|GET /api/observability/*| srv
  obsj -.->|GET /api/logs| srv
  app -.->|GET /api/usage/*| srv
  th -.->|GET /api/grafana/health| srv
  idx -.->|iframe src /grafana/d/...| srv

  click idx "nse-portal/index.html"
  click dash "nse-portal/dashboard.js"
  click srv "nse-portal/server.py"
```

| UI file | Calls (HTTP) | Backend handler |
|---------|----------------|-----------------|
| [dashboard.js](nse-portal/dashboard.js) | `/api/keys`, `/api/infra`, `/api/keys/{id}/*` | [server.py](nse-portal/server.py) `do_GET` / `do_POST` / `do_DELETE` |
| [observability.js](nse-portal/observability.js) | `/api/observability/executive`, `/api/observability/intelligence`, `/api/logs` | `build_executive_overview`, `build_intelligence_payload` in [observability.py](monitoring/observability.py) |
| [app.js](nse-portal/app.js) | `/api/usage/recent`, `/api/usage/aggregate` | [store.py](monitoring/store.py) aggregates |
| [theme.js](nse-portal/theme.js) | `/api/grafana/health` | Proxies Grafana `:3000` |

---

### Layer 4 — Config & observability stack

```mermaid
flowchart TB
  subgraph prom [Prometheus]
    py["prometheus/prometheus.yml"]
    ar["prometheus/alert-rules.yml"]
  end

  subgraph graf [Grafana]
    ci["grafana/custom.ini"]
    ds["grafana/provisioning/datasources/datasources.yml"]
    dp["grafana/provisioning/dashboards/dashboards.yml"]
    dj["grafana/dashboards/llm-all-models.json"]
    dj2["grafana/dashboards/llm-api-keys.json"]
    dj3["grafana/dashboards/llm-tinyllama.json"]
    dj4["grafana/dashboards/llm-phi3-mini.json"]
    bc["grafana/branding/nse-custom.css"]
  end

  exp["ollama-exporter/exporter.py"]
  prt["nse-portal/server.py"]
  cb["litellm/db_usage_callback.py"]
  infraPy["monitoring/infra.py"]

  ar -->|rule_files| py
  py -->|scrape :8000| exp
  py -->|scrape :3080/metrics| prt
  ds -->|url :9090| py
  dp -->|options.path| dj
  dp --> dj2
  dp --> dj3
  dp --> dj4
  b1["scripts/build-dashboards.py"] --> dj
  b1 --> dj3
  b1 --> dj4
  b2["scripts/build-api-dashboard.py"] --> dj2
  dj -->|uid prometheus| py
  dj2 -->|host_gpu_* metrics| prt
  cb -->|observe_api_key_request| prt
  infraPy -->|GPU CPU RAM gauges| prt
  ci -->|GF_PATHS_*| dp
  brand["scripts/apply-grafana-branding.sh"] --> bc

  click py "prometheus/prometheus.yml"
  click ds "grafana/provisioning/datasources/datasources.yml"
  click dj "grafana/dashboards/llm-all-models.json"
```

| Config file | Wired by | Runtime consumer |
|-------------|----------|------------------|
| [prometheus/prometheus.yml](prometheus/prometheus.yml) | [start-stack.sh](scripts/start-stack.sh) | Scrapes [exporter.py](ollama-exporter/exporter.py), [server.py](nse-portal/server.py) `/metrics` |
| [prometheus/alert-rules.yml](prometheus/alert-rules.yml) | referenced in `prometheus.yml` | PromQL on `llm_*` metrics |
| [grafana/provisioning/datasources/datasources.yml](grafana/provisioning/datasources/datasources.yml) | Grafana startup | UID `prometheus` — all panels use PromQL |
| [grafana/provisioning/dashboards/dashboards.yml](grafana/provisioning/dashboards/dashboards.yml) | [stack.sh](scripts/lib/stack.sh) `sync_grafana_dashboards` | Loads all `grafana/dashboards/*.json` |
| [grafana/custom.ini](grafana/custom.ini) | `GF_PATHS_CONFIG` in [stack.sh](scripts/lib/stack.sh) | Anonymous embed; home dashboard `llm-all-models` |
| [litellm/config.yaml](litellm/config.yaml) | [start-litellm.sh](scripts/start-litellm.sh) | Routes keys → Ollama; callbacks → [db_usage_callback.py](litellm/db_usage_callback.py) |

---

### Runtime HTTP graph (dashed = network)

```mermaid
flowchart LR
  client((Client))
  exp["exporter :8000"]
  ollama["Ollama :11434"]
  portal["portal :3080"]
  prom["Prometheus :9090"]
  graf["Grafana :3000"]
  lit["LiteLLM :4000"]
  cb["db_usage_callback"]
  db[("SQLite / PostgreSQL")]

  client -->|POST /generate| exp
  client -->|Bearer key| lit
  lit --> ollama
  lit --> cb
  cb -->|record_usage| db
  cb -->|observe_api_key_request| portal
  exp --> ollama
  exp -->|POST /api/usage/record| portal
  exp -->|POST /api/logs/record| portal
  exp -->|validate_request| db
  portal --> db
  prom -->|scrape /metrics| exp
  prom -->|scrape /metrics| portal
  graf -->|PromQL| prom
  client -->|GET /api/*| portal
  portal -->|proxy /grafana| graf
  obs["observability.py"] -->|GET /requests| exp
  obs -->|query API| prom
```

---

### Complete edge registry (all files)

Each row lists **outbound integrations** (click to open).

#### Root & environment

| File | Integrates with |
|------|-----------------|
| [environment.yml](environment.yml) | Consumed by [setup.sh](scripts/setup.sh) → conda env for all Python services |
| [README.md](README.md) | Documents scripts and [architecture.md](architecture.md) |

#### `db/`

| File | Integrates with |
|------|-----------------|
| [db/schema.sql](db/schema.sql) | Loaded by [monitoring/db.py](monitoring/db.py) `init_schema()` (PostgreSQL) |
| [db/seed.sql](db/seed.sql) | Seeds teams, projects, API keys → read by [store.py](monitoring/store.py) / portal Users tab |

#### `monitoring/`

| File | Integrates with |
|------|-----------------|
| [monitoring/__init__.py](monitoring/__init__.py) | Package marker for imports from exporter, portal, LiteLLM |
| [monitoring/db.py](monitoring/db.py) | ← [schema.sql](db/schema.sql), [seed.sql](db/seed.sql); → [store.py](monitoring/store.py) |
| [monitoring/store.py](monitoring/store.py) | ← `db`, [infra.py](monitoring/infra.py); → [server.py](nse-portal/server.py), [exporter.py](ollama-exporter/exporter.py), [db_usage_callback.py](litellm/db_usage_callback.py) |
| [monitoring/metrics.py](monitoring/metrics.py) | Prometheus gauges on portal `/metrics`; ← [store.py](monitoring/store.py), [infra.py](monitoring/infra.py) |
| [monitoring/infra.py](monitoring/infra.py) | Host CPU/GPU/RAM → portal `/api/infra` and metrics |
| [monitoring/intelligence.py](monitoring/intelligence.py) | Anomaly/failure helpers → [observability.py](monitoring/observability.py) |
| [monitoring/observability.py](monitoring/observability.py) | HTTP to exporter `:8000`, Prometheus `:9090`; → portal `/api/observability/*` |

#### `ollama-exporter/`

| File | Integrates with |
|------|-----------------|
| [ollama-exporter/exporter.py](ollama-exporter/exporter.py) | → Ollama; → [portal](nse-portal/server.py) `/api/usage/record` + `/api/logs/record`; → [store.validate_request](monitoring/store.py); `/metrics` ← [prometheus.yml](prometheus/prometheus.yml); logs → `logs/requests.jsonl` |
| [ollama-exporter/requirements.txt](ollama-exporter/requirements.txt) | Overlaps [environment.yml](environment.yml) (`prometheus-client`) |

#### `nse-portal/`

| File | Integrates with |
|------|-----------------|
| [nse-portal/server.py](nse-portal/server.py) | Serves UI; proxies [Grafana](grafana/custom.ini); imports full `monitoring` stack |
| [nse-portal/index.html](nse-portal/index.html) | → CSS ([theme-vars.css](nse-portal/theme-vars.css), [styles.css](nse-portal/styles.css), …); → JS below |
| [nse-portal/theme.js](nse-portal/theme.js) | → `/api/grafana/health`; theme for Grafana iframe |
| [nse-portal/dashboard.js](nse-portal/dashboard.js) | → `/api/keys`, `/api/infra` |
| [nse-portal/observability.js](nse-portal/observability.js) | → `/api/observability/*`, `/api/logs` |
| [nse-portal/app.js](nse-portal/app.js) | → `/api/usage/*`; health links to Prometheus/Grafana |
| [nse-portal/assets/*](nse-portal/assets/) | Logos; optional copy from [grafana/branding/nse-logo.png](grafana/branding/nse-logo.png) via [stack.sh](scripts/lib/stack.sh) |

#### `litellm/`

| File | Integrates with |
|------|-----------------|
| [litellm/config.yaml](litellm/config.yaml) | Ollama `:11434`; env `DATABASE_URL`; callback `db_usage` |
| [litellm/db_usage_callback.py](litellm/db_usage_callback.py) | LiteLLM success/failure → [store.record_usage](monitoring/store.py), [metrics.observe_api_key_request](monitoring/metrics.py) |

#### `prometheus/` · `grafana/`

| File | Integrates with |
|------|-----------------|
| [prometheus/prometheus.yml](prometheus/prometheus.yml) | Scrapes exporter + portal; loads [alert-rules.yml](prometheus/alert-rules.yml) |
| [prometheus/alert-rules.yml](prometheus/alert-rules.yml) | PromQL on metrics from [exporter.py](ollama-exporter/exporter.py) |
| [grafana/custom.ini](grafana/custom.ini) | Grafana process flags from [stack.sh](scripts/lib/stack.sh) |
| [grafana/provisioning/datasources/datasources.yml](grafana/provisioning/datasources/datasources.yml) | Points to Prometheus (`http://localhost:9090`) |
| [grafana/provisioning/dashboards/dashboards.yml](grafana/provisioning/dashboards/dashboards.yml) | File provider → [grafana/dashboards/](grafana/dashboards/) |
| [grafana/dashboards/llm-all-models.json](grafana/dashboards/llm-all-models.json) | Generated by [build-dashboards.py](scripts/build-dashboards.py) |
| [grafana/dashboards/llm-tinyllama.json](grafana/dashboards/llm-tinyllama.json) | Generated by [build-dashboards.py](scripts/build-dashboards.py) |
| [grafana/dashboards/llm-phi3-mini.json](grafana/dashboards/llm-phi3-mini.json) | Generated by [build-dashboards.py](scripts/build-dashboards.py) |
| [grafana/dashboards/llm-api-keys.json](grafana/dashboards/llm-api-keys.json) | Generated by [build-api-dashboard.py](scripts/build-api-dashboard.py) |
| [grafana/dashboards/llm-observability.json](grafana/dashboards/llm-observability.json) | Legacy alias / same family as all-models |
| [grafana/branding/nse-custom.css](grafana/branding/nse-custom.css) | Copied into Grafana `public/` by [apply-grafana-branding.sh](scripts/apply-grafana-branding.sh) |
| [grafana/branding/*.svg](grafana/branding/) | Menu/logo assets for Grafana + portal |

#### `scripts/`

| File | Integrates with |
|------|-----------------|
| [scripts/lib/stack.sh](scripts/lib/stack.sh) | Paths, conda, start/stop Grafana; sync [dashboards.yml](grafana/provisioning/dashboards/dashboards.yml) |
| [scripts/lib/stack.ps1](scripts/lib/stack.ps1) | Windows twin of `stack.sh` |
| [scripts/setup.sh](scripts/setup.sh) | Full bootstrap chain (see Layer 1) |
| [scripts/install-tools.sh](scripts/install-tools.sh) | Downloads into `.tools/` |
| [scripts/start-stack.sh](scripts/start-stack.sh) | Starts entire stack |
| [scripts/stop-stack.sh](scripts/stop-stack.sh) | Stops via `.run/*.pid` |
| [scripts/status.sh](scripts/status.sh) | Health URLs for all services |
| [scripts/init-db.sh](scripts/init-db.sh) | → [store.ensure_db](monitoring/store.py) |
| [scripts/build-dashboards.py](scripts/build-dashboards.py) | → [grafana/dashboards/](grafana/dashboards/) |
| [scripts/build-api-dashboard.py](scripts/build-api-dashboard.py) | → [llm-api-keys.json](grafana/dashboards/llm-api-keys.json) |
| [scripts/apply-grafana-branding.sh](scripts/apply-grafana-branding.sh) | → Grafana install under `.tools/` |
| [scripts/generate-traffic.sh](scripts/generate-traffic.sh) | HTTP → [exporter](ollama-exporter/exporter.py) |
| [scripts/generate-project-traffic.sh](scripts/generate-project-traffic.sh) | HTTP → exporter with seed API keys |
| [scripts/generate-bulk-traffic.sh](scripts/generate-bulk-traffic.sh) | Parallel HTTP → exporter |
| [scripts/seed-metrics.sh](scripts/seed-metrics.sh) | → [generate-traffic.sh](scripts/generate-traffic.sh) → Prometheus |
| [scripts/start-litellm.sh](scripts/start-litellm.sh) | → [config.yaml](litellm/config.yaml), [init-db.sh](scripts/init-db.sh) |
| [scripts/sync-grafana-dashboards.sh](scripts/sync-grafana-dashboards.sh) | Regenerate + copy dashboards to `.data/grafana` |

#### Generated / runtime (gitignored but linked)

| Path | Written by | Read by |
|------|------------|---------|
| `.tools/` | [install-tools.sh](scripts/install-tools.sh) | [start-stack.sh](scripts/start-stack.sh) |
| `.data/llm_monitoring.db` | [db.py](monitoring/db.py) | [store.py](monitoring/store.py) |
| `.data/prometheus/` | Prometheus TSDB | [prometheus.yml](prometheus/prometheus.yml) |
| `.data/grafana/` | Grafana + dashboard copy | [custom.ini](grafana/custom.ini) |
| `.run/*.pid` | [stack.sh](scripts/lib/stack.sh) | [stop-stack.sh](scripts/stop-stack.sh) |
| `logs/requests.jsonl` | [exporter.py](ollama-exporter/exporter.py) | Portal `/api/logs` via exporter fetch |

---


## Data flows

### Metrics

1. Exporter increments Prometheus metrics on each `/generate` call.
2. Prometheus scrapes exporter and portal every 5s.
3. Grafana panels query Prometheus (rate, histogram_quantile, etc.).
4. Portal `/metrics` exposes API-key and infra gauges synced from DB + `monitoring/infra.py`.

### Logs

1. Exporter appends `logs/requests.jsonl` and `logs/requests.csv`.
2. Exporter and LiteLLM callback write to `request_logs` in SQLite/PostgreSQL via NSE Portal APIs.
3. NSE Portal **Logs** and **Recent Prompts** tabs read `/api/logs` (not Grafana).

### Usage / billing-style data

1. Virtual API keys defined in `db/seed.sql`.
2. Exporter or LiteLLM callback calls `monitoring.store.record_usage`.
3. NSE portal reads aggregates for **API Keys & Users** tab.

---

## Linux quick start (bash)

**Full guide:** [LINUX.md](LINUX.md) (Podman portable + native Conda).

### Podman (recommended — no host Conda/Ollama/Postgres)

```bash
cd /path/to/llm-monitoring-poc
chmod +x scripts/podman/*.sh

./scripts/podman/build.sh
./scripts/podman/up.sh
./scripts/podman/pull-models.sh
./scripts/podman/status.sh
```

Open **http://localhost:3080** (portal), **http://localhost:4000** (LiteLLM), **http://localhost:3000** (Grafana).

**Another Linux machine (offline):** `./scripts/podman/export-images.sh` on source → copy tarball + repo → `./scripts/podman/import-images.sh` on target. See [LINUX.md](LINUX.md#a2-another-linux-machine-offline--no-host-dependencies).

### Native Conda (local development)

| Software | Purpose |
|----------|---------|
| [Miniconda](https://docs.conda.io/en/latest/miniconda.html) | Python env |
| [Ollama](https://ollama.com/download) | Local LLM |
| `curl`, `tar`, `unzip` | Downloads and health checks |

```bash
cd /path/to/llm-monitoring-poc
chmod +x scripts/*.sh scripts/lib/stack.sh

./scripts/setup.sh
ollama pull tinyllama && ollama pull phi3:mini

./scripts/start-stack.sh
./scripts/start-litellm.sh    # separate terminal
./scripts/status.sh
```

### Stop

```bash
./scripts/podman/down.sh      # Podman
# or
./scripts/stop-stack.sh       # native
```

### API keys and sample traffic

```bash
./scripts/init-db.sh
./scripts/generate-project-traffic.sh
./scripts/generate-bulk-traffic.sh 10    # 10 requests per key

curl -X POST http://localhost:8000/generate \
  -H "X-API-Key: sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","prompt":"Hello"}'

curl "http://localhost:8000/test?model=tinyllama&api_key=sk-tiny-A-1"
```

### LiteLLM (included in Podman; native: start-litellm.sh)

```bash
# Podman: already on :4000 after ./scripts/podman/up.sh
# Native:
./scripts/start-litellm.sh

curl -s -X POST http://localhost:4000/chat/completions \
  -H "Authorization: Bearer sk-tiny-A-1" \
  -H "Content-Type: application/json" \
  -d '{"model":"tinyllama","messages":[{"role":"user","content":"Hi"}]}'
```

### PostgreSQL instead of SQLite

```bash
export DATABASE_URL="postgresql://llm:llm@localhost:5432/llm_monitoring"
export USE_SQLITE=""
./scripts/init-db.sh
./scripts/stop-stack.sh
./scripts/start-stack.sh
```

### Regenerate dashboards

```bash
python3 scripts/build-dashboards.py
python3 scripts/build-api-dashboard.py
./scripts/stop-stack.sh
./scripts/start-stack.sh
```

### Privacy

```bash
export LOG_PROMPT_TEXT=false
./scripts/stop-stack.sh
./scripts/start-stack.sh
```

---

## Linux script ↔ Windows script map

| Linux | Windows |
|-------|---------|
| `./scripts/setup.sh` | `.\scripts\setup.ps1` |
| `./scripts/install-tools.sh` | `.\scripts\install-tools.ps1` |
| `./scripts/start-stack.sh` | `.\scripts\start-stack.ps1` |
| `./scripts/stop-stack.sh` | `.\scripts\stop-stack.ps1` |
| `./scripts/status.sh` | `.\scripts\status.ps1` |
| `./scripts/init-db.sh` | `.\scripts\init-db.ps1` |
| `./scripts/generate-traffic.sh` | `.\scripts\generate-traffic.ps1` |
| `./scripts/generate-project-traffic.sh` | `.\scripts\generate-project-traffic.ps1` |
| `./scripts/generate-bulk-traffic.sh 10` | `.\scripts\generate-bulk-traffic.ps1 -CountPerKey 10` |
| `./scripts/seed-metrics.sh` | `.\scripts\seed-metrics.ps1` |
| `./scripts/start-litellm.sh` | `.\scripts\start-litellm.ps1` |
| `./scripts/podman/build.sh` | `.\scripts\podman\build.ps1` |
| `./scripts/podman/up.sh` | `.\scripts\podman\up.ps1` |
| `./scripts/podman/down.sh` | `.\scripts\podman\down.ps1` |
| `./scripts/podman/status.sh` | `.\scripts\podman\status.ps1` |
| `./scripts/podman/export-images.sh` | `.\scripts\podman\export-images.ps1` |
| `./scripts/sync-grafana-dashboards.sh` | `.\scripts\sync-grafana-dashboards.ps1` |

Shared library: `scripts/lib/stack.sh` (Linux/macOS) mirrors `scripts/lib/stack.ps1` (Windows).

---

## Runtime directories (gitignored)

| Path | Contents |
|------|----------|
| `.tools/` | Downloaded Prometheus, Grafana binaries |
| `.data/` | Prometheus TSDB, Grafana data, SQLite DB |
| `.run/` | `*.pid` files for stack processes |
| `logs/` | `requests.jsonl`, `requests.csv` |

---

## Host metrics on Linux

`monitoring/infra.py` uses **psutil** for CPU/RAM and **nvidia-smi** / **pynvml** for GPU when available (no Windows Performance Counters on Linux). Set `SIMULATE_GPU=true` only for demos without NVIDIA hardware.

---

## Further reading

- [LINUX.md](LINUX.md) — **Linux Podman + native setup**  
- [README.md](README.md) — overview and endpoints  
- [PODMAN.md](PODMAN.md) — container deployment  
- [SETUP.MD](SETUP.MD) — detailed Windows setup  
- [TEST.md](TEST.md) — verification checklist  
- [OBSERVABILITY_REVIEW.md](OBSERVABILITY_REVIEW.md) — production gaps  
- **File graph:** [File integration graph (linked)](#file-integration-graph-linked) above

## Linux commands (quick reference)

```bash
cd /path/to/llm-monitoring-poc
chmod +x scripts/*.sh scripts/lib/stack.sh

conda init bash   # once, then new terminal
./scripts/setup.sh
ollama pull tinyllama
ollama pull phi3:mini

# Conda
conda create -n llm-monitor python=3.11 -y
conda activate llm-monitor
pip install fastapi uvicorn prometheus-client requests psutil

# run these everytime
./scripts/start-stack.sh
./scripts/status.sh
./scripts/generate-traffic.sh
./scripts/generate-project-traffic.sh
./scripts/stop-stack.sh

# Optional LiteLLM on :4000
./scripts/start-litellm.sh
```