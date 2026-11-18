# Local source: family directories + `tools/ingest_local.py`

How local documents get **into a profile family**.

Local files are a source, not the feature itself. The feature is **profile
families** — `scientific` and `operational`. Pick a family before picking files.

## Two ways in

| Path | When | What runs |
|---|---|---|
| **Family directory** (`family_directory_ingestion` DAG) | Bulk / scheduled | Walks `data/ingest_pdfs/<profile>/<domain>/`, detects changes by sha256, parses + indexes only new/revised files. Mon & Thu 07:00 UTC. |
| **CLI** (`tools/ingest_local.py`) | One-off file anywhere on disk | Same parse/upsert/index code (`src/services/ingestion/local.py`), manual `--profile`/`--domains`/`--doc-id`. A successful ingest of a file under `data/ingest_pdfs/` also stores `content_hash` + `source_path`, so the DAG does not re-embed it. |

The DAG is the path for the family directories; the CLI stays usable by hand.
Both share one OpenSearch index and the `papers` table. Schedules for both
Airflow flows, and the `docker compose run --rm` command that ingests one file
without waiting for Monday or Thursday, are in
[`../airflow-dag/README.md`](../airflow-dag/README.md).

## Family directory layout

```text
data/ingest_pdfs/<profile>/<domain>/<file>
```

- `<profile>` = family: `scientific`, `operational`
- `<domain>` = the niche tag — **the directory name is the domain**
  (`synthetic-population`, `irs-2025`, `faa-…`)
- extensions: `.pdf`, `.md`, `.yaml`, `.yml`

To add a document: create the domain subdirectory if needed and drop the file
in. The next DAG run (Mon/Thu) picks it up. Files sitting directly under
`data/ingest_pdfs/<profile>/` are **not** read — the DAG only reads the
two-level layout.

Example:

```text
data/ingest_pdfs/
├── scientific/
│   └── synthetic-population/
│       └── Methodology_to_match_distributions_of_both_househo.pdf
└── operational/
    └── irs-2025/
        ├── p596.pdf
        └── i1040sf.pdf
```

## Doc ids: `config/ingest_ids.yaml`

Each file maps to a `papers.arxiv_id`. Resolution order:

1. **`config/ingest_ids.yaml`** — key `<profile>/<domain>/<file>`, value the
   doc id. If an entry exists it wins over the derived id.
2. Otherwise `derive_doc_id` — stable, so the same file always maps to the
   same id. For `operational` it is `<prefix>:<file stem>` (e.g. `irs:p596`);
   for `scientific` it is the file stem alone, **without the domain**. Two
   files with the same name in different domains therefore collide: the DAG
   reports both as an id collision and ingests neither until this manifest
   gives them distinct ids.

The file is versioned with the repo and mounted read-only into the Airflow
container (`/opt/airflow/config`). Current entries keep the curated ids of the
hand-ingested documents so the DAG **adopts** them instead of duplicating:

```yaml
'scientific/synthetic-population/Methodology_to_match_distributions_of_both_househo.pdf': ye-2009-ipu
'operational/irs-2025/p596.pdf': irs:p596-2025
'operational/irs-2025/i1040sf.pdf': irs:i1040sf-2025
```

Add an entry whenever a file's derived id would not match the id you want
(e.g. preserving a curated `irs:…` id) or would collide with another file.

Moving a file to another domain folder re-ingests it so the new tag reaches
the index (the old tag stays: domains are merged). Re-ingests keep the row's
title, authors and published date; the abstract is re-derived.

## Hash, path and states (what the DAG stores)

Per `papers` row, two columns track the local file:

- `content_hash` — sha256 of the file content (the change signal, not mtime)
- `source_path` — path relative to `data/ingest_pdfs/`
  (`<profile>/<domain>/<file>`)

Per run, per file:

