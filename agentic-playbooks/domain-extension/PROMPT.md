# Domain Extension Prompt (Scientific Bibliography)

Expand the Paper Curator corpus into a **specific scientific domain**, starting
from a seed paper, abstract, or research question.

> Acceptance criteria: [`../specs/domain-extension/SPEC.md`](../specs/domain-extension/SPEC.md).  
> How to *invoke* (direct chat, loop / council / **onboard** skills):  
> [`docs/domain-extension/guide.md`](../../docs/domain-extension/guide.md) and [`../skills/`](../skills/).  
> End-to-end onboard (seeds → optional ingest + daily Airflow):  
> [`../skills/domain-extension-onboard/SKILL.md`](../skills/domain-extension-onboard/SKILL.md).  
> Copy-paste examples:  
> [`EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md`](./EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md),  
> [`EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md`](./EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md),  
> [`EXAMPLE-INVOCATION-GRAPH-TRAVERSAL.md`](./EXAMPLE-INVOCATION-GRAPH-TRAVERSAL.md).  

> This file only defines the **process** — tool-agnostic, no vendor UI steps.

## Goal

Produce or refine a domain YAML at:

`agentic-playbooks/domain-extension/domains/<id>.yaml`

that satisfies the SPEC. Validate with `tools/extend_domain.py` (dry-run before
full ingest).

## Inputs

1. Seed paper title
2. Abstract and/or introduction excerpts
3. Optional keywords from the user
4. Optional exclusions (categories / false-positive fields)
5. Whether daily Airflow should also keep `cs.AI` (`daily_with_cs_ai`)

## Process

1. Extract **core phrases** (multi-word technical terms) from the seed
   (algorithms, methods, application area).
2. Extract discriminative single terms.
3. Drop generic tokens used alone (`learning`, `model`, `network`, `update`).
4. Prefer arXiv quoted phrases: `all:"iterative proportional updating"`.
5. Add `exclude_categories` when a phrase collides with another field
   (e.g. `population synthesis` vs `astro-ph*`).
6. Write/update `domains/<id>.yaml` from `domains/_template.yaml`.
7. Dry-run:

```bash
uv run python tools/extend_domain.py --playbook <id> --max-results 10 --dry-run
```

8. Review titles against the SPEC dry-run gates. Tighten `include_any` /
   exclusions if noisy.
9. Ingest only when dry-run acceptance passes (host-local DB/OpenSearch URLs when
   running outside Docker — see operator docs):

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/extend_domain.py \
  --playbook <id> --max-results 10 --index-delay 2
```

10. Before claiming done, walk the SPEC definition of done.

## Reference example

`domains/synthetic-population.yaml` — structure reference only, not a required niche.
