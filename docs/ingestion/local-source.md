# Local source: `tools/ingest_local.py`

How to put local PDFs **into a profile family**.

Local files are a source, not the feature itself. The feature is **profile
families** — `scientific` and `operational`. Pick a family before picking files.

## Canonical demo files

Store source PDFs under `data/ingest_pdfs/<family>/`. Reference curator
protocols (human-in-the-loop examples) live in `data/curator-protocols/`.

| Family | Domain | Path | Curator reference |
|---|---|---|---|
| `scientific` | `synthetic-population` | `data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf` | — |
| `operational` | `irs-2025` | `data/ingest_pdfs/operational/p596.pdf` | `data/curator-protocols/irs/` |
| `operational` | `irs-2025` | `data/ingest_pdfs/operational/i1040sf.pdf` | `data/curator-protocols/irs/` |
| `operational` | `faa-…` (future) | `data/ingest_pdfs/operational/` | `data/curator-protocols/faa/` |

## Option 1: `uv` on the host (recommended for one-offs)

### Scientific — Ye 2009 IPU

```bash
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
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
  --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu
```

Expected tags: `synthetic-population` and `ye-2009-ipu`.

### Operational — IRS Pub 596

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/p596.pdf \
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
  --pdf data/ingest_pdfs/operational/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025 \
  --title "Publication 596 (2025), Earned Income Credit"
```

Expected tags: `irs-2025` and `irs:p596-2025`.

### Operational — Schedule F (Form 1040)

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf data/ingest_pdfs/operational/i1040sf.pdf \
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
  --pdf data/ingest_pdfs/operational/i1040sf.pdf \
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
  -v $(pwd)/data/ingest_pdfs/scientific:/pdfs:ro \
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
  -v $(pwd)/data/ingest_pdfs/scientific:/pdfs:ro \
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
  -v $(pwd)/data/ingest_pdfs/operational:/pdfs:ro \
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
  -v $(pwd)/data/ingest_pdfs/operational:/pdfs:ro \
  ingest \
  tools/ingest_local.py \
  --profile operational \
  --pdf /pdfs/i1040sf.pdf \
  --domains irs-2025 \
  --doc-id irs:i1040sf-2025 \
  --title "Schedule F (Form 1040), Profit or Loss From Farming"
```

## Directory ingest

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --dir data/ingest_pdfs/operational/irs-pubs \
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
