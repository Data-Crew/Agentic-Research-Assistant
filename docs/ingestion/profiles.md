# Profile families

What a profile family is, how it differs from a domain, and when to add a new
family instead of a new domain tag.

## Two families now

| Family | What | Origin today | Example domains | Chunker |
|---|---|---|---|---|
| `scientific` | Papers / methods | Airflow **and** local PDF | `cs-ai`, `synthetic-population`, `knowledge-graphs` | Existing paper chunker |
| `operational` | Forms, instructions, publications | **Local PDF only** (DAG later) | `irs-2025`, later `faa-…` | Paper chunker as MVP; rule/line chunking is future |

### Scientific (`scientific`)

Research literature for algorithm / feature work: IPF/IPU, copulas, KDE,
knowledge graphs as literature, attention, etc.

Sources:

- Airflow arXiv DAG (daily `cs.AI` plus playbook niches)
- `tools/ingest_local.py --profile scientific`

### Operational (`operational`)

Manuals, forms, instructions, technical publications.

Sources today:

- `tools/ingest_local.py --profile operational`

An Airflow DAG is allowed later, but is not promised. Document the current
state: local PDFs only.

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
| More IRS PDFs | New domain tag `irs-…` inside `operational` |
| FAA manuals | New domain tag `faa-…` inside `operational` |
| Legal contracts needing clause-level chunking | Consider new family `legal` |
| Patient records needing HIPAA guardrails | Consider new family `medical` |

Growing inward (new domain) does **not** require new FastAPI apps, new Postgres
tables, or a new OpenSearch cluster.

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
