# Local source: `tools/ingest_local.py`

How to put local PDFs **into a profile family**.

Local files are a source, not the feature itself. The feature is **profile
families** — `scientific` and `operational`. Pick a family before picking files.

## Canonical demo files

Use these exact paths in docs, tests, and example queries:

| Family | Domain | Path |
|---|---|---|
| `scientific` | `synthetic-population` | `/home/federico/Downloads/Methodology_to_match_distributions_of_both_househo.pdf` |
| `operational` | `irs-2025` | `/home/federico/Downloads/p596.pdf` |

## Quick CLI

### Scientific — Ye 2009 IPU

```bash
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf /home/federico/Downloads/Methodology_to_match_distributions_of_both_househo.pdf \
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
  --pdf /home/federico/Downloads/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu
```

Expected tags: `synthetic-population` and `ye-2009-ipu`.

### Operational — IRS Pub 596

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf /home/federico/Downloads/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025 \
  --dry-run
```

Ingest:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile operational \
  --pdf /home/federico/Downloads/p596.pdf \
  --domains irs-2025 \
  --doc-id irs:p596-2025
```

Expected tags: `irs-2025` and `irs:p596-2025`.

## Directory ingest

```bash
uv run python tools/ingest_local.py \
  --profile operational \
  --dir /home/federico/Downloads/irs-pubs \
  --include "p596.pdf" \
  --include "p17.pdf" \
  --exclude "*draft*" \
  --domains irs-2025 \
  --dry-run
```

Rules:

- `--profile` is required (unless set in `--manifest`)
- `--domains` is required; at least the corpus tag
- `--include` and `--exclude` are repeatable
- If any `--include` is set, only those files are considered
- File in both include and exclude → **excluded**
- `--recursive` is **off** unless given
- `--dry-run` lists files, ids, tags, and exclusions; it never writes

## Verify

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
uv run python tools/inspect_db.py --arxiv-id ye-2009-ipu

POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
uv run python tools/inspect_db.py --arxiv-id irs:p596-2025
```

## After-the-change checklist

1. **Dry-run Ye** → listed under `--profile scientific`
2. **Ingest Ye** → `inspect_db` row + `pdf_processed`, hybrid-search hit
3. **curl doc tag `ye-2009-ipu`** → Ye only
4. **curl domain `synthetic-population`** → may include arXiv papers; not a bug
5. **Ingest Pub 596** under `--profile operational` → `irs:p596-2025` vs `irs-2025`
6. **IRS question with only scientific domains** → guardrail / out of scope

Query examples: [`example-queries.md`](./example-queries.md).