| Situation | Result |
|---|---|
| sha256 already stored under **another** id | Skip — "duplicado de X", no new row |
| Same id + same hash + same path | Skip — nothing to do |
| Same id + same hash + different path | Update `source_path` only (a move; no reindex) |
| Same id + `source=local` + **empty hash** + chunks in index | **Adopt**: store hash + path, no Jina, no reindex |
| Same id + `source=local` + **empty hash** + **0 chunks** | Not adopted — the row was never indexed, so the file is re-ingested |
| No row for the id | New → parse, upsert, index |
| Same id + different hash | Revision → re-ingest, update hash + path |

Adoption and seeding verify the index first: a read-only `count` query for the
`arxiv_id` must return **more than zero chunks**. If the query fails the run
reports a failure and does not adopt/seed. A chunk count cannot tell a
complete index from a partial one — residual cases: a process that dies
mid-bulk can leave a few chunks behind and the row would then be adopted
incompletely, and an old empty-hash row whose file was *replaced* on disk
before the first run is adopted with the new file's hash over the old
index's chunks.

Hash and path are written **only after the indexer's read-back says
`success`**. When the index write of a row left with an *empty* hash does
not fully succeed (`mixed_chunks`, `failed`, `failed_no_write`, or an error
after the upsert) — a new file, or an existing row re-ingested because it had
zero chunks — the row gets the sentinel `content_hash = "retry"` plus its path — the seed
and adoption only touch an *empty* hash, so they leave the sentinel alone and
the next run re-ingests the file, reported as a **retry** rather than a
revision. Without the sentinel a partial index could be adopted or seeded as
if the document were complete. A failed *revision* of a row that holds a real
sha256 keeps it, which already forces the same retry; a parse error leaves no row at all and
the next run ingests the file as new. A failed file never blocks its
siblings, but makes the task fail at the end. PDFs over
`pdf_parser.max_file_size_mb` (20 MB default) are skipped before parsing —
"salteado por tamaño" (`skipped_size`), no hash, task does not fail; the CLI
reports the same status instead of a parse error. The CLI stores the same
`"retry"` sentinel when a hand ingest under `data/ingest_pdfs/` ends in
`chunks_mixtos`/`index_failed` and the row has no hash yet.

**Seed step** (first thing each run, no Jina, no reindex): local rows with an
empty hash get theirs computed from their stored `file://` pdf_url — but only
when the URL contains `data/ingest_pdfs/` (resolved under the container mount),
the file exists there, **and the index already holds chunks for that id**.
Zero chunks → the row was never indexed, so no hash is saved. Missing file →
"sin archivo", hash stays empty. A `file://` without that tramo is ignored. A
stored hash is **never** overwritten or emptied.

## Canonical demo files

Source PDFs live under `data/ingest_pdfs/<family>/<domain>/`. Reference curator
protocols (human-in-the-loop examples) live in `data/curator-protocols/`.

| Family | Domain | Path | Curator reference |
|---|---|---|---|
| `scientific` | `synthetic-population` | `data/ingest_pdfs/scientific/synthetic-population/Methodology_to_match_distributions_of_both_househo.pdf` | — |
| `operational` | `irs-2025` | `data/ingest_pdfs/operational/irs-2025/p596.pdf` | `data/curator-protocols/irs/` |
| `operational` | `irs-2025` | `data/ingest_pdfs/operational/irs-2025/i1040sf.pdf` | `data/curator-protocols/irs/` |
| `operational` | `faa-…` (future) | `data/ingest_pdfs/operational/faa-…/` | `data/curator-protocols/faa/` |

## Option 1: `uv` on the host (recommended for one-offs)

### Scientific — Ye 2009 IPU

```bash
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/synthetic-population/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu \
  --dry-run
```

Remove `--dry-run` to write to Postgres and OpenSearch:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/synthetic-population/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu
```

Expected tags: `synthetic-population` and `ye-2009-ipu`.

### Operational — IRS Pub 596

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/irs-2025/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025 \
  --title "Publication 596 (2025), Earned Income Credit" \
  --dry-run
```

Ingest:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/irs-2025/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025 \
  --title "Publication 596 (2025), Earned Income Credit"
