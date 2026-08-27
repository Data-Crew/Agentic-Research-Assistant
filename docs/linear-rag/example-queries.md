# Linear RAG example queries (`POST /api/v1/ask`)

Concepts: [`concepts.md`](./concepts.md).

A glossary of **example questions** for the RAG answer endpoint. Use them in
Swagger ([`/docs`](http://localhost:8000/docs) → **POST /api/v1/ask**), `curl`, or
any client. Ready-to-paste JSON bodies: [Quick Swagger templates](#quick-swagger-templates-post-apiv1ask).

Same questions work on **`POST /api/v1/stream`** and **`POST /api/v1/ask-agentic`**
(same `AskRequest` body, including `domains`). Agentic extras:
`reasoning_steps` / `trace_id` — see [`../agentic-rag/example-queries.md`](../agentic-rag/example-queries.md).

Related: [`../paper-curator-guide.md`](../paper-curator-guide.md) · [`../domain-extension/guide.md`](../domain-extension/guide.md) · [`../hybrid-search/example-queries.md`](../hybrid-search/example-queries.md)

---

## How to use

1. Pick a question below (or adapt the wording).
2. Set `"domains"` to the niche you ingested — or omit it to search the full mixed corpus.
3. Keep `"use_hybrid": true` when Jina embeddings are available.

**Minimal body:**

```json
{
  "query": "<your question>",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["cs-ai"]
}
```

| `domains` value | When to use |
|---|---|
| `["cs-ai"]` | Daily Airflow / general CS.AI papers |
| `["synthetic-population"]` | After `extend_domain.py --playbook synthetic-population` |
| `["knowledge-graphs"]` | After `extend_domain.py --playbook knowledge-graphs` |
| *(omit)* | Search everything indexed (may mix niches) |

**Swagger tip:** if answers look off-topic, tighten with `"domains"` and/or add
`"categories": ["cs.AI", "cs.LG"]`.

---

## Generic AI (`domains: ["cs-ai"]`)

Foundational ML / NLP / agents — fits the default daily ingest.

### Concepts & architecture

- What is the transformer architecture and why does self-attention matter?
- How does retrieval-augmented generation differ from fine-tuning a language model?
- What are the main trade-offs between dense and sparse retrieval for RAG?
- Explain chain-of-thought prompting and when it helps reasoning tasks.
- What is an agentic workflow in LLM systems and how does tool use fit in?

### Methods & practice

- How do embedding models affect semantic search quality in a RAG pipeline?
- What chunking strategies work best for long technical PDFs?
- How can hybrid search combine BM25 and vector similarity?
- What causes hallucinations in RAG and how can grounding reduce them?
- How do you evaluate retrieval quality before tuning the generator?

### Applied / survey-style

- What are recent approaches to multi-hop question answering over documents?
- How are large language models used for code generation and program repair?
- What is the role of reranking in modern retrieval pipelines?
- Compare parameter-efficient fine-tuning methods for domain adaptation.
- What safety and alignment concerns appear in deployed LLM applications?

---

## Synthetic population (`domains: ["synthetic-population"]`)

Census margins, IPF / IPU, microsimulation, population synthesis — requires domain
backfill (see [`guide.md`](../domain-extension/guide.md)).

### Methods

- What is iterative proportional fitting (IPF) and how is it used in population synthesis?
- How does iterative proportional updating (IPU) differ from standard IPF when matching household and person attributes?
- What are the main steps to generate a synthetic population from census marginal distributions?
- When should IPU be preferred over IPF for joint household–person matching?
- How do population generators draw households from a sample while matching marginals?

### Concepts & design

- What is a synthetic population in microsimulation and agent-based modeling?
- How do household-level and person-level constraints interact in population synthesis?
- What role do census block groups or small geographies play in spatial population synthesis?
- What are common validation checks after generating a synthetic population?
- How does population synthesis connect to activity-based or travel demand microsimulation?

### Applied / comparative

- Compare sample-free versus sample-based synthetic population methods.
- What are limitations of IPF when marginals are inconsistent or incomplete?
- How can survey data complement census marginals in population synthesis?
- What software or algorithm families appear most often for IPU-style population generation?
- How do demographers handle rare household types in weighted reallocation algorithms?

---

## Knowledge graphs (`domains: ["knowledge-graphs"]`)

KG embeddings, link prediction, R-GCN, multi-relational GNNs — requires domain
backfill.

### Concepts

- What is knowledge base completion and how does it relate to link prediction?
- How do knowledge graphs represent entities and relations as triples?
- What is the difference between transductive and inductive link prediction on graphs?
- Explain relational graph convolutional networks (R-GCN) for multi-relational data.
- How do graph neural networks differ from traditional knowledge graph embedding models?

### Methods & models

- What are common scoring functions for knowledge graph embedding models?
- How does RotatE model relations in complex space for link prediction?
- When are graph convolutional networks preferred over translational embedding models on KGs?
- What is multi-hop reasoning on a knowledge graph and how do GNNs support it?
- How do you handle highly multi-relational graphs where each edge type has different semantics?

### Applied / exploratory

- How can you turn a network into an interactive knowledge graph to discover hidden patterns?
- What benchmarks are used for knowledge graph link prediction (e.g. FB15k, WN18)?
- How can knowledge graph completion support question answering or information extraction?
- What are typical failure modes when applying GNNs to sparse or noisy knowledge bases?
- Compare rule-based, embedding-based, and GNN-based approaches to KG completion.

---

## Quick Swagger templates (`POST /api/v1/ask`)

Open [http://localhost:8000/docs](http://localhost:8000/docs) → expand **`POST /api/v1/ask`**
→ **Try it out** → replace the body with one JSON below → **Execute**.

Same JSON works on **`POST /api/v1/stream`** and **`POST /api/v1/ask-agentic`**.

Always set `"domains"` so niches do not mix. After changing the API image, refresh
Swagger so the schema example includes `domains`.

### Generic AI — transformers (smoke test)

```json
{
  "query": "What are transformers in machine learning?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "categories": ["cs.AI", "cs.LG"],
  "domains": ["cs-ai"]
}
```

### Generic AI — RAG / retrieval

```json
{
  "query": "What is retrieval-augmented generation and how does it reduce hallucinations?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "categories": ["cs.AI", "cs.LG"],
  "domains": ["cs-ai"]
}
```

### Synthetic population — IPU / IPF

```json
{
  "query": "How does iterative proportional updating match both household and person attributes?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

### Synthetic population — census microsimulation

```json
{
  "query": "What are the main steps to generate a synthetic population from census marginal distributions?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

### Knowledge graphs — R-GCN / link prediction

```json
{
  "query": "Explain relational graph convolutional networks (R-GCN) for multi-relational knowledge graphs",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["knowledge-graphs"]
}
```

### Knowledge graphs — interactive / applied

```json
{
  "query": "How can you turn a network into an interactive knowledge graph to discover hidden patterns?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["knowledge-graphs"]
}
```

**Read the response:** `answer`, `sources`, `chunks_used`, `search_mode`. For agentic,
use **`POST /api/v1/ask-agentic`** and check `reasoning_steps` + `trace_id`.

**If you get HTTP 500** on `/ask`: rebuild/restart `ara-api` so Langfuse v3 tracing
fixes are loaded (`docker compose up -d --build api`).

---

## Quick `curl` templates

**Generic AI (transformers):**

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What are transformers in machine learning?",
    "top_k": 3,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "categories": ["cs.AI", "cs.LG"],
    "domains": ["cs-ai"]
  }' | jq .
```

**Generic AI (RAG):**

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "What is retrieval-augmented generation and how does it reduce hallucinations?",
    "top_k": 3,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["cs-ai"]
  }' | jq .
```

**Synthetic population:**

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "How does iterative proportional updating match both household and person attributes?",
    "top_k": 3,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["synthetic-population"]
  }' | jq .
```

**Knowledge graphs:**

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "Explain relational graph convolutional networks (R-GCN) for multi-relational knowledge graphs",
    "top_k": 3,
    "use_hybrid": true,
    "model": "llama3.2:1b",
    "domains": ["knowledge-graphs"]
  }' | jq .
```

---

## If answers are empty or irrelevant

1. Confirm the stack is up: `GET /api/v1/health`
2. Check the niche was ingested: [`guide.md`](../domain-extension/guide.md) § inspect_db
3. Try **`POST /api/v1/hybrid-search/`** first — see [`example-queries.md`](../hybrid-search/example-queries.md)
4. Run domain backfill if the literature is missing: `tools/extend_domain.py --playbook <id>`
5. Backfill domain tags on old papers if needed: `tools/tag_domains.py` (see domain-extension doc)
