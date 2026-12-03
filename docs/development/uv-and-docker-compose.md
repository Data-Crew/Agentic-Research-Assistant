# UV + Docker Compose — development guide

How to work with **UV** (Python on your laptop) and **Docker Compose** (infrastructure
and containerized services) in this repo. They are not alternatives — they complement
each other.

**Related docs:**

- [`../paper-curator-guide.md`](../paper-curator-guide.md) — architecture and Swagger
- [`../domain-extension/guide.md`](../domain-extension/guide.md) — host vs container URLs for `tools/`
- [`dgx-backend.md`](./dgx-backend.md) — generate on the DGX instead of local Ollama
- [`../agentic-rag/langfuse-setup.md`](../agentic-rag/langfuse-setup.md) — Langfuse dual-mode env vars
- [`../airflow-dag/concepts.md`](../airflow-dag/concepts.md) — Airflow env and daily ingest

---

## 1. One-sentence summary

**Docker Compose runs the infrastructure and production-like services locally.**  
**UV manages Python on your host** for development, tests, scripts, and notebooks without
rebuilding containers on every change.

```mermaid
flowchart TB
  subgraph host["Your laptop (host)"]
    uv["uv sync / uv run"]
    pytest["pytest"]
    tools["tools/*.py"]
    notebooks["notebooks/"]
  end

  subgraph docker["Docker Compose (ara-network)"]
    api["api :8000"]
    pg["postgres :5432"]
    os["opensearch :9200"]
    redis["redis :6379"]
    ollama["ollama :11434"]
    airflow["airflow :8080"]
    langfuse["langfuse-web :3001"]
  end

  uv -->|"localhost:5432, :9200, ..."| pg
  uv --> os
  uv --> redis
  api -->|"postgres, opensearch, redis..."| pg
  api --> os
  airflow --> pg
  airflow --> os
```

---

## 2. What each tool is for

### UV — Python on the host

| Role | In this repo |
|---|---|
| Install dependencies from `pyproject.toml` + `uv.lock` | `uv sync` |
| Create `.venv/` with Python 3.12 | automatic |
| Run code with the correct venv | `uv run pytest`, `uv run python tools/...` |
| Does **not** start services | Postgres/OpenSearch still run in Docker |

Project name in `pyproject.toml` is `agentic-research-assistant` — you may see `(agentic-research-assistant)`
in your shell prompt when a venv is active. You do **not** need `source activate`; prefer
`uv run` instead.

**Essential commands:**

```bash
uv sync                    # install deps (prod + dev groups)
uv run pytest tests/ -q    # run tests
uv run python tools/inspect_db.py --summary
uv run jupyter notebook    # concept notebooks under notebooks/
```

### Docker Compose — infrastructure + containerized services

| Role | In this repo |
|---|---|
| Start Postgres, OpenSearch, Redis, Ollama, API, Airflow, Langfuse… | `compose.yml` |
| Internal network `ara-network` with DNS by service name | `postgres`, `redis`, `opensearch` |
| Publish ports to the host | `localhost:8000`, `:5432`, `:9200`, etc. |
| Run the API **inside** a container (deps installed via UV at image build) | `docker compose up --build -d` |

**Main services:**

| Service | Host port | Purpose |
|---|---|---|
| `api` | `8000` | FastAPI + Swagger at `/docs` |
| `postgres` | `5432` | Papers table + Airflow metadata |
| `opensearch` | `9200` | Hybrid search index |
| `opensearch-dashboards` | `5601` | Dev Tools UI |
| `ollama` | `11434` | Local LLM for `/ask` and agentic RAG |
| `redis` | `6379` | Exact-match response cache |
| `airflow` | `8080` | Daily ingestion DAG |
| `langfuse-web` | `3001` | Tracing / feedback UI |

---

## 3. The key distinction: `localhost` vs Docker service names

The same `.env` file is read in two contexts. **Hostnames differ:**

| Variable | Inside a container (`api`, `airflow`) | On the host (`uv run`) |
|---|---|---|
| Postgres | `@postgres:5432` | `@localhost:5432` |
| OpenSearch | `http://opensearch:9200` | `http://localhost:9200` |
| Redis | `redis:6379` | `localhost:6379` |
| Ollama | `http://ollama:11434` | `http://localhost:11434` |
| Langfuse | `http://langfuse-web:3000` (Compose override) | `http://localhost:3001` in `.env` |

**Rule of thumb:**

- From your laptop → **`localhost` + published port**
- From inside Docker → **service name** from `compose.yml`

`compose.yml` overrides several variables for the `api` and `airflow` services so
containers never use `localhost` for peer services:

```yaml
environment:
  - POSTGRES_DATABASE_URL=postgresql+psycopg2://...@postgres:5432/rag_db
  - REDIS__HOST=redis
  - LANGFUSE__HOST=http://langfuse-web:3000
```

`.env.example` defaults (e.g. `REDIS__HOST=redis`) target container networking. When
running scripts or tests on the host, override to `localhost` or pass env vars inline
(see examples below).

---

## 4. When to use UV vs Docker Compose

