# Hybrid search example queries (`POST /api/v1/hybrid-search/`)

Concepts (BM25, vectors, RRF, filters): [`concepts.md`](./concepts.md).

A glossary of **example search queries** for retrieval-only hybrid search (BM25 +
vectors). Use them in Swagger ([`/docs`](http://localhost:8000/docs) →
**POST /api/v1/hybrid-search/**), `curl`, or OpenSearch debugging.

Ready-to-paste JSON: [Quick Swagger templates](#quick-swagger-templates-post-apiv1hybrid-search).

Unlike [`example-queries.md`](../linear-rag/example-queries.md) (natural-language
**questions** for `/ask`), hybrid search works best with **keyword phrases** and
technical terms that appear in paper titles and chunks.

Related: [`paper-curator-guide.md`](../paper-curator-guide.md) · [`guide.md`](../domain-extension/guide.md) · [`opensearch-queries.md`](./opensearch-queries.md) · [`feedback-example-queries.md`](../agentic-rag/feedback-example-queries.md) (full eval pipeline)

---

## How to use

1. Pick a query below (or combine 2–4 niche terms).
2. Set `"domains"` to the corpus you ingested.
3. Inspect **`hits[]`**: `title`, `chunk_text`, `score`, `highlights`, `search_mode`.
4. If retrieval looks good, reuse the same `query` + `domains` on **`POST /api/v1/ask`**.

**Minimal body:**

```json
{
  "query": "<keywords or short phrase>",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "domains": ["cs-ai"]
}
```

| Field | Meaning |
|---|---|
| `query` | Free-text search (keywords > long questions) |
| `size` | Max chunk hits (1–100) |
| `use_hybrid` | BM25 + vector; `false` = BM25 only |
| `domains` | Corpus niche filter (`cs-ai`, `synthetic-population`, `knowledge-graphs`) |
| `categories` | Optional arXiv category filter |
| `latest_papers` | `true` = sort by date, not relevance |

| `domains` value | When to use |
|---|---|
| `["cs-ai"]` | Daily Airflow / general CS.AI stream |
| `["synthetic-population"]` | IPF / IPU / census / microsimulation backfill |
| `["knowledge-graphs"]` | KG embeddings / GNN / link prediction backfill |
| *(omit)* | Full mixed index (daily + all domain extends) |

**Workflow we tested:** run hybrid-search first → judge `hits` → then `/ask` with the
same query if chunks look on-topic.

---

## Generic AI (`domains: ["cs-ai"]`)

### Transformers & attention

- `transformer self attention mechanism`
- `multi-head attention scaled dot product`
- `positional encoding transformer architecture`

### RAG & retrieval

- `retrieval augmented generation grounding`
- `dense passage retrieval hybrid search`
- `chunking strategy long documents embeddings`

### Agents & LLMs

- `tool use language model agents`
- `chain of thought reasoning prompting`
- `parameter efficient fine tuning LoRA`

### Embeddings & search modes

- `semantic search vector BM25 fusion`
- `embedding model query document similarity`
- `reranking cross encoder retrieval`

---

## Synthetic population (`domains: ["synthetic-population"]`)

Requires ingest: `extend_domain.py --playbook synthetic-population`.

### Core methods (from our dry-runs / playbook)

- `iterative proportional updating synthetic population`
- `iterative proportional fitting census marginals`
- `IPU household person attributes matching`
- `population synthesis microsimulation census`

### Algorithms & constraints

- `synthetic population generator marginal distributions`
- `household level person level joint distribution`
- `weighted reallocation population synthesis algorithm`
- `block group spatial synthetic population`

### Related application context

- `activity based microsimulation synthetic agents`
- `census survey marginals demographic attributes`
- `agent based modeling synthetic population`

---

## Knowledge graphs (`domains: ["knowledge-graphs"]`)

Requires ingest: `extend_domain.py --playbook knowledge-graphs`.

### Core methods (from our dry-runs / playbook)

- `relational graph convolutional network link prediction`
- `knowledge graph embedding link prediction`
- `knowledge base completion multi-relational`
- `R-GCN entity classification`

### Models & tasks

- `graph neural network knowledge graph completion`
- `RotatE relational rotation complex space`
- `transductive inductive link prediction knowledge graph`
- `multi-hop reasoning knowledge graph`

### Exploratory / applied

- `interactive knowledge graph network analysis`
- `knowledge graph question answering information extraction`
- `graph embedding relational triples entities`

---

## Quick Swagger templates (`POST /api/v1/hybrid-search/`)

Open [http://localhost:8000/docs](http://localhost:8000/docs) → expand
**`POST /api/v1/hybrid-search/`** → **Try it out** → paste JSON → **Execute**.

### Generic AI — transformers

```json
{
  "query": "transformer attention mechanism self-attention",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "categories": ["cs.AI", "cs.LG"],
  "domains": ["cs-ai"]
}
```

### Generic AI — RAG / hybrid retrieval

```json
{
  "query": "retrieval augmented generation hybrid search embeddings",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "domains": ["cs-ai"]
}
```

### Synthetic population — IPU / census

```json
{
  "query": "iterative proportional updating synthetic population household person attributes",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "domains": ["synthetic-population"]
}
```

### Synthetic population — IPF / microsimulation

```json
{
  "query": "iterative proportional fitting census marginals population synthesis microsimulation",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "domains": ["synthetic-population"]
}
```

### Knowledge graphs — R-GCN / link prediction

```json
{
  "query": "R-GCN link prediction relational graph convolutional knowledge graph",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "domains": ["knowledge-graphs"]
}
```

### Knowledge graphs — embeddings & completion

```json
{
  "query": "knowledge graph embedding knowledge base completion multi-relational",
  "size": 5,
  "use_hybrid": true,
  "latest_papers": false,
  "domains": ["knowledge-graphs"]
}
```

### Compare modes — BM25 only (same query)

```json
{
  "query": "graph neural network knowledge graph link prediction",
  "size": 5,
  "use_hybrid": false,
  "domains": ["knowledge-graphs"]
}
```

**Read the response:** `total`, `hits[]`, `search_mode` (`hybrid`, `bm25`, or `vector`).
Toggle `use_hybrid` to compare retrieval quality.

---

## Quick `curl` templates

**Generic AI:**

```bash
curl -s -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "transformer attention mechanism",
    "size": 5,
    "use_hybrid": true,
    "domains": ["cs-ai"]
  }' | jq '.hits[] | {title, score, search_mode}'
```

**Synthetic population:**

```bash
curl -s -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "iterative proportional updating synthetic population",
    "size": 5,
    "use_hybrid": true,
    "domains": ["synthetic-population"]
  }' | jq '.hits[] | {title, score, search_mode}'
```

**Knowledge graphs:**

```bash
curl -s -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "R-GCN link prediction knowledge graph embedding",
    "size": 5,
    "use_hybrid": true,
    "domains": ["knowledge-graphs"]
  }' | jq '.hits[] | {title, score, search_mode}'
```

---

## If hits are empty or off-topic

1. `GET /api/v1/health` — stack up?
2. Wrong niche? Add or fix `"domains": ["<playbook-id>"]`.
3. Missing literature? `tools/extend_domain.py --playbook <id> --dry-run` then ingest.
4. Old papers untagged? `tools/tag_domains.py` (see [`guide.md`](../domain-extension/guide.md)).
5. Deeper index inspection: [`opensearch-queries.md`](./opensearch-queries.md).
6. Retrieval OK but answer weak? Full eval pipeline: [`feedback-example-queries.md`](../agentic-rag/feedback-example-queries.md).
