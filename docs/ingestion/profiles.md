# Profile families

What a profile family is, how it differs from a domain, and when to add a new
family instead of a new domain tag.

## Two families now

| Family | What | Origin today | Example domains | Chunker |
|---|---|---|---|---|
| `scientific` | Papers / methods | Airflow arXiv DAG **and** family directory | `cs-ai`, `synthetic-population`, `knowledge-graphs` | Existing paper chunker |
| `operational` | Forms, instructions, publications | Family directory + manual CLI | `irs-2025`, later `faa-…` | Paper chunker as MVP; rule/line chunking is future |

### Scientific (`scientific`)

Research literature for algorithm / feature work: IPF/IPU, copulas, KDE,
knowledge graphs as literature, attention, etc.

Sources:

- Airflow arXiv DAG (daily `cs.AI` plus playbook niches)
- `family_directory_ingestion` DAG over `data/ingest_pdfs/scientific/<domain>/`
- `tools/ingest_local.py --profile scientific` for one-off files

### Operational (`operational`)

Manuals, forms, instructions, technical publications.

Sources today:

- `family_directory_ingestion` DAG over `data/ingest_pdfs/operational/<domain>/`
- `tools/ingest_local.py --profile operational` for one-off files

Local documents live in the family directory layout
`data/ingest_pdfs/<profile>/<domain>/<file>`; the directory name **is** the
domain tag. See [`local-source.md`](./local-source.md) for placement, doc-id
overrides, and the hash/adoption rules.

## FAA is not a new family

FAA is another **domain inside `operational`**.

| Document | Family | Domain tag | Doc tag |
|---|---|---|---|
| IRS Pub 596 | `operational` | `irs-2025` | `irs:p596-2025` |
| (future) FAA order | `operational` | `faa-…` | `faa:…` |

Same parse / chunk / guardrail profile; different `domains` tag.

## When to add a new family

Add a new `--profile` only when the document shape, chunking strategy, or
guardrail no longer fits `scientific` or `operational`.

| Change | Action |
|---|---|
| More IRS PDFs | Drop them in `data/ingest_pdfs/operational/irs-…/` (or a new `irs-…` subdirectory) |
| FAA manuals | New domain tag `faa-…`: `data/ingest_pdfs/operational/faa-…/` |
| Legal contracts needing clause-level chunking | Consider new family `legal` |
| Patient records needing HIPAA guardrails | Consider new family `medical` |

A new domain is a subdirectory; a new family is another entry in
`FAMILY_DIRECTORY_PROFILES` — same DAG, same index. Growing inward (new
domain) does **not** require new FastAPI apps, new Postgres tables, or a new
OpenSearch cluster.

## Tag convention

Local ingest writes **two tags** per document:

1. **Domain tag** = niche inside the family
2. **Doc tag** = that file only (`arxiv_id` string in the `papers` table)

Example:

| PDF | Family | Domain tag | Doc tag |
|---|---|---|---|
| `Methodology_to_match_distributions_of_both_househo.pdf` | `scientific` | `synthetic-population` | `ye-2009-ipu` |
| `p596.pdf` | `operational` | `irs-2025` | `irs:p596-2025` |

Query with only the domain tag → all documents in that niche.
Query with only the doc tag → that single PDF.
Passing both `domains`: ["synthetic-population", "ye-2009-ipu"]` is **OR/union**, not AND.

## Chunker notes

Both families share the same paper chunker for the MVP. Operational rule/line
chunking and family-specific guardrails are future work; mention them when
extending outward.
