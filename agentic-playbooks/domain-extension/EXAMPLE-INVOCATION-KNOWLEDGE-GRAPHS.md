# Example invocation: Knowledge graphs

Copy-paste into any agent runner (Cursor CLI, Claude Code, Devin, etc.).  
Process: [`PROMPT.md`](./PROMPT.md) · Acceptance: [`../specs/domain-extension/SPEC.md`](../specs/domain-extension/SPEC.md)  
Operator guide: [`../../docs/domain-extension/guide.md`](../../docs/domain-extension/guide.md)

This example seeds a **knowledge graphs / GNN-for-KG** niche (R-GCN). Discovery
and ingest go through **arXiv** via `tools/extend_domain.py`.

Related: [`EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md`](./EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md)

---

## Create or refine the knowledge-graphs playbook

The repo ships `domains/knowledge-graphs.yaml`. Use this prompt to **create or
refine** it against the SPEC:

```text
Follow agentic-playbooks/domain-extension/PROMPT.md and satisfy
agentic-playbooks/specs/domain-extension/SPEC.md to create or refine the domain
playbook agentic-playbooks/domain-extension/domains/knowledge-graphs.yaml
for my research niche (knowledge graphs + neural/network methods on graphs;
do not invent a second overlapping domain unless the SPEC clearly requires a split).

Seed paper title:
Modeling Relational Data with Graph Convolutional Networks

Abstract:
Knowledge bases store facts about the world as relation triples between
entities, enabling applications such as question answering and information
extraction. Completing knowledge bases by predicting missing facts is a classic
challenge. In this work we introduce Relational Graph Convolutional Networks
(R-GCNs) and apply them to two standard knowledge base completion tasks: link
prediction (recovery of missing facts) and entity classification (recovery of
missing entity attributes). R-GCNs are related to a recent class of neural
networks operating on graphs, and are developed specifically to deal with highly
multi-relational data characteristic of realistic knowledge bases. We evaluate
R-GCNs on standard benchmarks for both tasks and show competitive results,
providing strong evidence that graph convolutional architectures can be
effective for modeling relational data.

Keywords: knowledge graph, knowledge base completion, graph convolutional
network, R-GCN, link prediction, graph neural network, multi-relational data

Notes:
- Domain id/name by research niche: knowledge-graphs — not a vendor/tool name.
- Prefer quoted phrases (all:"knowledge graph", all:"link prediction", …).
- Keep or tighten arxiv.include_any / exclude_categories per the SPEC dry-run gates.
- End with the dry-run command for tools/extend_domain.py (no full ingest unless I ask).
```

Expected dry-run after the agent finishes:

```bash
uv run python tools/extend_domain.py \
  --playbook knowledge-graphs --max-results 10 --dry-run
```

Ingest (when you ask for it) tags papers with `domains=["knowledge-graphs"]`:

```bash
POSTGRES_DATABASE_URL=postgresql+psycopg2://rag_user:rag_password@localhost:5432/rag_db \
OPENSEARCH__HOST=http://localhost:9200 \
uv run python tools/extend_domain.py \
  --playbook knowledge-graphs --max-results 10 --index-delay 2
```

Then search only that niche:

```bash
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "graph neural networks knowledge graph link prediction",
    "size": 5,
    "use_hybrid": true,
    "domains": ["knowledge-graphs"]
  }'
```
