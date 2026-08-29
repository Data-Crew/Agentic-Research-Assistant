# Ingest Profiles Prompt

Add one or more local PDFs to a **profile family** (and a domain inside it).
This is not "manual paper ingestion" — it is the local-source workflow for the
existing `scientific` and `operational` profile families.

> Acceptance criteria: [`../specs/ingest-profiles/SPEC.md`](../specs/ingest-profiles/SPEC.md).  
> End-to-end onboard: [`../skills/ingest-profiles-onboard/SKILL.md`](../skills/ingest-profiles-onboard/SKILL.md).  
> Operator docs: [`../../docs/ingestion/local-source.md`](../../docs/ingestion/local-source.md), [`../../docs/ingestion/profiles.md`](../../docs/ingestion/profiles.md).  
> Copy-paste examples: [`EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md), [`EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md`](./EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md), [`EXAMPLE-INVOCATION-OPERATIONAL-IRS.md`](./EXAMPLE-INVOCATION-OPERATIONAL-IRS.md), [`EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md`](./EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md).  

> This file only defines the **process** — tool-agnostic, no vendor UI steps.

## Goal

Run `tools/ingest_local.py` so that the requested PDFs are parsed, stored in
Postgres (`arxiv_id` = the chosen doc id), and indexed in OpenSearch with the
correct dual tags. Verify with `inspect_db.py` and a sample `ask-agentic` query.

## Inputs

1. `profile` — `scientific` or `operational` (the family; required)
2. `pdf` and/or `dir` — at least one source (required)
3. `domains` — corpus tag(s) inside the family; must include the domain tag (required)
4. Optional `doc-id` — required for a single `--pdf`; for directories the id is derived from the filename stem
5. Optional `include` / `exclude` — repeatable globs / names; `exclude` wins when both apply
6. Optional `manifest` — YAML with profile, domains, include, exclude
7. `ingest` — default **no**; only set to `yes` after reviewing the dry-run
8. Optional `recursive` — default **no**
9. Optional metadata overrides: `title`, `authors`, `abstract`, `published-date`

## Process

1. Confirm the **profile family** and at least one `pdf` or `dir` path.
2. If `dir` is used, resolve the file set using `include` / `exclude` and `recursive`:
   - `include` (if any) → all matching files
   - else all `*.pdf` in `dir` (non-recursive)
   - subtract `exclude`
3. Refuse if the resolved set mixes families (e.g. IRS Pub 596 + Ye 2009 without
clear per-file `--include`). Stop and ask.
4. Run the dry-run:

```bash
uv run python tools/ingest_local.py \
  --profile <scientific|operational> \
  --pdf <FILE> --dir <DIR> \
  --domains <corpus-tag> \
  --doc-id <doc-id> \
  [--include GLOB ...] \
  [--exclude GLOB ...] \
  [--manifest PATH] \
  --dry-run
```

5. Show the dry-run output to the operator: files, doc ids, `domains`, and any
skipped / excluded files.
6. If `ingest: yes`, run the same command without `--dry-run`, using host-local
DB/OpenSearch URLs when running outside Docker:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/ingest_local.py \
  --profile <scientific|operational> \
  --pdf <FILE> --dir <DIR> \
  --domains <corpus-tag> \
  --doc-id <doc-id> \
  [--include GLOB ...] \
  [--exclude GLOB ...] \
  [--manifest PATH]
```

7. Verify after ingest:

```bash
uv run python tools/inspect_db.py --arxiv-id <doc-id>
```

8. Confirm the two curl patterns for this family and point the operator to
`docs/ingestion/example-queries.md`:

- Document-only tag: `domains: ["<doc-id>"]`
- Corpus tag: `domains: ["<corpus-tag>"]` (union; may include arXiv papers in the same niche)

## Reference examples

- Scientific single PDF: `EXAMPLE-INVOCATION-SCIENTIFIC-YE-2009.md`
- Scientific directory: `EXAMPLE-INVOCATION-SCIENTIFIC-DIRECTORY.md`
- Operational single PDF: `EXAMPLE-INVOCATION-OPERATIONAL-IRS.md`
- Operational directory: `EXAMPLE-INVOCATION-OPERATIONAL-DIRECTORY.md`

Do not write ad-hoc Python ingestion scripts in the chat. Reuse `tools/ingest_local.py`.