```

Expected tags: `irs-2025` and `irs:p596-2025`.

### Operational — Schedule F (Form 1040)

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/irs-2025/i1040sf.pdf \
  --domains irs-2025 \
  --doc-id irs:i1040sf-2025 \
  --title "Schedule F (Form 1040), Profit or Loss From Farming" \
  --dry-run
```

Ingest:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/irs-2025/i1040sf.pdf \
  --domains irs-2025 \
  --doc-id irs:i1040sf-2025 \
  --title "Schedule F (Form 1040), Profit or Loss From Farming"
```

Expected tags: `irs-2025` and `irs:i1040sf-2025`.

### Curator protocol references (Markdown / YAML)

Local `.md` and `.yaml` files can also be ingested so the RAG can use them as
format examples. Ingest both EDCT files under the `faa-curator` corpus tag:

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf docs/ingestion/curator-protocols/faa/edct_curator_protocol.yaml \
  --pdf docs/ingestion/curator-protocols/faa/edct_digest_jo_7110_65bb.md \
  --domains faa-curator \
  --dry-run
```

Ingest:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf docs/ingestion/curator-protocols/faa/edct_curator_protocol.yaml \
  --pdf docs/ingestion/curator-protocols/faa/edct_digest_jo_7110_65bb.md \
  --domains faa-curator
```

Expected tags: `faa-curator`, `faa:edct-curator-protocol`, and
`faa:edct-digest-jo-7110-65bb`.

## Option 2: Docker (`ingest` service)

A dedicated one-shot `ingest` service is in `compose.yml`. It uses the same
image as the API but mounts the current `src/` and `tools/` so you do not need
to rebuild for every CLI change. Mount the host directory that contains the PDF
at runtime.

```bash
docker compose --profile ingest up -d

docker compose run --rm \
  -v $(pwd)/data/ingest_pdfs/scientific/synthetic-population:/pdfs:ro \
  ingest \
  tools/ingest_local.py \
  --profile scientific \
  --pdf /pdfs/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu \
  --dry-run
```

Remove `--dry-run` to write:

```bash
docker compose run --rm \
  -v $(pwd)/data/ingest_pdfs/scientific/synthetic-population:/pdfs:ro \
  ingest \
  tools/ingest_local.py \
  --profile scientific \
  --pdf /pdfs/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu
```

For operational:

```bash
docker compose run --rm \
  -v $(pwd)/data/ingest_pdfs/operational/irs-2025:/pdfs:ro \
  ingest \
  tools/ingest_local.py \
  --profile operational \
  --pdf /pdfs/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025 \
  --title "Publication 596 (2025), Earned Income Credit"
```

For Schedule F:

```bash
docker compose run --rm \
  -v $(pwd)/data/ingest_pdfs/operational/irs-2025:/pdfs:ro \
  ingest \
  tools/ingest_local.py \
  --profile operational \
  --pdf /pdfs/i1040sf.pdf \
  --domains irs-2025 \
  --doc-id irs:i1040sf-2025 \
  --title "Schedule F (Form 1040), Profit or Loss From Farming"
```

## Directory ingest

For the family layout (`data/ingest_pdfs/<profile>/<domain>/`) the
`family_directory_ingestion` DAG is the path — drop files in and wait for the
Mon/Thu run. `--dir` remains for arbitrary directories outside that layout:

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --dir /tmp/irs-pubs \
  --include "p596.pdf" \
  --exclude "*draft*" \
  --domains irs-2025 \
  --dry-run
```

`--include` is **repeatable**. The example above adds only one item; you can
use it more than once to pick several specific files, e.g.:

```bash
--include "p596.pdf" --include "p17.pdf"
```

That would consider only `p596.pdf` and `p17.pdf` inside `--dir`.

Rules:

- `--profile` is required (unless set in `--manifest`)
- `--domains` is required; at least the corpus tag
- `--include` and `--exclude` are repeatable
- If any `--include` is set, only those files are considered
- File in both include and exclude → **excluded**
- `--recursive` is **off** unless given
- `--dry-run` lists files, ids, tags, and exclusions; it never writes

## Verify after ingest

