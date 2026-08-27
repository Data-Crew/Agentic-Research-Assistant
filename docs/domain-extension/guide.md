# Domain Extension

How to expand the Paper Curator beyond the default daily `cs.AI` stream into a
custom bibliographic niche.

This guide is the **operator-facing** counterpart of
[`agentic-playbooks/domain-extension/`](../../agentic-playbooks/domain-extension/).
Playbooks and skills are agent-agnostic; use any coding agent or edit YAML by hand.

## How the pieces fit together

```text
agentic-playbooks/
├── specs/domain-extension/SPEC.md   ← acceptance: what “done” means
├── domain-extension/
│   ├── PROMPT.md                    ← process: draft a domain from a seed
│   ├── EXAMPLE-INVOCATION-*.md       ← copy-paste demo prompts
│   └── domains/
│       ├── _template.yaml
│       └── <id>.yaml
└── skills/
    ├── domain-extension-loop/       ← iterate until SPEC dry-run gates pass
    ├── domain-extension-council/    ← review against SPEC before ingest
    └── domain-extension-onboard/    ← end-to-end: seeds → ingest → daily (opt-in)

tools/extend_domain.py               ← CLI: load YAML → arXiv → Postgres/OpenSearch
tools/inspect_db.py                  ← quick paper listing (not a SQL shell)

docs/domain-extension/guide.md             ← this file (invocation + ops)
```

| Asset | Purpose |
|---|---|
| `specs/domain-extension/SPEC.md` | YAML + dry-run + ingest **acceptance** |
| `domain-extension/PROMPT.md` | Bibliographic extension **procedure** (no vendor UI) |
| `domain-extension/domains/*.yaml` | Stored query + seed provenance for `extend_domain.py` |
| `skills/domain-extension-*` | How an agent should **run** that procedure (loop / council / onboard) |
| `tools/extend_domain.py` | Dry-run / fetch / parse / index |
| Postgres `papers` | Shared store (daily DAG + domain extend) |
| OpenSearch `arxiv-papers-chunks` | Retrievable chunks for search/ask |

Flow:

```text
Seed paper(s)
  → PROMPT.md (+ loop / onboard skill), judged by SPEC.md
  → domains/<id>.yaml
  → tools/extend_domain.py --playbook <id>
  → Postgres + OpenSearch
  → /hybrid-search and /ask
  → (onboard only, opt-in) ARXIV__DAILY_DOMAIN_PLAYBOOKS + EXAMPLE-INVOCATION
```

---

## How to invoke the domain-extension prompt

`PROMPT.md` defines **what** to produce. Invocation belongs here (and in skills).

### Option A — Direct (one shot)

In any agent chat, attach or paste the prompt (and optionally the SPEC) and seed.

**Worked examples:**
- Synthetic populations: [`EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md`](../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md)
- Knowledge graphs: [`EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md`](../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md)
- Graph traversal: [`EXAMPLE-INVOCATION-GRAPH-TRAVERSAL.md`](../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-GRAPH-TRAVERSAL.md)

Minimal template:

```text
Follow agentic-playbooks/domain-extension/PROMPT.md and satisfy
agentic-playbooks/specs/domain-extension/SPEC.md to create or refine a domain
playbook for my research niche.

Seed paper title:
<TITLE>

Abstract:
<ABSTRACT>

Notes:
- Domains should be named by the research niche, not a vendor or tool.
- Write agentic-playbooks/domain-extension/domains/<id>.yaml from _template.yaml
- End with the dry-run command for tools/extend_domain.py
```

### Option B — Loop skill (iterate until dry-run is clean)

```text
Follow agentic-playbooks/skills/domain-extension-loop/SKILL.md
with seed: <title + abstract + constraints>.
Keep refining the domain YAML and dry-run until titles are on-topic;
stop when two consecutive dry-runs look stable.
```

If your agent runner supports recurring turns, schedule the same instruction every
N minutes; the skill protocol is the same regardless of product.

### Option C — Council skill (review before ingest)

```text
Follow agentic-playbooks/skills/domain-extension-council/SKILL.md for playbook
<id>. Run a fresh dry-run, then council-review before I ingest.
```

### Option D — Onboard skill (seeds → dry-run → optional ingest + daily)

Use when you want **one chat** to create the niche from seed paper(s), validate
dry-runs, optionally ingest, wire Airflow daily niches, and write an
`EXAMPLE-INVOCATION-*.md`. Full protocol:
[`domain-extension-onboard/SKILL.md`](../../agentic-playbooks/skills/domain-extension-onboard/SKILL.md).

**Defaults are safe:** ingest and daily are **off** unless you set them to `yes`.

