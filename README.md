# ARA — Agentic Research Assistant

An agentic research assistant over a mixed corpus — arXiv papers plus locally
ingested documents. Hybrid search (BM25 + Jina vectors, RRF), a linear RAG path
(`POST /api/v1/ask`, `/stream`), and an agentic LangGraph path
(`POST /api/v1/ask-agentic`).

The full manual is [`docs/README.md`](docs/README.md). This page is the
startup guide — everything else lives behind it.

## Prerequisites

- Docker Desktop (with Docker Compose)
- Python 3.12 (see `pyproject.toml`) and [`uv`](https://docs.astral.sh/uv/getting-started/installation/)
- 8 GB+ RAM, 20 GB+ free disk
- A `.env` with `JINA_API_KEY` and `LANGFUSE__*` (copy from `.env.example`)

## Start

```bash
cp .env.example .env   # then fill in JINA_API_KEY and LANGFUSE__* keys
uv sync
make start             # docker compose up --build -d
make health

# pull the default generation model into the Ollama container
# (OLLAMA_MODEL=llama3.2:1b in .env.example):
docker exec ara-ollama ollama pull llama3.2:1b
```

Day-to-day: `make status`, `make logs`, `make stop`, `make help` (full target
list). Direct equivalents: `docker compose ps`, `docker compose logs`,
`docker compose down`.

Some example queries use `llama3.2:3b` instead of the default — see
[`docs/ingestion/example-queries.md`](docs/ingestion/example-queries.md);
pull it the same way (`docker exec ara-ollama ollama pull llama3.2:3b`).

Verify the API directly:

```bash
curl http://localhost:8000/api/v1/health
```

## Services

`docker compose up -d` brings up the daily stack:

| Container | Service | Port | Open |
|---|---|---|---|
| `ara-api` | FastAPI — REST + Swagger | 8000 | http://localhost:8000/docs |
| `ara-postgres` | PostgreSQL — paper metadata + parsed text (`rag_db`) | 5432 | `rag_user` / `rag_password` |
| `ara-opensearch` | OpenSearch 2.19 — hybrid index | 9200 | — (port 9600 is the performance analyzer, not a work URL) |
| `ara-dashboards` | OpenSearch Dashboards — Dev Tools | 5601 | http://localhost:5601 |
| `ara-airflow` | Airflow — ingestion DAGs | 8080 | http://localhost:8080 |
| `ara-ollama` | Ollama — default local generation | 11434 | — |
| `ara-redis` | Redis — RAG response cache | 6379 | — (no UI) |
| `ara-langfuse-web` | Langfuse — traces | 3001 | http://localhost:3001 |

The Langfuse stack also runs supporting containers you never operate day to
day: `ara-langfuse-postgres` (host port 5433), `ara-langfuse-redis` (6380),
`ara-langfuse-minio` (API 9090, console 9091), `ara-clickhouse` (internal only,
no host port), and `ara-langfuse-worker` (publishes host port 3030).

Three things that are **not** in that table:

- **DGX** is not a container — it is an optional remote generation backend,
  configured with `DGX__*` variables in `.env`. Embeddings always stay on Jina.
  Details: [`docs/development/dgx-backend.md`](docs/development/dgx-backend.md).
- **`ara-ingest`** does not start with `docker compose up -d`; it belongs to
  the `ingest` Compose profile. See
  [`docs/ingestion/local-source.md`](docs/ingestion/local-source.md).
- **Gradio** is not a container either. `src/gradio_app.py` is a browser demo
  of the agentic endpoint (`POST /api/v1/ask-agentic/stream`, the answer
  appears as it is written) over the mixed index — domain checkboxes plus
  extra tags, an Ollama/DGX backend selector, model/top_k/hybrid overrides, and
  grouped citations. Launch it with:

  ```bash
  uv run python gradio_launcher.py
  ```

  → http://127.0.0.1:7861 (localhost only). Usage:
  [`docs/gradio-demo.md`](docs/gradio-demo.md).

## Keep these open

- **Swagger** — http://localhost:8000/docs is where an endpoint is tried. Do not
  use a notebook to call an endpoint.
- **Example queries** —
  [`docs/ingestion/example-queries.md`](docs/ingestion/example-queries.md) is
  the catalogue for `POST /api/v1/ask-agentic` by corpus family and domain tag
  (curl plus the JSON body to paste into Swagger **Try it out**). Sibling
  catalogues:
  [`docs/hybrid-search/example-queries.md`](docs/hybrid-search/example-queries.md),
  [`docs/linear-rag/example-queries.md`](docs/linear-rag/example-queries.md),
  [`docs/agentic-rag/example-queries.md`](docs/agentic-rag/example-queries.md).
  The file is the catalogue; Swagger is the runner.
- **Airflow** — how the two ingestion DAGs run, and how to ingest one local
  file without waiting for Monday/Thursday:
  [`docs/airflow-dag/README.md`](docs/airflow-dag/README.md).
  http://localhost:8080 lists the DAGs present under `airflow/dags/`:
  - `arxiv_paper_ingestion` (`airflow/dags/arxiv_paper_ingestion.py`,
    schedule `0 6 * * 1-5`) — fetches arXiv papers, parses PDFs with Docling,
    stores them in Postgres, chunks, embeds with Jina, indexes
    `arxiv-papers-chunks`.
  - `family_directory_ingestion`
    (`airflow/dags/family_directory_ingestion.py`, schedule `0 7 * * 1,4`) —
    walks `data/ingest_pdfs/<profile>/<domain>/` and ingests new or revised
    local files (sha256 change detection). To ingest one file now, see
    [`docs/airflow-dag/README.md`](docs/airflow-dag/README.md). Change detection:
    [`docs/airflow-dag/concepts.md`](docs/airflow-dag/concepts.md) §7. Layout and
    CLI flags: [`docs/ingestion/local-source.md`](docs/ingestion/local-source.md).
  - `hello_world_week1` (`airflow/dags/hello_world_dag.py`, unscheduled) — a
    manual-trigger health check that prints connectivity status.

  Task-level behavior:
  [`docs/airflow-dag/concepts.md`](docs/airflow-dag/concepts.md). Watching a
  run, triggering manually, and resetting the UI password:
  [`docs/airflow-dag/debugging.md`](docs/airflow-dag/debugging.md).
- **OpenSearch Dashboards Dev Tools** —
  http://localhost:5601/app/dev_tools#/console against the
  `arxiv-papers-chunks` index. Query recipes:
  [`docs/hybrid-search/opensearch-queries.md`](docs/hybrid-search/opensearch-queries.md);
  concepts (BM25, chunks, Jina vectors, RRF):
  [`docs/hybrid-search/concepts.md`](docs/hybrid-search/concepts.md).

## Jina

Embeddings only. The key is `JINA_API_KEY` in `.env`, managed at
<https://jina.ai>. The embedder is Jina v3 (`jina-embeddings-v3`, 1024 dims —
decision D-002 in [`docs/development/decision-log.md`](docs/development/decision-log.md)).
DGX is never used for embeddings; it is a generation backend only
([`docs/development/dgx-backend.md`](docs/development/dgx-backend.md)).

