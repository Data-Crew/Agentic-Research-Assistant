# Agentic Research Assistant — Architecture & Usage Guide

Entry-point documentation for understanding and operating this RAG system.
Start here, then jump to themed folders under [`docs/`](./README.md) (hybrid search,
linear RAG, agentic RAG, Airflow, domain extension).

## 1. What this project is

A production-style **paper curator**:

1. Ingests academic papers (mainly arXiv)
2. Stores metadata + parsed PDF text in **PostgreSQL**
3. Chunks + embeds content into **OpenSearch** (hybrid BM25 + vectors)
4. Serves search and RAG answers via **FastAPI**
5. Optionally exposes Gradio / Telegram and traces with Langfuse

Default daily ingestion always includes the generic `cs.AI` stream (`cs-ai` tag).
By default it also pulls configured niche playbooks (`synthetic-population`,
`knowledge-graphs`). Turn those niches on/off via
`ARXIV__DAILY_DOMAIN_PLAYBOOKS` — see
[`airflow-dag/concepts.md`](./airflow-dag/concepts.md) § Turn extended domains on / off.
You can also expand niches on demand with **domain playbooks**
([`domain-extension/guide.md`](./domain-extension/guide.md)).

Local PDFs enter through **profile families**: `scientific` (arXiv + local PDFs)
and `operational` (manuals, forms, instructions such as IRS Pub 596). FAA is
another domain inside `operational`, not a third family. See
[`ingestion/`](./ingestion/) for family definitions and the `tools/ingest_local.py` CLI.

## 2. Main directories

| Path | Role |
|---|---|
| `src/` | Application code (API, services, schemas, DB models) |
| `src/main.py` | FastAPI app + lifespan (wires clients into `app.state`) |
| `src/routers/` | HTTP endpoints (`health`, `hybrid-search`, `ask`, `stream`, agentic) |
| `src/services/` | Business logic (arXiv, PDF parser, OpenSearch, embeddings, RAG, cache…) |
| `src/schemas/` | Pydantic request/response contracts (also drive Swagger) |
| `airflow/dags/` | Orchestrated daily ingestion DAG |
| `agentic-playbooks/` | Prompts + assets (e.g. `domain-extension/` for bibliography) |
| `tools/` | Operator CLIs (`extend_domain`, `inspect_db`) |
| `docs/` | Operator docs — see [`README.md`](./README.md) for themed folders |
| `compose.yml` | Docker Compose orchestration of all services |
| `notebooks/` | Concept notebooks (see [`../notebooks/README.md`](../notebooks/README.md)) |

## 3. Infrastructure (Docker Compose)

`compose.yml` runs a local stack on `ara-network`. Typical services:

| Service | Port (host) | Purpose |
|---|---|---|
| `api` | `8000` | FastAPI RAG API + Swagger at `/docs` |
| `postgres` | `5432` | Papers table + Airflow metadata DB |
| `opensearch` | `9200` | Hybrid search index `arxiv-papers-chunks` |
| `opensearch-dashboards` | `5601` | Dev Tools UI for raw queries |
| `ollama` | `11434` | Local LLM for `/ask` and agentic RAG |
| `redis` | `6379` | Exact-match response cache |
| `airflow` | `8080` | DAG UI for daily ingestion |
| `langfuse-web` | `3001` | Tracing / feedback UI — setup: [`agentic-rag/langfuse-setup.md`](./agentic-rag/langfuse-setup.md) |

Start / check:

```bash
docker compose up --build -d
docker compose ps
curl http://localhost:8000/api/v1/health
```

**Host vs container networking:** inside containers use Docker DNS
(`postgres`, `opensearch`). From your laptop with `uv run`, use `localhost`.
Full guide: [`development/uv-and-docker-compose.md`](./development/uv-and-docker-compose.md).
Domain tools: [`domain-extension/guide.md`](./domain-extension/guide.md).

```mermaid
flowchart LR
  arxiv[arXiv API] --> airflow[Airflow DAG]
  airflow --> pg[(PostgreSQL)]
  airflow --> os[(OpenSearch)]
  pg --> indexTask[index_papers_hybrid]
  indexTask --> os
  api[FastAPI :8000] --> pg
  api --> os
  api --> ollama[Ollama]
  api --> redis[(Redis)]
  api --> jina[Jina Embeddings]
  dash[Dashboards :5601] --> os
```

