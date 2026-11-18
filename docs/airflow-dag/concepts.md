# Airflow ingestion pipelines

Explanatory guide to the **ingestion DAGs** — what each task does and how they
feed hybrid search / RAG.

The short map (both schedules, and how to ingest one local file without
waiting) is [`README.md`](./README.md).
**Ops & troubleshooting** (logs, clears, retries, Docker tips) live in
[`debugging.md`](./debugging.md).  
**How the OpenSearch index is queried** → [`concepts.md`](../hybrid-search/concepts.md).

UI: [http://localhost:8080](http://localhost:8080) · login **`admin` / `admin`** (password reset: [`debugging.md`](./debugging.md#8-reset-airflow-ui-password))

There are **two ingestion DAGs**, one Postgres and one OpenSearch index —
plus an unscheduled health-check DAG:

| DAG id | Watches | Schedule |
|---|---|---|
| `arxiv_paper_ingestion` | arXiv (`cs-ai` + niche playbooks) | `0 6 * * 1-5` — Mon–Fri 06:00 UTC |
| `family_directory_ingestion` | `data/ingest_pdfs/<profile>/<domain>/` local files | `0 7 * * 1,4` — Mon & Thu 07:00 UTC |
| `hello_world_week1` | nothing — manual trigger only | `schedule=None` |

`hello_world_week1` (`airflow/dags/hello_world_dag.py`) is a leftover
week-1 scaffold: two tasks that print a greeting and probe API + Postgres
connectivity. It never runs on a schedule and ingests nothing.

Sections 1–6 describe the arXiv DAG; section 7 describes the family
directory DAG.

---

## 1. What this DAG does

On a schedule, Airflow:

1. Ensures Postgres + OpenSearch (hybrid index + RRF pipeline) are ready  
2. Fetches arXiv papers for a target day in **one or more streams**, parses PDFs,
   stores rows in Postgres:
   - always: default daily query (`cs.AI` / `ARXIV__SEARCH_QUERY`) tagged **`cs-ai`**
   - optionally: each configured niche playbook (default
     `synthetic-population`, `knowledge-graphs`) as a **separate** query + tag  
3. Chunks text, embeds with Jina, indexes into **`arxiv-papers-chunks`**  
4. Writes a short report and cleans old temp PDFs  

That index is what FastAPI hybrid-search / ask / ask-agentic query at runtime.

---

## 2. Layout

```text
airflow/dags/
├── arxiv_paper_ingestion.py          ← DAG definition + task wiring
└── arxiv_ingestion/
    ├── setup.py                      ← setup_environment
    ├── fetching.py                   ← fetch_daily_papers
    ├── indexing.py                   ← index_papers_hybrid (+ verify helper)
    ├── reporting.py                  ← generate_daily_report
    └── common.py                     ← shared cached service helpers
```

| Module | Role |
|---|---|
| `arxiv_paper_ingestion.py` | Schedule, retries, `PythonOperator` / `BashOperator` graph |
| `setup.py` | Connectivity checks; `setup_indices` for hybrid + RRF |
| `fetching.py` | arXiv → PDF parse → Postgres; cs-ai stream + optional niche playbooks |
| `indexing.py` | Postgres papers → chunk → embed → OpenSearch |
| `reporting.py` | Aggregate run stats into a daily report |
| `common.py` | Factory helpers shared across tasks |

---

## 3. Schedule and configuration

| Setting | Value (from DAG) |
|---|---|
| DAG id | `arxiv_paper_ingestion` |
| Schedule | `0 6 * * 1-5` — Mon–Fri **06:00 UTC** |
| `max_active_runs` | `1` |
| Retries | `2` × 30 minutes |
| Catchup | `false` |

Optional **Trigger DAG** conf (JSON):

| Key | Effect |
|---|---|
| `target_date` | `YYYYMMDD` override (default: day before execution date) |
| `search_query` | Override arXiv query for the **cs-ai** stream only |
| `domain_playbooks` | Override niche list for this run (`["knowledge-graphs"]`, `[]`, or `"none"` to disable niches) |

Default query / category comes from `ARXIV__*` settings (typically `cs.AI`).

### Niche playbooks on the daily run

| Setting | Meaning |
|---|---|
| `ARXIV__DAILY_DOMAIN_PLAYBOOKS` | Comma-separated playbook ids (default `synthetic-population,knowledge-graphs,graph-traversal`) |
| Empty `ARXIV__DAILY_DOMAIN_PLAYBOOKS=` | Daily runs **cs-ai only** (niches off) |

Each niche is a **separate** arXiv query tagged with that playbook id (not OR-merged
into cs.AI), so `domains` filters stay accurate.

#### Turn extended domains on / off

There is no UI toggle in Airflow — the “default button” is the env var
`ARXIV__DAILY_DOMAIN_PLAYBOOKS` (read by `fetch_daily_papers`). Use **`.env` for
the lasting default**; use **Trigger DAG conf** only for a one-off run.

**A. Persistent default (recommended)**

Edit `.env` (see `.env.example`):

```bash
# ON (default) — cs-ai + niches every weekday run
ARXIV__DAILY_DOMAIN_PLAYBOOKS=synthetic-population,knowledge-graphs,graph-traversal

# ON — only one niche
ARXIV__DAILY_DOMAIN_PLAYBOOKS=knowledge-graphs

# OFF — cs-ai stream only
ARXIV__DAILY_DOMAIN_PLAYBOOKS=
```

Then recreate / restart Airflow so it reloads env:

```bash
docker compose up -d airflow
```

Confirm in the next run logs: either three streams (`cs-ai` + niches) or only
`cs-ai` when niches are off.

**B. One-off override (Trigger DAG conf)**

Does not change `.env`. In the UI: **Trigger DAG** → optional JSON config, or CLI:

```bash
# This run: niches OFF (cs-ai only)
docker exec $(docker ps -qf "name=airflow") airflow dags trigger arxiv_paper_ingestion \
  --conf '{"domain_playbooks": []}' 2>/dev/null

# This run: only knowledge-graphs niche (+ always cs-ai)
docker exec $(docker ps -qf "name=airflow") airflow dags trigger arxiv_paper_ingestion \
  --conf '{"domain_playbooks": ["knowledge-graphs"]}' 2>/dev/null

# This run: use .env list again — omit domain_playbooks entirely
docker exec $(docker ps -qf "name=airflow") airflow dags trigger arxiv_paper_ingestion 2>/dev/null
```

| Goal | How |
|---|---|
| Niches on by default forever | `ARXIV__DAILY_DOMAIN_PLAYBOOKS=synthetic-population,knowledge-graphs,graph-traversal` + restart Airflow |
| Niches off by default forever | `ARXIV__DAILY_DOMAIN_PLAYBOOKS=` + restart Airflow |
| Niches off **once** | Trigger conf `{"domain_playbooks": []}` or `"none"` |
| Subset **once** | Trigger conf `{"domain_playbooks": ["knowledge-graphs"]}` |

Examples (conf JSON body):

```json
{ "domain_playbooks": ["knowledge-graphs"] }
```

```json
{ "domain_playbooks": [], "target_date": "20250701" }
```

---

## 4. Task-by-task

```mermaid
flowchart LR
  setup[setup_environment] --> fetch[fetch_daily_papers]
  fetch --> index[index_papers_hybrid]
  index --> report[generate_daily_report]
  report --> cleanup[cleanup_temp_files]
```

| Task id | What it does |
|---|---|
| `setup_environment` | Verify Postgres + OpenSearch; create/ensure hybrid index and `hybrid-rrf-pipeline` (`setup_indices`) |
| `fetch_daily_papers` | Resolve target date → arXiv API (cs-ai + optional playbooks) → PDF parse → Postgres with per-stream `domains` tags |
| `index_papers_hybrid` | Load recent/stored papers → chunk (~600 words, overlap) → Jina embeddings → index into `arxiv-papers-chunks` (carries `domains`) |
| `generate_daily_report` | Summarize fetch/index stats for the run |
| `cleanup_temp_files` | Bash: delete `/tmp/*.pdf` older than 30 days |

Wiring (from `arxiv_paper_ingestion.py`):

```text
setup_environment >> fetch_daily_papers >> index_papers_hybrid
  >> generate_daily_report >> cleanup_temp_files
```

### Why fetch and index are separate

| Stage | Store | Searchable in hybrid API? |
|---|---|---|
| After `fetch_daily_papers` | Postgres (`raw_text`, metadata, `domains`) | **No** — not in OpenSearch yet |
| After `index_papers_hybrid` | OpenSearch chunks + vectors | **Yes** |

If Swagger hybrid-search is empty for today’s papers, check whether indexing
finished — not only the fetch task. See [`debugging.md`](./debugging.md).

---

## 5. Daily stream vs domain backfill

| Path | Tool | Typical domain tag | When |
|---|---|---|---|
| **Daily cs-ai** | Airflow `arxiv_paper_ingestion` | `cs-ai` | Always on weekday schedule |
| **Daily niches** | Same DAG (optional) | Playbook ids from `ARXIV__DAILY_DOMAIN_PLAYBOOKS` | On by default; disable via env or conf |
| **Niche backfill** | `tools/extend_domain.py --playbook <id>` | Playbook id | Larger / historical pulls, dry-runs, new niches |

All land in the **same** Postgres table and **same** OpenSearch index. Isolation
at query time uses the `domains` filter — see
[`guide.md`](../domain-extension/guide.md) and
[`concepts.md`](../hybrid-search/concepts.md).

`extend_domain.py` remains the CLI for dry-run, backfill, and playbooks not on the
daily list. Airflow renews configured niches automatically each scheduled run.

---

## 6. How this feeds the API

```mermaid
flowchart TB
  subgraph ingest [Ingestion]
    arxiv[arXiv] --> fetch
    fetch --> pg[(PostgreSQL)]
    pg --> index
    index --> os[(OpenSearch arxiv-papers-chunks)]
  end
  subgraph serve [Serving]
    os --> hs[hybrid-search]
    os --> ask["/ask /stream"]
    os --> ag[/ask-agentic]
  end
```

After a successful run (or extend_domain backfill), validate with hybrid-search
examples, then RAG — without re-reading the DAG code.

---

## 7. Second DAG: `family_directory_ingestion`

Local documents enter the same Postgres table and the same OpenSearch index,
tagged by family (`scientific` / `operational`) and domain. Instead of a
schedule per source, one DAG walks the family directories:

```text
data/ingest_pdfs/<profile>/<domain>/<file>
```

- `<profile>` is the family — today `scientific` and `operational`. Adding a
  family means creating the directory and listing it in
  `FAMILY_DIRECTORY_PROFILES` (`src/services/ingestion/local.py`); no new
  pipeline, no new index.
- `<domain>` is the immediate subdirectory — the niche tag
  (`synthetic-population`, `irs-2025`, `faa-…`). A new domain is just a new
  subdirectory.
- Accepted extensions: `.pdf`, `.md`, `.yaml`, `.yml`.
- Files sitting **directly** under `data/ingest_pdfs/<profile>/` (the old flat
  layout) are **not** read — only the two-level layout counts.

### Schedule and wiring

| Setting | Value |
|---|---|
| DAG id | `family_directory_ingestion` |
| Schedule | `0 7 * * 1,4` — Mon & Thu **07:00 UTC** |
| `max_active_runs` | `1` |
| Retries | `0` — the next scheduled run is the retry (a failing file must not re-embed 3× per run) |
| Catchup | `false` |
| Tasks | single `ingest_family_directories` (`PythonOperator`) |

It is **not** connected to `arxiv_paper_ingestion`. All logic lives in
`src/services/ingestion/local.py` (shared with `tools/ingest_local.py`); the
DAG file only wires the operator.

### Change detection: sha256, not mtime

Each `papers` row stores `content_hash` (sha256 of the file) and
`source_path` (path relative to the ingest root). Per file, per run:

1. **Seed** (before walking): local rows with an empty hash get theirs from
   their stored `file://` pdf_url — see below — but only when the index
   already holds chunks for that id. Never overwrites an existing hash.
2. **Doc id**: `config/ingest_ids.yaml` (`<profile>/<domain>/<file>` → id)
   wins; otherwise `derive_doc_id` (stable: same file → same `arxiv_id`).
   If the manifest is missing the run fails before processing anything.
   `derive_doc_id` does not include the domain for `scientific`, so two files
   with the same name in different domains resolve to one id: both are
   reported as an **id collision** and neither is ingested until the manifest
   gives them distinct ids (otherwise each would overwrite the other on every
   run).
3. **Duplicate**: another `arxiv_id` already stores this sha256 → skip,
   report "duplicado de X", no new row.
4. **Same id + same hash**: skip; if only the folder changed, update
   `source_path` (a move, not a revision — no reindex). If the new folder is a
   domain the row does not carry yet, the file is **re-ingested** so the tag
   reaches Postgres and every chunk (domains are merged, so the old tag stays);
   it is still reported as moved. Adoption into a domain the row lacks
   re-ingests for the same reason.
5. **Same id + empty hash** (hand-ingested before hashes existed): **adopt** —
   store hash + path, no Jina, no reindex — but only when OpenSearch already
   holds chunks for that id. Zero chunks means the row was never successfully
   indexed, so the file is re-ingested instead. (Residual cases: a crash
   mid-bulk can leave a few chunks and the row would then be adopted
   incompletely; and an old empty-hash row whose file was *replaced* on disk
   before the first run is adopted with the new file's hash over the old
   index's chunks.)
6. **No row**: new file → parse, upsert, index.
7. **Same id + different hash**: revision → re-ingest, update hash + path.
   A re-ingest keeps the row's stored title, authors and published date (a
   curated title is not replaced by the file name); the abstract is
   re-derived from the new content.
   When the stored hash is the retry sentinel (below) the report calls it a
   **retry** ("reintento"), not a revision.

Hash and path are stored **only after the indexer's read-back says
`success`**. When a *new* file's index write does not fully succeed
(`mixed_chunks`, `failed`, `failed_no_write`, or an error after the upsert),
the row gets the sentinel `content_hash = "retry"` plus its path instead of
an empty hash: the seed and adoption only touch an *empty* hash, so they
leave the sentinel alone, the walk sees it differs from the file's sha256
and re-ingests the file as a retry — a chunk count cannot tell a complete
index from a partial one. A failed *revision* keeps its old real hash,
which already forces the same retry. A parse error happens before the
upsert, so no row exists and the next run ingests the file as new.
`skipped_size` stores nothing. The same sentinel is written for an existing
row with an empty hash that was re-ingested (zero chunks) and failed again.
Failures never block siblings; any failed file makes the task fail at the
end. A file whose stored sha256 came from a success or an adoption is never
re-embedded; a file marked with the sentinel is re-embedded on purpose until
it succeeds.

PDFs larger than `pdf_parser.max_file_size_mb` (default 20 MB) are skipped
**before** the parser runs — reported as "salteado por tamaño", no hash
stored, task does not fail.

### No-op runs

If nothing is new or changed, the run parses nothing, calls no Jina and
writes nothing to OpenSearch; the report says it did nothing. This is the
normal case twice a week.

### `file://` pdf_url translation

Local rows keep host paths such as
`file:///home/.../data/ingest_pdfs/operational/p596.pdf`. Inside the Airflow
container the same tree is mounted at `/opt/airflow/data/ingest_pdfs`, so any
`file://` containing the tramo `data/ingest_pdfs/` is resolved relative to
that mount. A `file://` without that tramo (e.g. a `docs/` curator protocol)
is ignored — never reported as missing. A translated path that does not exist
is reported as "sin archivo" and the hash stays empty.

### Container mount (one-time, owner)

The `airflow` service mounts `./airflow/dags`, `./src`, `./airflow/plugins`,
`./agentic-playbooks`, plus (added for this DAG, read-only):

```yaml
- ./data/ingest_pdfs:/opt/airflow/data/ingest_pdfs:ro
- ./config:/opt/airflow/config:ro
```

Recreate the container so it sees the new mounts — **the owner runs this**:

```bash
docker compose up -d airflow
```

Until then the task **fails** with "ingest root not found" (the mount point
does not exist in the container). The no-op case is different: the root
exists and every file under `<profile>/<domain>/` is already ingested —
nothing new or revised, so nothing is parsed, no Jina is called and
OpenSearch is not written.