| Task | Tool | Why |
|---|---|---|
| Start the full stack | `docker compose up -d` | Long-lived services, internal network |
| Try API endpoints in Swagger | Docker → `http://localhost:8000/docs` | API runs in the `api` container |
| Run unit/API tests | `uv run pytest` | Fast iteration; hits exposed ports on `localhost` |
| Operator scripts (`tools/`) | `uv run python tools/...` | Quick edits; override DB/OS URLs to `localhost` |
| Concept notebooks | `uv run jupyter` + Docker up | Jupyter on host, data in containers |
| Ship code or `.env` changes to the containerized API | `make api` | Container has its own copy of `src/`; `.env` is read on create |
| Edit Airflow DAGs | Edit `airflow/dags/` + restart | DAG folder is volume-mounted |
| Add a Python dependency | `uv add ...` + `uv sync` + rebuild image | Host and Docker share `pyproject.toml` |

**Short version:**

- **UV** → development, tests, scripts, notebooks (Python on your machine)
- **Docker Compose** → services that should stay up and the API “as in production”

---

## 5. Typical workflows

### First-time / session startup

```bash
cp .env.example .env          # set Jina, Langfuse keys, etc.
uv sync                       # Python deps on host
docker compose up --build -d  # full stack
curl http://localhost:8000/api/v1/health
```

### Day-to-day development

```bash
# Keep infra running in Docker
docker compose ps

# Tests and scripts on the host
uv run pytest tests/ -q --ignore=tests/integration

# You changed src/ or .env and want the containerized API to pick it up
make api   # docker compose up -d --build --force-recreate api, then prints /health
```

### Infra only (run API manually on the host — optional)

Less common day to day; useful for `--reload` during API hacking:

```bash
docker compose up -d postgres opensearch redis ollama

POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
REDIS__HOST=localhost \
OLLAMA_HOST=http://localhost:11434 \
uv run uvicorn src.main:app --reload --port 8000
```

The default path is **API in Docker**, **tools/tests with UV**.

---

## 6. Concrete examples from this repo

### A) Health check (browser or curl)

```bash
curl http://localhost:8000/api/v1/health
# Swagger: http://localhost:8000/docs
```

### B) Hybrid search (API in Docker)

```bash
curl -s -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{"query": "knowledge graph", "size": 5, "domains": ["knowledge-graphs"]}'
```

### C) Inspect Postgres (UV on host)

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
uv run python tools/inspect_db.py --summary --list
```

### D) Domain extension dry-run (UV on host, OpenSearch in Docker)

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/extend_domain.py --playbook knowledge-graphs --dry-run
```

### E) Verify Langfuse credentials (UV on host)

```bash
uv run python tools/check_langfuse.py
# .env: LANGFUSE__HOST=http://localhost:3001
```

### F) Airflow (Docker only)

```bash
docker compose up -d airflow
# UI: http://localhost:8080 — default login admin / admin (see airflow-dag/debugging.md)
```

### G) Full test suite (UV; optional Docker for integration)

```bash
docker compose up -d postgres opensearch redis   # minimum for tests that hit real OpenSearch
uv run pytest tests/ -q --ignore=tests/integration
```

---

## 7. How UV appears inside Docker

The API image is built with UV as well (`Dockerfile`):

```dockerfile
FROM ghcr.io/astral-sh/uv:python3.12-bookworm AS base
RUN uv sync --frozen --no-dev
```

| | Host (`uv sync`) | Docker image (`uv sync --no-dev`) |
|---|---|---|
| Lock file | `uv.lock` | same |
| Dev deps (pytest, ruff…) | yes | no |
| Application code | live on disk | copied at build time |

After changing `pyproject.toml` or `uv.lock`:

```bash
uv sync
docker compose build api
docker compose up -d api
```

---

## 8. Common pitfalls

| Symptom | Cause | Fix |
|---|---|---|
| `redis:6379` name resolution from pytest / `uv run` | `.env` uses Docker hostname on the host | `REDIS__HOST=localhost` or rely on test mocks |
| Langfuse traces empty from containerized API | API using `localhost:3001` inside Docker | Compose sets `LANGFUSE__HOST=http://langfuse-web:3000` |
| `tools/` cannot connect to Postgres | URL contains `@postgres:` from host | Use `@localhost:5432` in the command |
| API changes not visible | Stale container image | `make api` |
| Airflow missing new playbooks | Scheduler cache / stale mount | `docker compose restart airflow` |
| Prompt shows `(agentic-research-assistant)` | Project name in `pyproject.toml` | Normal; `uv run` works without manual activate |

---

## 9. Cheat sheet

```text
Need Postgres / OpenSearch / Redis running?
  → docker compose up -d

Need to run Python (tests, tools, notebook)?
  → uv run ...

Need to exercise HTTP endpoints?
  → http://localhost:8000/docs  (API in Docker)

Script runs on laptop or in a container?
  Laptop     → localhost in connection URLs
  Container  → service name (postgres, redis, opensearch, …)

Changed pyproject.toml?
  → uv sync && docker compose build api
```

---

## 10. Decision flow

```mermaid
flowchart TD
  start([What do you want to do?])
  start --> q1{Need long-running services?}
  q1 -->|Yes| dc[docker compose up -d]
  q1 -->|No| q2{Running Python code?}
  q2 -->|Yes| uv[uv run ...]
  q2 -->|No| q3{HTTP / Swagger?}
  q3 -->|Yes| swagger[localhost:8000/docs]
  dc --> q4{Python on host?}
  q4 -->|Yes| override[Override URLs to localhost]
  override --> uv
```
