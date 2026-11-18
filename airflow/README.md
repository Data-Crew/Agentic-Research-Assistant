# Airflow configuration

This directory holds the Apache Airflow container setup and the ingestion
DAGs for the Agentic Research Assistant.

DAGs present under `dags/`:

| DAG id | File | Schedule | Purpose |
|---|---|---|---|
| `arxiv_paper_ingestion` | `dags/arxiv_paper_ingestion.py` | `0 6 * * 1-5` | arXiv fetch → Docling parse → Postgres → chunk → Jina embed → `arxiv-papers-chunks` |
| `family_directory_ingestion` | `dags/family_directory_ingestion.py` | `0 7 * * 1,4` | Walk `data/ingest_pdfs/<profile>/<domain>/`, ingest new/revised files (sha256 change detection) |
| `hello_world_week1` | `dags/hello_world_dag.py` | none (manual) | Health-check scaffold: prints connectivity status |

Task wiring lives in `dags/arxiv_ingestion/` (`setup`, `fetching`, `indexing`,
`reporting`, `common`) and `dags/family_ingestion/`.

## Docs

- The two DAGs and how to ingest one local file without waiting for the
  schedule: [`../docs/airflow-dag/README.md`](../docs/airflow-dag/README.md)
- Pipeline explained task-by-task, schedules, niche playbooks, family
  directories, change detection: [`../docs/airflow-dag/concepts.md`](../docs/airflow-dag/concepts.md)
- Logs, clears, retries, password reset: [`../docs/airflow-dag/debugging.md`](../docs/airflow-dag/debugging.md)
- Local PDF ingestion layout: [`../docs/ingestion/local-source.md`](../docs/ingestion/local-source.md)

## Quick reference

- UI: http://localhost:8080 — credentials and reset:
  [`../docs/airflow-dag/debugging.md`](../docs/airflow-dag/debugging.md)
- Container runs as the `airflow` user with `dags/`, `plugins/`, `../src`,
  `../agentic-playbooks`, `../data/ingest_pdfs` (read-only) and `../config`
  (read-only) mounted — see `compose.yml`.
- Env vars the DAGs read (`ARXIV__*`, `PDF_PARSER__*`, `CHUNKING__*`,
  `JINA_API_KEY`, …) come from the repo `.env` via Compose.
