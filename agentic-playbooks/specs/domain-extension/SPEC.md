# Spec: Domain Extension (Bibliographic)

Acceptance contract for expanding the Paper Curator corpus into a scientific
niche via `agentic-playbooks/domain-extension/`.

Process: [`../../domain-extension/PROMPT.md`](../../domain-extension/PROMPT.md)  
Skills: [`../../skills/domain-extension-loop/`](../../skills/domain-extension-loop/),
[`../../skills/domain-extension-council/`](../../skills/domain-extension-council/)  
Ops: [`../../../docs/domain-extension/guide.md`](../../../docs/domain-extension/guide.md)

## Scope

In scope:

- Drafting / refining `domains/<id>.yaml`
- Validating with `tools/extend_domain.py --dry-run`
- Optional ingest + basic retrieval check

Out of scope:

- Changing FastAPI / RAG architecture
- Replacing the daily Airflow DAG (unless the operator asks for
  `ARXIV__SEARCH_QUERY` update)
- Vendor-specific agent UI steps

## Domain YAML contract

File: `agentic-playbooks/domain-extension/domains/<id>.yaml`  
Filename stem must equal `id` (e.g. `synthetic-population.yaml` → `id: synthetic-population`).

| Field | Required | Rule |
|---|---|---|
| `id` | yes | kebab-case; matches filename; niche name, not a tool/vendor |
| `name` | yes | Human-readable |
| `description` | yes | What bibliographic niche is covered |
| `seed.title` | yes | Provenance for regenerating the query later |
| `seed.abstract` | yes | Non-empty; enough to justify phrases |
| `seed.keywords` | recommended | Human-readable phrases (not necessarily arXiv syntax) |
| `seed.source` | optional | URL / arXiv id / DOI |
| `arxiv.include_any` | yes* | ≥ 1 clause unless `custom_query` is set |
| `arxiv.exclude_categories` | optional | Used when a phrase collides with another field |
| `arxiv.daily_with_cs_ai` | yes | Explicit `true` / `false` |
| `arxiv.custom_query` | optional | If set, overrides `include_any` / exclusions |

\* Either `include_any` or `custom_query` must be present.

### Query quality rules

- Prefer quoted multi-word phrases: `all:"iterative proportional updating"`.
- Do not rely on lone generics (`learning`, `model`, `network`, `update`).
- `exclude_categories` when a phrase is known to pull another discipline
  (document why in the YAML `description` or a short comment).
- `id` / `name` describe the research niche, not a single algorithm acronym alone
  unless that acronym *is* the niche.

Reference structure (not a required niche): `domains/synthetic-population.yaml`.

## Dry-run acceptance (must pass before ingest)

Command:

```bash
uv run python tools/extend_domain.py --playbook <id> --max-results 10 --dry-run
```

| Gate | Pass criteria |
|---|---|
| Loads | Playbook loads; query prints without error |
| Non-empty | ≥ 1 arXiv hit (unless the niche is truly empty — then stop and report) |
| Topical fit | Of the shown titles, **≥ ~70%** are on-niche by operator/agent judgment |
| Noise | No systematic flood from an unrelated field; if present → add exclusions / tighten phrases |
| Stability | Loop skill: two consecutive dry-runs with the same YAML look equivalently clean |

Fail → revise YAML; do not ingest.

## Ingest acceptance (when operator requests ingest)

Host overrides when not inside Docker:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db
OPENSEARCH__HOST=http://localhost:9200
```

| Gate | Pass criteria |
|---|---|
| Store | New or updated rows appear for domain papers (`inspect_db --search` or `psql`) |
| Parse | Some papers may skip PDF (page limit); that is OK if metadata stored — note skips |
| Index | Chunks exist in OpenSearch for papers that completed indexing (tolerate transient embed 429s if `--index-delay` used and retries documented) |
| Retrieve | A hybrid-search query built from domain phrases with `"domains": ["<playbook-id>"]` returns ≥ 1 on-topic hit |

## Council acceptance (when using the council skill)

Council may **Approve** only if:

1. YAML contract is satisfied
2. Dry-run gates pass
3. No open **blocker** findings remain (warn/note allowed with rationale)

Otherwise decision is **Revise** with concrete YAML edits.

## Definition of done

A domain-extension run is done when:

1. `domains/<id>.yaml` meets the YAML contract
2. Dry-run acceptance passed (and council approved, if invoked)
3. If ingest was requested: ingest + retrieve gates passed, with a short report of
   stored count, PDF skips, and a sample hybrid-search query (include `"domains": ["<id>"]`)

Hand-edited YAML (no agent) uses the same checklist.
