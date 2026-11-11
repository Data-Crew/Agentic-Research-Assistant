---
name: ingest-profiles-onboard
description: >-
  End-to-end local-PDF onboarding into a profile family. Reads the SPEC + PROMPT,
  resolves the file set, dry-runs, ingests only if asked, and verifies the
  resulting Postgres row and OpenSearch chunks. Operational family uses local
  PDFs today (no DAG yet); scientific family also keeps its Airflow arXiv DAG.
---

# Ingest Profiles Onboard

Agent-agnostic skill: any coding agent can follow this file.

This skill **orchestrates** existing assets — it does not replace them:

| Layer | Asset |
|---|---|
| Acceptance | [`../../specs/ingest-profiles/SPEC.md`](../../specs/ingest-profiles/SPEC.md) |
| Process | [`../../ingest-profiles/PROMPT.md`](../../ingest-profiles/PROMPT.md) |
| Operator docs | [`../../../docs/ingestion/local-source.md`](../../../docs/ingestion/local-source.md), [`../../../docs/ingestion/profiles.md`](../../../docs/ingestion/profiles.md) |
| CLI | [`tools/ingest_local.py`](../../../tools/ingest_local.py) |

## When to use

- Operator has one or more local PDFs and wants them in a profile family
  (`scientific` or `operational`).
- Prefer this over an ad-hoc chat workflow when the file set, includes,
  excludes, or manifest matter.

Do **not** use this skill to silently mix families in one run. A directory with
both IRS forms and a methods paper must be split or filtered with `--include`.

## Required inputs

| Input | Required | Notes |
|---|---|---|
| `profile` (family) | yes | `scientific` or `operational`; stop if missing |
| `pdf` and/or `dir` | yes | At least one source |
| `domains` | yes | At least the corpus tag inside the family |
| `doc-id` | yes* | Required for `--pdf`; derived from filename for `--dir` batch |
| `include` / `exclude` | optional | Repeatable globs / names |
| `recursive` | default **no** | Only scan subdirectories if explicitly set |
| `manifest` | optional | YAML; CLI flags override on conflict |
| `ingest` | default **no** | Dry-run first; only ingest if `yes` |
| `max-pages` | optional | Operational should use ≥ 50; scientific can keep 30 |

\* For single-file ingest.

## Protocol

### Phase 1 — Confirm family and file set

1. Read the SPEC and PROMPT.
2. Resolve `pdf` / `dir` using `include` / `exclude` and `recursive`.
3. **Stop if `profile` is missing** — that is the family.
4. Refuse if the resolved files look mixed across `scientific` and `operational`
   without explicit per-file `--include`.

### Phase 2 — Dry-run

```bash
uv run python tools/ingest_local.py \
  --profile <scientific|operational> \
  --pdf <FILE> --dir <DIR> \
  --domains <corpus-tag> \
  [--doc-id <doc-id>] \
  [--include GLOB ...] [--exclude GLOB ...] \
  [--manifest PATH] \
  --dry-run
```

- Confirm exactly the intended PDFs are listed.
- Confirm each has the correct dual tags: corpus tag + doc tag.
- Do not proceed to ingest until the operator reviews the dry-run.

### Phase 3 — Ingest (only if `ingest: yes`)

Host networking outside Docker:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile <scientific|operational> \
  --pdf <FILE> --dir <DIR> \
  --domains <corpus-tag> \
  [--doc-id <doc-id>] \
  [--include GLOB ...] [--exclude GLOB ...] \
  [--manifest PATH]
```

### Phase 4 — Verify

1. Inspect the Postgres row:

```bash
uv run python tools/inspect_db.py --arxiv-id <doc-id>
```

2. Confirm `pdf_processed` and OpenSearch chunks exist.
3. Print the two verification curls — one for the **doc tag** and one for the
   **corpus tag**.

For a scientific doc id `ye-2009-ipu` and corpus `synthetic-population`:

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "How does IPU match both household and person attributes?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["ye-2009-ipu"]
  }'
```

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "When should I use IPU instead of IPF?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["synthetic-population"]
  }'
```

For an operational doc id `irs:p596-2025` and corpus `irs-2025`:

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are the EIC qualifying child tests in Chapter 1?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["irs:p596-2025"]
  }'
```

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are the 2025 EIC AGI limits for married filing jointly?",
    "top_k": 5,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["irs-2025"]
  }'
```

`domains` uses OpenSearch `terms` = **union / OR**.

## Safety defaults

| Action | Default |
|---|---|
| Ingest | **No** unless `ingest: yes` |
| Recursive | **No** unless `recursive: yes` |
| Mixed families | **Refuse** without explicit per-file `--include` |
| Operational page limit | ≥ 50 (do not use the 30-page scientific default) |
| Committing | **Never** unless the operator asks |

## How to invoke (any agent)

### Minimal (dry-run only)

```text
Follow agentic-playbooks/skills/ingest-profiles-onboard/SKILL.md

Profile: scientific
PDF path: data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf
Domains: synthetic-population
Doc id: ye-2009-ipu
ingest: no
```

### Full onboard (dry-run + ingest)

```text
Follow agentic-playbooks/skills/ingest-profiles-onboard/SKILL.md

Profile: operational
PDF path: data/ingest_pdfs/operational/p596.pdf
Domains: irs-2025
Doc id: irs:p596-2025
ingest: yes
```

### Directory batch (operational)

```text
Follow agentic-playbooks/skills/ingest-profiles-onboard/SKILL.md

Profile: operational
Directory: /home/federico/Downloads
Domains: irs-2025
Exclude: *draft*, *old*
ingest: no
```

## Done checklist

- [ ] `profile` is set and is either `scientific` or `operational`
- [ ] File set is not mixed across families
- [ ] Dry-run lists exactly the intended PDFs, ids, and dual `domains`
- [ ] Ingest happened **only if** requested
- [ ] Postgres row and `pdf_processed` exist for each doc id
- [ ] OpenSearch chunks exist for each doc id
- [ ] Doc-tag and corpus-tag `ask-agentic` curls are printed and pass
- [ ] Operator is pointed to `docs/ingestion/example-queries.md`
- [ ] Short summary: family, doc ids, corpus tags, ingest status