## 4. Data flow

### Daily path (Airflow `arxiv_paper_ingestion`)

```text
setup_environment
  → fetch_daily_papers      # arXiv → PDF parse → Postgres
  → index_papers_hybrid     # Postgres → chunks + embeddings → OpenSearch
  → generate_daily_report
  → cleanup_temp_files
```

Schedule: weekdays 06:00 UTC (see `airflow/dags/arxiv_paper_ingestion.py`).
Default query: `cat:cs.AI` unless `ARXIV__SEARCH_QUERY` overrides it.

### Domain backfill path (on demand)

```text
agentic-playbooks/domain-extension/PROMPT.md  → draft domains/<id>.yaml
  → tools/extend_domain.py
  → same Postgres + OpenSearch targets
```

## 5. FastAPI Swagger UI

Open: [http://localhost:8000/docs](http://localhost:8000/docs)

This is **interactive API documentation** (OpenAPI), not a product UI.

How to use any endpoint:

1. Expand the operation
2. Click **Try it out**
3. Edit JSON body if needed
4. Click **Execute**
5. Read status code + response body

`Schemas` at the bottom are the Pydantic contracts in `src/schemas/api/`.

### Endpoints overview

#### `GET /api/v1/health` — Health

Connectivity probe for API + dependencies (Postgres, OpenSearch, Ollama).

No body. Expect `status: ok` and per-service `healthy` when the stack is up.

#### `POST /api/v1/hybrid-search/` — Hybrid search

Retrieve chunks only (no LLM answer). Concepts:
[`hybrid-search/concepts.md`](./hybrid-search/concepts.md). Example queries by niche:
[`hybrid-search/example-queries.md`](./hybrid-search/example-queries.md).

```json
{
  "query": "transformer attention mechanism",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "categories": ["cs.AI", "cs.LG"],
  "domains": ["cs-ai"]
}
```

| Field | Meaning |
|---|---|
| `query` | Free-text search |
| `size` | Max hits |
| `use_hybrid` | BM25 + vector (needs Jina); `false` = BM25 only |
| `categories` | Optional arXiv category filter on indexed docs |
| `domains` | Optional corpus niche filter — playbook ids written at ingest (e.g. `cs-ai` for daily Airflow, `synthetic-population`, `knowledge-graphs`). Omit to search the entire mixed index. See [`domain-extension/guide.md`](./domain-extension/guide.md) § Isolate search by domain |
| `latest_papers` | Sort by date instead of relevance |

Inspect `hits[].title`, `chunk_text`, `score`, `highlights`, `search_mode`.

After a domain backfill, pass `"domains": ["<playbook-id>"]` and use niche terms
(e.g. IPU / synthetic population, R-GCN / link prediction) instead of generic ML queries.

#### RAG answer — `POST /api/v1/ask` and `POST /api/v1/stream`

Search + generate an answer with Ollama (linear RAG — no LangGraph).
Concepts: [`linear-rag/concepts.md`](./linear-rag/concepts.md).  
Example questions by niche: [`linear-rag/example-queries.md`](./linear-rag/example-queries.md).

Both endpoints run the **same RAG pipeline**; only the **response transport** differs:

1. Same request body (`AskRequest`): `query`, `top_k`, `use_hybrid`, `model`, `categories`, `domains`.
2. Retrieve chunks from OpenSearch (hybrid or BM25) via `_prepare_chunks_and_sources`.
3. Build a prompt from those chunks and call **Ollama** to generate the answer.
4. Optional **Redis** exact-match cache (same question + parameters → cached answer).
5. **Langfuse** tracing for embedding, search, prompt, and generation spans.

```json
{
  "query": "What are transformers in machine learning?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "categories": ["cs.AI", "cs.LG"],
  "domains": ["cs-ai"]
}
```

| Field | Meaning |
|---|---|
| `query` | User question |
| `top_k` | Chunks retrieved before generation |
| `use_hybrid` | BM25 + vector retrieval; `false` = BM25 only |
| `model` | Ollama model id |
| `categories` | Optional arXiv category filter (same as hybrid-search) |
| `domains` | Optional corpus niche filter (playbook ids); same semantics as hybrid-search |

**Tip:** validate retrieval first with [`hybrid-search/example-queries.md`](./hybrid-search/example-queries.md)
(`POST /api/v1/hybrid-search/`) using the same `query` + `domains`, then promote to `/ask` or `/stream`.

##### `POST /api/v1/ask` — full JSON response

Waits for Ollama to finish, then returns one JSON object:

```json
{
  "query": "...",
  "answer": "full text",
  "sources": ["https://arxiv.org/pdf/..."],
  "chunks_used": 3,
  "search_mode": "hybrid"
}
```

Best for **Swagger**, `curl`, and scripts. May return a cached answer on exact repeated requests.

##### `POST /api/v1/stream` — token streaming

Same body as `/ask`, but the response is **`text/plain`** in SSE-style lines (`data: {...}\n\n`):

1. Metadata first: `sources`, `chunks_used`, `search_mode`
2. Many events: `{"chunk": "partial text"}`
3. Final event: `{"answer": "full text", "done": true}`

Best for **chat UIs** (e.g. Gradio) where the answer should appear word-by-word.
Awkward in Swagger — prefer `/ask` there.

| | `/ask` | `/stream` |
|---|---|---|
| Response format | Single JSON | Streamed `data:` lines |
| UX | Wait, read all at once | See text as it generates |
| Typical client | Swagger, API integrations | Gradio / frontend chat |

#### `POST /api/v1/ask-agentic` — Agentic RAG

Same request body as `/ask` (`AskRequest`: `query`, `top_k`, `use_hybrid`, `model`,
`categories`, `domains`). `domains` is honored in retrieval the same way as `/ask`
(OpenSearch `search_unified` filter).

LangGraph-style agent: decide retrieval → grade docs → rewrite query if needed →
answer. Response includes `reasoning_steps`, `retrieval_attempts`, optional
`rewritten_query`, and optional `trace_id` (for feedback). `chunks_used` is the
number of chunks actually retrieved, not blindly `top_k`.

Concepts (LangGraph + Langfuse): [`agentic-rag/concepts.md`](./agentic-rag/concepts.md).  
Langfuse setup (login, API keys, `trace_id`): [`agentic-rag/langfuse-setup.md`](./agentic-rag/langfuse-setup.md).  
Paste-ready JSON and A/B workflow: [`agentic-rag/example-queries.md`](./agentic-rag/example-queries.md).  
Full pipeline + feedback: [`agentic-rag/feedback-example-queries.md`](./agentic-rag/feedback-example-queries.md).

#### `POST /api/v1/feedback` — Feedback

Send `trace_id` + score (+ optional comment) to Langfuse after an agentic answer.
Requires Langfuse configured — see [`agentic-rag/langfuse-setup.md`](./agentic-rag/langfuse-setup.md).
Does not re-run search or Ollama — labels a prior agentic run only.
Concepts: [`agentic-rag/concepts.md`](./agentic-rag/concepts.md) § Feedback.  
Setup: [`agentic-rag/langfuse-setup.md`](./agentic-rag/langfuse-setup.md).  
Walkthrough: [`agentic-rag/feedback-example-queries.md`](./agentic-rag/feedback-example-queries.md).

```json
{
  "trace_id": "from-ask-agentic-response",
  "score": 1,
  "comment": "Helpful and grounded"
}
```

## 6. OpenSearch Dashboards

UI: [http://localhost:5601/app/dev_tools#/console](http://localhost:5601/app/dev_tools#/console)

Use this when you want to inspect the index **without** going through FastAPI.
Full recipe book: [`hybrid-search/opensearch-queries.md`](./hybrid-search/opensearch-queries.md).

Quick checks:

```
GET /arxiv-papers-chunks/_count
GET /_cat/indices/arxiv-papers-chunks?v
```

## 7. Airflow

UI: [http://localhost:8080](http://localhost:8080) — sign in **`admin` / `admin`**
(password reset after restart: [`airflow-dag/debugging.md`](./airflow-dag/debugging.md#8-reset-airflow-ui-password)).

Main DAG: `arxiv_paper_ingestion`.

Pipeline explained (task-by-task): [`airflow-dag/concepts.md`](./airflow-dag/concepts.md).  
Ops / debugging: [`airflow-dag/debugging.md`](./airflow-dag/debugging.md).

Optional trigger config:

```json
{
  "target_date": "20251024",
  "domain_playbooks": ["knowledge-graphs"]
}
```

`search_query` still overrides only the **cs-ai** stream. Omit `domain_playbooks`
to use `ARXIV__DAILY_DOMAIN_PLAYBOOKS` (default: both niches). Use `[]` or
`"none"` to run cs-ai only for that trigger.

**How to turn extended domains on/off (env vs one-off conf):**
[`airflow-dag/concepts.md`](./airflow-dag/concepts.md) § Turn extended domains on / off.

## 8. Expanding the knowledge domain

If hybrid search returns irrelevant hits for your niche, the index likely lacks
that literature — not a Swagger bug.

1. Follow `domain-extension/PROMPT.md` against `specs/domain-extension/SPEC.md`
   (or edit a YAML); optional: `skills/domain-extension-loop` / council
2. Dry-run + ingest with `tools/extend_domain.py`
3. Inspect Postgres with interactive `psql` (or `tools/inspect_db.py`)
4. Re-test `/hybrid-search` and `/ask` with `"domains": ["<playbook-id>"]`

Details (invocation + inspect examples): [`domain-extension/guide.md`](./domain-extension/guide.md).

## 9. Suggested first-run order in the UI

1. `GET /api/v1/health` — stack healthy?
2. `POST /hybrid-search` — retrieval quality on a topic you know is indexed
3. `POST /ask` — end-to-end RAG
4. OpenSearch Dev Tools — inspect raw chunks
5. Airflow — understand how new papers arrive daily
6. Domain backfill — grow the corpus for your project

## 10. Inspect Postgres (interactive SQL)

```bash
# Real SQL shell (list tables with \dt — not SHOW TABLES)
docker exec -it ara-postgres psql -U rag_user -d rag_db
```

Inside `psql`: `\dt`, `\d papers`, then normal SQL. Full examples in
[`domain-extension/guide.md`](./domain-extension/guide.md).

Optional helper (not a SQL shell):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
uv run python tools/inspect_db.py --summary --list
```

## 11. Related docs

Index: [`README.md`](./README.md).

| Doc | When to use it |
|---|---|
| [`hybrid-search/concepts.md`](./hybrid-search/concepts.md) | How BM25 + vectors + RRF work in this stack |
| [`hybrid-search/example-queries.md`](./hybrid-search/example-queries.md) | Example `/hybrid-search/` queries by domain |
| [`hybrid-search/opensearch-queries.md`](./hybrid-search/opensearch-queries.md) | Raw OpenSearch console queries |
| [`linear-rag/concepts.md`](./linear-rag/concepts.md) | Simple `/ask` + `/stream` pipeline |
| [`linear-rag/example-queries.md`](./linear-rag/example-queries.md) | Example `/ask` questions by domain |
| [`agentic-rag/concepts.md`](./agentic-rag/concepts.md) | LangGraph agent, Langfuse, feedback |
| [`agentic-rag/langfuse-setup.md`](./agentic-rag/langfuse-setup.md) | Langfuse login, API keys, verify `trace_id` |
| [`agentic-rag/example-queries.md`](./agentic-rag/example-queries.md) | Agentic RAG + A/B vs `/ask` |
| [`agentic-rag/feedback-example-queries.md`](./agentic-rag/feedback-example-queries.md) | hybrid-search → ask → agentic → feedback |
| [`airflow-dag/concepts.md`](./airflow-dag/concepts.md) | Daily DAG explained (task-by-task) |
| [`airflow-dag/debugging.md`](./airflow-dag/debugging.md) | DAG logs, clears, retries |
| [`domain-extension/guide.md`](./domain-extension/guide.md) | Expand bibliography into a custom niche + DB CLI |
| `README.md` (repo root) | Operator quickstart, service map, course archive |
