# Example invocation: Graph traversal

Copy-paste into any agent runner (Cursor CLI, Claude Code, Devin, etc.).  
Process: [`PROMPT.md`](./PROMPT.md) · Acceptance: [`../specs/domain-extension/SPEC.md`](../specs/domain-extension/SPEC.md)  
Operator guide: [`../../docs/domain-extension/guide.md`](../../docs/domain-extension/guide.md)  
End-to-end onboard (ingest + daily): [`../skills/domain-extension-onboard/SKILL.md`](../skills/domain-extension-onboard/SKILL.md)

This example seeds an **algorithmic graph traversal / graph search** niche
(BFS, DFS, shortest path, reachability, process-graph traversal). Discovery and
ingest go through **arXiv** via `tools/extend_domain.py`.

Related: [`EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md`](./EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md)
(keep niches separate; combine at query time with
`"domains": ["knowledge-graphs", "graph-traversal"]` when needed).

---

## Create or refine the graph-traversal playbook

The repo ships `domains/graph-traversal.yaml`. Use this prompt to **create or
refine** it against the SPEC:

```text
Follow agentic-playbooks/domain-extension/PROMPT.md and satisfy
agentic-playbooks/specs/domain-extension/SPEC.md to create or refine the domain
playbook agentic-playbooks/domain-extension/domains/graph-traversal.yaml
for my research niche (algorithmic graph traversal / graph search — BFS, DFS,
shortest path, reachability, process-graph traversal; do not merge into
knowledge-graphs unless the SPEC clearly requires a single niche).

Seed paper title:
Extracting ODRL Policies from Business Process Models: A Graph Traversal
Approach to Compliance-by-Extraction

Abstract:
Organisations maintain large corpora of process models expressed in the Business
Process Model and Notation (BPMN), yet the normative content encoded in those
models, the obligations, permissions, and prohibitions that govern participant
behaviour, remains inaccessible to policy infrastructure. The Open Digital
Rights Language (ODRL) is the emerging lingua franca of machine-readable policy,
but authoring ODRL at scale is slow, expert-intensive work, and generation by
large language models introduces well-documented risks of structural invalidity.
We present a pipeline that resolves this gap by extracting ODRL policies
automatically from BPMN XML, grounded in the observation that BPMN control flow
encodes deontic modalities by construction. The pipeline traverses the BPMN
process graph, classifies each task as an odrl:Duty or odrl:Permission via a
reachability check, and introduces a novel treatment of intermediate catch
events as odrl:Prohibition rules with lifting constraints, capturing waiting
semantics that prior approaches have dropped. The result is a
compliance-by-extraction approach in which auditable, interoperable ODRL
policies are derived directly from the process models organisations already
maintain.

Keywords: graph traversal, process graph, reachability, breadth-first search,
depth-first search, shortest path, graph search, BPMN, ODRL

Notes:
- Domain id/name by research niche: graph-traversal — not a vendor/tool name.
- Prefer quoted phrases (all:"graph traversal", all:"breadth-first search", …).
- Exclude noisy categories (cs.RO locomotion, astro-ph*) when dry-runs flood.
- Keep distinct from knowledge-graphs (KG embeddings / R-GCN / link prediction).
- End with the dry-run command for tools/extend_domain.py (no full ingest unless I ask).
```

Expected dry-run after the agent finishes:

```bash
uv run python tools/extend_domain.py \
  --playbook graph-traversal --max-results 20 --dry-run
```

## Full onboard (ingest + daily Airflow)

Prefer the onboard skill instead of only this EXAMPLE when you want production
wiring:

```text
Follow agentic-playbooks/skills/domain-extension-onboard/SKILL.md

Domain id: graph-traversal
Seeds:
- title: Extracting ODRL Policies from Business Process Models: A Graph Traversal Approach to Compliance-by-Extraction
  abstract: <paste abstract>

ingest: yes
daily: yes
council: yes
max_results: 20
write_example_invocation: yes
```

Manual ingest (when you ask for it) tags papers with `domains=["graph-traversal"]`:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://ara_user:ara_password@localhost:5432/ara_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/extend_domain.py \
  --playbook graph-traversal --max-results 20 --index-delay 2
```

Then search only that niche:

```bash
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are common graph traversal algorithms BFS DFS?",
    "size": 5,
    "use_hybrid": true,
    "domains": ["graph-traversal"]
  }'
```

Ask-agentic example:

```bash
curl -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "can you explain me what is graph traversal algorithm used commonly for?",
    "top_k": 3,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["graph-traversal"]
  }'
```