### `uv`

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
uv run python tools/inspect_db.py --arxiv-id ye-2009-ipu

POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
uv run python tools/inspect_db.py --arxiv-id irs:p596-2025
```

### Docker

```bash
docker compose run --rm ingest tools/inspect_db.py --arxiv-id ye-2009-ipu
docker compose run --rm ingest tools/inspect_db.py --arxiv-id irs:p596-2025
```

## Quick DB / OpenSearch checks

### Postgres (SQL)

These queries work from the host with `psql` or via `docker compose exec`:

```bash
# uv host
psql "postgresql://rag_user:rag_password@localhost:5432/rag_db" -c "SELECT arxiv_id, title, pdf_processed, domains FROM papers WHERE arxiv_id = 'ye-2009-ipu';"

# docker
PGPASSWORD=rag_password docker compose exec postgres psql -U rag_user -d rag_db -c \
  "SELECT arxiv_id, title, pdf_processed, domains FROM papers WHERE arxiv_id = 'ye-2009-ipu';"
```

Useful snippets:

```sql
-- Last 10 ingested rows
SELECT arxiv_id, title, pdf_processed, created_at, domains
FROM papers
ORDER BY created_at DESC
LIMIT 10;

-- Papers in a given domain (corpus tag)
SELECT arxiv_id, title, domains
FROM papers
WHERE domains::jsonb @> '["irs-2025"]'::jsonb;

-- Papers for a specific doc tag
SELECT arxiv_id, title, domains
FROM papers
WHERE arxiv_id = 'irs:p596-2025';

-- Count of papers per tag
SELECT d.tag, COUNT(*)
FROM papers p,
     jsonb_array_elements_text(p.domains::jsonb) d(tag)
GROUP BY d.tag
ORDER BY COUNT(*) DESC;
```

### OpenSearch

```bash
# Count chunks for a doc id
curl -s -X POST 'http://localhost:9200/arxiv-papers-chunks/_count' \
  -H 'Content-Type: application/json' \
  -d '{"query": {"term": {"arxiv_id": "ye-2009-ipu"}}}' | python -m json.tool

# List first 3 chunks for a doc id
curl -s -X POST 'http://localhost:9200/arxiv-papers-chunks/_search?size=3' \
  -H 'Content-Type: application/json' \
  -d '{"query": {"term": {"arxiv_id": "ye-2009-ipu"}}, "_source": ["arxiv_id","title","domains","pdf_url"]}' | python -m json.tool

# Chunks in a domain
curl -s -X POST 'http://localhost:9200/arxiv-papers-chunks/_count' \
  -H 'Content-Type: application/json' \
  -d '{"query": {"term": {"domains": "irs-2025"}}}' | python -m json.tool
```

## Curator protocol reference files

Dyad-format human-in-the-loop curation protocols (YAML + markdown) are kept as
versioned reference artifacts. They are also ingested under the `faa-curator`
domain so the RAG can use them as format examples.

```text
docs/ingestion/curator-protocols/
├── faa/
│   ├── edct_curator_protocol.yaml  → faa:edct-curator-protocol
│   └── edct_digest_jo_7110_65bb.md → faa:edct-digest-jo-7110-65bb
└── irs/
    └── schedule-f/     ← add generated protocols here
```

To keep generated artifacts organized, write them into
`docs/ingestion/curator-protocols/irs/schedule-f/<concept>_protocol.yaml` and the matching
`docs/ingestion/curator-protocols/irs/schedule-f/<concept>_digest.md`.

## After-the-change checklist

1. **Dry-run Ye** → listed under `--profile scientific`
2. **Ingest Ye** → `inspect_db` row + `pdf_processed`, hybrid-search hit
3. **curl doc tag `ye-2009-ipu`** → Ye only
4. **curl domain `synthetic-population`** → may include arXiv papers; not a bug
5. **Ingest Pub 596** under `--profile operational` → `irs:p596-2025` vs `irs-2025`
6. **IRS question with only scientific domains** → guardrail / out of scope

Query examples: [`example-queries.md`](./example-queries.md).