## Postgres quick checks

From the host (these are for the reader — run them when you need them):

```bash
docker exec -it ara-postgres psql -U rag_user -d rag_db
```

Inside `psql`, against `public.papers` (columns from
[`src/models/paper.py`](src/models/paper.py)):

```sql
-- How many papers are stored, and from which source?
SELECT count(*) FROM papers;
SELECT source, count(*) FROM papers GROUP BY source;

-- Ten most recently added papers
SELECT arxiv_id, title, pdf_processed, source
FROM papers ORDER BY created_at DESC LIMIT 10;

-- Papers tagged with a corpus domain (domains is a JSON list)
SELECT arxiv_id, title, domains
FROM papers
WHERE domains::jsonb @> '["synthetic-population"]'::jsonb;
```

Chunks are **not** in Postgres — they live in OpenSearch
(`arxiv-papers-chunks`). Postgres holds the paper rows: metadata, `raw_text`,
`sections`, `domains`, `content_hash`, `source_path`.

## Notebooks

Three short concept notebooks live under `notebooks/` — they demonstrate shapes
the API hides, not endpoint tours. Index and rules:
[`notebooks/README.md`](notebooks/README.md).

## Troubleshooting

- Services slow to come up: give Docker 2–3 minutes, then `docker compose logs`.
- Port conflicts: stop whatever holds 8000, 8080, 5432, 9200, 3001.
- Airflow UI login and password reset:
  [`docs/airflow-dag/debugging.md`](docs/airflow-dag/debugging.md).
- API image is stale after code changes (missing `services.dgx` in
  `/api/v1/health`, `llm_backend` ignored): `make api`.

## Course archive

The repo started as a week-by-week course; the narrative posts are kept here
for reference. The docs above are the maintained source of truth.

| Week | Blog post |
|---|---|
| 0 | [The original Mother of AI project](https://jamwithai.substack.com/p/the-mother-of-ai-project) |
| 1 | [The Infrastructure That Powers RAG Systems](https://jamwithai.substack.com/p/the-infrastructure-that-powers-rag) |
| 2 | [Building Data Ingestion Pipelines for RAG](https://jamwithai.substack.com/p/bringing-your-rag-system-to-life) |
| 3 | [The Search Foundation Every RAG System Needs](https://jamwithai.substack.com/p/the-search-foundation-every-rag-system) |
| 4 | [The Chunking Strategy That Makes Hybrid Search Work](https://jamwithai.substack.com/p/chunking-strategies-and-hybrid-rag) |
| 5 | [The Complete RAG System](https://jamwithai.substack.com/p/the-complete-rag-system) |
| 6 | [Production-ready RAG: Monitoring & Caching](https://jamwithai.substack.com/p/production-ready-rag-monitoring-and) |
| 7 | [Agentic RAG with LangGraph and Telegram](https://jamwithai.substack.com/p/agentic-rag-with-langgraph-and-telegram) |

Architecture diagrams from the course are still under `static/`.

## License

MIT — see [LICENSE](LICENSE). Built by
[Shirin Khosravi Jam](https://www.linkedin.com/in/shirin-khosravi-jam/) and
[Shantanu Ladhwe](https://www.linkedin.com/in/shantanuladhwe/).