```text
Follow agentic-playbooks/skills/domain-extension-onboard/SKILL.md

Domain id: <id>
Seeds:
- title: <TITLE>
  abstract: <ABSTRACT>

ingest: no
daily: no
```

Full onboard example:

```text
Follow agentic-playbooks/skills/domain-extension-onboard/SKILL.md

Domain id: graph-traversal
Seeds:
- title: <TITLE>
  abstract: <ABSTRACT>

ingest: yes
daily: yes
council: yes
max_results: 10
write_example_invocation: yes
```

Prefer onboard over only pasting an `EXAMPLE-INVOCATION-*.md` when the goal is
production onboarding (DB + daily), not a teaching demo.

### Option E — Edit YAML yourself

```bash
cp agentic-playbooks/domain-extension/domains/_template.yaml \
   agentic-playbooks/domain-extension/domains/my-domain.yaml
```

Fill `seed.*` and `arxiv.include_any`, then dry-run (below).

---

## Quick start (CLI)

```bash
# List domains
uv run python tools/extend_domain.py --list-playbooks

# Preview arXiv matches (no DB)
uv run python tools/extend_domain.py \
  --playbook <id> --max-results 10 --dry-run

# Show resolved query
uv run python tools/extend_domain.py \
  --playbook <id> --show-query

# Full ingest from the host
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/extend_domain.py \
  --playbook <id> \
  --max-results 10 \
  --index-delay 2
```

| Where you run | Postgres host | OpenSearch host |
|---|---|---|
| Inside containers | `postgres` | `http://opensearch:9200` |
| Host (`uv run`) | `localhost` | `http://localhost:9200` |

`.env` often uses Docker DNS names (`postgres`, `opensearch`). From the host you
**must** override as above, or tools fail with “could not translate host name
`postgres`”.

Included example playbooks: `synthetic-population`, `knowledge-graphs`,
`graph-traversal`. Use them as structure references for any niche.

---

## Isolate search by domain (`domains` filter)

Daily Airflow ingest and every `extend_domain.py --playbook <id>` run share one
Postgres table and one OpenSearch index. To keep hybrid-search / ask from mixing
niches, papers carry a **`domains`** JSON tag list:

| Source | Tag written on ingest |
|---|---|
| Airflow daily **cs-ai** stream | `cs-ai` |
| Airflow daily niche streams (default on) | Playbook id (`synthetic-population`, `knowledge-graphs`, `graph-traversal`, …) |
| `extend_domain.py --playbook synthetic-population` | `synthetic-population` |
| `extend_domain.py --playbook knowledge-graphs` | `knowledge-graphs` |
| `extend_domain.py --playbook graph-traversal` | `graph-traversal` |

**Daily niches** are controlled by `ARXIV__DAILY_DOMAIN_PLAYBOOKS` (comma-separated;
empty disables). One-off override: Trigger DAG conf `domain_playbooks`.

Step-by-step on/off (`.env` + restart vs Trigger conf):
[`../airflow-dag/concepts.md`](../airflow-dag/concepts.md) § Turn extended domains on / off.

Use `extend_domain.py` for dry-runs, historical backfills, or playbooks not on the
daily list.

### Search / ask with a domain filter

```bash
# Only synthetic-population literature
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "IPU census household attributes",
    "size": 5,
    "use_hybrid": true,
    "domains": ["synthetic-population"]
  }'

# Only knowledge-graphs literature
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "R-GCN link prediction",
    "size": 5,
    "use_hybrid": true,
    "domains": ["knowledge-graphs"]
  }'

# Only graph-traversal literature
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are common graph traversal algorithms BFS DFS?",
    "size": 5,
    "use_hybrid": true,
    "domains": ["graph-traversal"]
  }'

# Daily cs.AI stream
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "transformers self attention",
    "size": 5,
    "use_hybrid": true,
    "domains": ["cs-ai"]
  }'
```

`/api/v1/ask` and `/api/v1/ask-agentic` accept the same `domains` field.

Omit `domains` to search the **entire** mixed corpus (previous behaviour).

### Backfill tags on papers already ingested

Restart the API once so OpenSearch gets the `domains` mapping (or call
`setup_indices`). Then:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/tag_domains.py \
  --domain synthetic-population --search "synthetic population" --sync-opensearch

POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/tag_domains.py \
  --domain cs-ai --untagged-only --sync-opensearch
