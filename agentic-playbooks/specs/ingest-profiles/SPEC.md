# Spec: Ingest Profiles

Acceptance contract for adding documents to a **profile family** (and a domain
inside it) via `agentic-playbooks/ingest-profiles/`.

This is the *manual / local-PDF source* for profile families. The scientific
family also keeps its Airflow arXiv DAG unchanged. Operational family has no DAG
yet — local PDFs are its source today.

Process: [`../../ingest-profiles/PROMPT.md`](../../ingest-profiles/PROMPT.md)  
Skill: [`../../skills/ingest-profiles-onboard/SKILL.md`](../../skills/ingest-profiles-onboard/SKILL.md)  
Operator docs: [`../../../docs/ingestion/local-source.md`](../../../docs/ingestion/local-source.md), [`../../../docs/ingestion/profiles.md`](../../../docs/ingestion/profiles.md)

## Scope

In scope:

- Ingesting one PDF or one directory into a single profile family
- Writing dual tags: corpus/domain + document id
- Dry-run file selection before any DB / OpenSearch write
- Verifying the resulting row, `pdf_processed`, and indexed chunks

Out of scope:

- Creating a new family beyond `scientific` and `operational`
- Building a second OpenSearch / Postgres
- Airflow DAGs for the operational family
- Vendor-specific agent UI steps

## Profile families

| Family | What | Sources today | Example domains | Chunker |
|---|---|---|---|---|
| `scientific` | Research methods / literature | Airflow arXiv DAG **and** local PDF | `cs-ai`, `synthetic-population`, `knowledge-graphs` | existing paper chunker |
| `operational` | Manuals, forms, instructions, technical pubs | local PDF only (DAG later) | `irs-2025`, later `faa-…` | existing paper chunker as MVP |

A new domain inside a family does **not** create a new family. FAA, when added,
would be another domain inside `operational` (`faa-…`), not a third `--profile`.

## Required inputs

| Input | Required | Notes |
|---|---|---|
| `profile` (family) | yes | `scientific` or `operational` |
| `pdf` and/or `dir` | yes | At least one source path |
| `domains` | yes | At least the corpus/domain tag inside the family |
| `doc-id` | yes* | Required for single-file ingest; derived from filename stem for batch |
| `include` / `exclude` | optional | Repeatable; include wins over exclude, and exclude still wins if both apply |
| `recursive` | default **no** | Only recurse if explicitly asked |
| `manifest` | optional | YAML; CLI flags override manifest on conflict |
| `ingest` | default **no** | Dry-run first; only ingest if explicitly `yes` |

\* Required for single `--pdf`; for `--dir` the id is slugified from the
filename stem. Scientific examples use `ye-2009-ipu` style; operational use
`irs:…` / `faa:…` style.

## Tag convention

Every local PDF must carry **both** a corpus tag and a doc tag.

| PDF | `--profile` | Corpus tag | Doc tag |
|---|---|---|---|
| Ye 2009 IPU | `scientific` | `synthetic-population` | `ye-2009-ipu` |
| IRS Pub 596 | `operational` | `irs-2025` | `irs:p596-2025` |

`tools/ingest_local.py` writes `domains = corpus tag + doc tag`. OpenSearch
`terms` on `domains` is a **union / OR**.

## File-set resolution

Precedence:

1. If any `include` is set, start with only those files (relative to `dir`).
2. Else start with all `*.pdf` in `dir` (non-recursive unless `recursive: yes`).
3. Subtract `exclude` last.
4. A file in both `include` and `exclude` is **excluded**.

Refuse to proceed if the resolved file set looks mixed across families without
clear per-file includes.

## Dry-run acceptance

Command (scientific example):

```bash
uv run python tools/ingest_local.py \
  --profile scientific \
  --pdf data/ingest_pdfs/scientific/Methodology_to_match_distributions_of_both_househo.pdf \
  --domains synthetic-population \
  --doc-id ye-2009-ipu \
  --dry-run
```

| Gate | Pass criteria |
|---|---|
| One family | All listed PDFs belong to the requested `profile` |
| File list | Output shows exactly the PDFs that would ingest, plus excluded/skipped reasons |
| Ids | Each file has a deterministic `doc_id` (explicit or slugified) |
| Tags | Every ingest candidate has `domains = [corpus, doc]` (or more, if additional corpus tags supplied) |
| No writes | Postgres and OpenSearch are untouched |

Fail → fix inputs, flags, or manifest; do not ingest.

## Ingest acceptance

Run only when the operator sets `ingest: yes`.

Host networking outside Docker:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db
OPENSEARCH__HOST=http://localhost:9200
```

| Gate | Pass criteria |
|---|---|
| Store | A row exists for the `arxiv_id` / doc id (`tools/inspect_db.py --arxiv-id <doc-id>`) |
| Parse | `pdf_processed` is true; PDF is stored / parsed (tolerate page limits if `--max-pages` is set) |
| Index | Chunks exist in OpenSearch for that `arxiv_id` |
| Tags | `domains` on the document and its chunks includes both the corpus tag and the doc tag |
| Retrieve | A hybrid search or `ask-agentic` query using the doc tag returns that PDF; a corpus query may return additional documents in the same niche |

## Definition of done

An ingest-profiles run is done when:

1. Exactly one `profile` family is selected
2. The resolved PDF set is not mixed across families
3. Dry-run output lists the correct files, ids, and dual tags
4. Ingest happens **only if** requested (`ingest: yes`)
5. After ingest: Postgres row, `pdf_processed`, and OpenSearch chunks exist for each doc id
6. Sample corpus-tag and doc-tag `ask-agentic` queries are shown and pass
7. The operator is pointed to `docs/ingestion/example-queries.md` for the matching curl pattern

Hand-executed `tools/ingest_local.py` uses the same checklist.