```

`--sync-opensearch` patches the `domains` field on existing chunks (fast).  
Use `--reindex` only if chunks are missing and you need a full embed pass.

---

## inspect_db outputs

`tools/inspect_db.py` is a thin helper over the shared `papers` table. That table
holds **both** daily Airflow ingest (`cat:cs.AI` by default) **and** every domain
extension run — so a global `--list` mixes niches. Prefer `--search` (or `psql`)
when you care about one domain.

Always set `POSTGRES_DATABASE_URL` to `localhost` when running on the host.

### Useful commands

```bash
# Counts + recent rows (mixed corpus)
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
uv run python tools/inspect_db.py --summary --list --limit 15

# Focus on your domain (pick phrases from your YAML include_any)
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
uv run python tools/inspect_db.py --search "synthetic population"

POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
uv run python tools/inspect_db.py --search "microsimulation" --limit 30

# One paper by arXiv id
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
uv run python tools/inspect_db.py --arxiv-id 0909.2505
```

| Flag | Use when |
|---|---|
| `--summary` | Quick health: totals / PDF-processed / with text |
| `--list` | Latest papers (all sources mixed) |
| `--search "…"` | Domain-focused title/abstract ILIKE filter |
| `--arxiv-id` | Confirm a specific paper landed |
| `--limit N` | Cap rows for `--list` / `--search` |

Swap the search string for phrases from **your** domain YAML
(`include_any` / seed keywords), not only the example above.

---

## Inspect PostgreSQL interactively (`psql`)

For a real SQL shell (list tables, ad-hoc queries), use **`psql`** in the
Postgres container. PostgreSQL does **not** use MySQL’s `SHOW TABLES` — use `\dt`.

```bash
docker exec -it ara-postgres psql -U ara_user -d ara_db
```

If the container name differs: `docker ps | grep postgres`.

### Useful `psql` meta-commands

```text
\dt                          -- list tables
\d papers                    -- describe papers
\dt+                         -- tables with sizes
\x                           -- expanded row display
\q                           -- quit
```

### Example SQL (generic patterns)

```sql
SELECT COUNT(*) FROM papers;

SELECT arxiv_id, LEFT(title, 80) AS title, pdf_processed,
       COALESCE(LENGTH(raw_text), 0) AS text_len, created_at
FROM papers
ORDER BY created_at DESC
LIMIT 20;

-- replace patterns with phrases from your domain
SELECT arxiv_id, LEFT(title, 100) AS title, categories
FROM papers
WHERE title ILIKE '%your phrase%'
   OR abstract ILIKE '%another phrase%'
ORDER BY created_at DESC
LIMIT 30;

SELECT arxiv_id, LEFT(title, 80), pdf_processed
FROM papers
WHERE pdf_processed = false
ORDER BY created_at DESC;
```

### One-shot from the host

```bash
docker exec -it ara-postgres psql -U ara_user -d ara_db -c '\dt'

docker exec -it ara-postgres psql -U ara_user -d ara_db -c \
  "SELECT COUNT(*) FROM papers;"
```

---

## Verify retrieval after extending a domain

Swagger `POST /api/v1/hybrid-search/` with a query built from your domain phrases
and the playbook id as filter:

```json
{
  "query": "<key phrases from your domain YAML>",
  "size": 5,
  "use_hybrid": true,
  "domains": ["<playbook-id>"]
}
```

OpenSearch recipes: [`opensearch-queries.md`](../hybrid-search/opensearch-queries.md).

---

## Daily Airflow (optional)

```bash
uv run python tools/extend_domain.py --playbook <id> --show-query
```

Put the result into `.env` as `ARXIV__SEARCH_QUERY=(cat:cs.AI OR …)` if you want
the daily DAG to keep CS.AI **and** catch new domain papers. Daily runs still
cover only one calendar day — use `extend_domain` for historical depth.

---

## Related docs

| Doc | Role |
|---|---|
| [`../../agentic-playbooks/README.md`](../../agentic-playbooks/README.md) | Playbooks + specs + skills layout |
| [`../../agentic-playbooks/specs/domain-extension/SPEC.md`](../../agentic-playbooks/specs/domain-extension/SPEC.md) | Domain-extension acceptance |
| [`../../agentic-playbooks/domain-extension/PROMPT.md`](../../agentic-playbooks/domain-extension/PROMPT.md) | Domain-extension process |
| [`../../agentic-playbooks/skills/`](../../agentic-playbooks/skills/) | Loop / council execution skills |
| [`../paper-curator-guide.md`](../paper-curator-guide.md) | Architecture + API walkthrough |
| [`../hybrid-search/opensearch-queries.md`](../hybrid-search/opensearch-queries.md) | OpenSearch Dev Tools |
| [`../airflow-dag/debugging.md`](../airflow-dag/debugging.md) | DAG ops |
