# Agentic RAG example queries (`POST /api/v1/ask-agentic`)

Concepts (LangGraph, Langfuse, feedback): [`concepts.md`](./concepts.md).  
Langfuse setup (`trace_id`, API keys): [`langfuse-setup.md`](./langfuse-setup.md).

How to run and **evaluate** agentic RAG against plain `/ask`, using the same
`AskRequest` body (`query`, `top_k`, `use_hybrid`, `model`, `categories`, `domains`).

Swagger: [`/docs`](http://localhost:8000/docs) → **POST /api/v1/ask-agentic**

Related: [`example-queries.md`](../linear-rag/example-queries.md) · [`example-queries.md`](../hybrid-search/example-queries.md) · [`feedback-example-queries.md`](./feedback-example-queries.md) · [`paper-curator-guide.md`](../paper-curator-guide.md)

---

## What agentic adds (vs `/ask`)

Both endpoints share the same retrieval filters (`domains`, `categories`) and
hybrid/BM25 mode. Agentic runs a **LangGraph** loop:

```text
guardrail → retrieve → grade documents → (rewrite query → retrieve)* → answer
```

Extra response fields:

| Field | Meaning |
|---|---|
| `reasoning_steps` | Human-readable trace of agent decisions (see below) |
| `retrieval_attempts` | How many search rounds ran (rewrite loop) |
| `rewritten_query` | Present if the agent reformulated your question |
| `trace_id` | Langfuse id — use with **`POST /api/v1/feedback`** |
| `chunks_used` | Chunks actually retrieved (not always equal to `top_k`) |

**Reading `reasoning_steps`:** the first step that includes a score (e.g.
`Validated query scope (score: 85/100)`) is the **guardrail**. If that step
appears and is followed by retrieve/grade steps, the guardrail **passed** (score
≥ threshold, default 60). If the query is rejected, you get an out-of-scope
answer instead — without the usual retrieval/grading trail.

Use agentic when the question is **vague**, retrieval might fail, or you want
**transparency** + feedback. Use `/ask` when hybrid-search already looks good and
you want a **fast, predictable** answer (Redis cache on exact repeats).

---

## Recommended evaluation workflow (A/B)

For any niche, run the **same** `query` + `domains` through three steps:

### Step 1 — Retrieval only (`POST /api/v1/hybrid-search/`)

Validate chunks before paying for LLM generation. See keyword examples in
[`example-queries.md`](../hybrid-search/example-queries.md).

Check: `hits[].title`, `chunk_text`, `score`, `search_mode`.

### Step 2 — Baseline RAG (`POST /api/v1/ask`)

Same body shape as agentic (natural-language **question**). See
[`example-queries.md`](../linear-rag/example-queries.md).

Compare later:

- **`answer`** — quality, grounding, hallucinations
- **`sources`** — PDF URLs; do they match the niche?
- **`chunks_used`** / **`search_mode`**

### Step 3 — Agentic RAG (`POST /api/v1/ask-agentic`)

**Same JSON body as Step 2** (copy-paste from Swagger templates below).

Compare additionally:

| Check | What to look for |
|---|---|
| `answer` | Better/worse/same vs `/ask`? |
| `sources` | Same papers or different after rewrite? |
| `reasoning_steps` | Guardrail pass? Graded relevant? |
| `retrieval_attempts` | `2+` → agent struggled; read `rewritten_query` |
| `rewritten_query` | Did the rewrite help or drift off-topic? |

### Step 4 — Feedback (optional)

If `trace_id` is present, rate the agentic run:
[`feedback-example-queries.md`](./feedback-example-queries.md).

---

## Worked A/B example: knowledge graphs (live run)

Same body on **`POST /api/v1/ask`** and **`POST /api/v1/ask-agentic`**:

```json
{
  "query": "How can you turn a network into an interactive knowledge graph to discover hidden patterns?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["knowledge-graphs"]
}
```

Both returned **200**, `chunks_used: 3`, `search_mode: hybrid`, and the **same three
sources** (order differed):

| Paper (arXiv) | Role in niche |
|---|---|
| `2102.07200` | KG embedding + GCN with relation-aware attention |
| `2310.14866` | KG embeddings and GNNs (Web of Things) |
| `2210.08119` | Survey on KG-based methods |

### Step 3 comparison (agentic vs `/ask`)

| Check | `/ask` | `/ask-agentic` | Interpretation |
|---|---|---|---|
| **`answer`** | Short paragraph proposing generic “graph-based QA / dialogue” and ML clustering — **little use of retrieved KG/GNN content** | Longer answer anchored in **GNNs, KGE, relation-aware attention**, link prediction, and the retrieved papers (esp. `2102.07200`) | **Agentic better** for this run: stays closer to indexed literature; `/ask` drifts toward plausible but under-grounded UX ideas |
| **`sources`** | `2102.07200`, `2310.14866`, `2210.08119` | Same three PDFs (different order) | **Same retrieval footprint** — quality gap is mostly **generation**, not search |
| **`reasoning_steps`** | *(not returned)* | `Validated query scope (score: 85/100)` → `Retrieved documents (1 attempt(s))` → `Graded documents (1 relevant)` → `Generated answer from context` | Guardrail accepted the question; **one retrieval round** was enough; grading passed before answer |
| **`retrieval_attempts`** | N/A | `1` | No rewrite loop — first search was sufficient (`rewritten_query: null`) |
| **`rewritten_query`** | N/A | `null` | Original wording was clear enough; agent did **not** need to reformulate |

**Takeaway:** with identical chunks and sources, agentic produced a **more paper-grounded**
answer (methods, tasks, citations). `/ask` can still sound reasonable while under-using
the same chunks — use this A/B when you care about **grounding**, not only latency.

**Caveats from this run:**

- Agentic answer repeats the same citation block and mentions libraries (PyTorch Geometric)
  that may not appear verbatim in chunks — still spot-check claims.
- `trace_id` was `null` (Langfuse off or trace not exported) — skip feedback unless enabled.

### `/ask` response (excerpt)

> …utilize interaction models such as graph-based question-answering systems… users
> presented with nodes and edges… clustering or topic modeling…

Generic interactive-KG narrative; weak tie to GNN/KGE papers in `sources`.

### `/ask-agentic` response (excerpt)

> …leverage Graph Neural Networks (GNNs) and Knowledge Graph Embeddings (KGEs)…
> relation-aware attention… link prediction… Nasrullah et al. (`2102.07200`)…

Aligns with titles/chunks from the `knowledge-graphs` domain backfill.

---

## Quick Swagger templates (`POST /api/v1/ask-agentic`)

Open **Try it out** → paste → **Execute**.

### Generic AI (`domains: ["cs-ai"]`)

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

### Synthetic population

```json
{
  "query": "How does iterative proportional updating match both household and person attributes in synthetic populations?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

### Knowledge graphs

```json
{
  "query": "How can you turn a network into an interactive knowledge graph to discover hidden patterns?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["knowledge-graphs"]
}
```

### Graph traversal (`domains: ["graph-traversal"]`)

Use the playbook id **`graph-traversal`** (not `cs.AI`). Distinct from
`knowledge-graphs` (KG embeddings / R-GCN); combine both only when the question
bridges niches.

**Retrieval check** (`POST /api/v1/hybrid-search/`):

```json
{
  "query": "What are common graph traversal algorithms BFS DFS?",
  "size": 5,
  "use_hybrid": true,
  "domains": ["graph-traversal"]
}
```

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

**Agentic ask** (`POST /api/v1/ask-agentic`) — same `domains` field:

```json
{
  "query": "can you explain me what is graph traversal algorithm used commonly for?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["graph-traversal"]
}
```

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "can you explain me what is graph traversal algorithm used commonly for?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["graph-traversal"]
}'
```

### Cross-domain: synthetic population + knowledge graphs

Pass more than one playbook id in `domains` — retrieval is an **OR** over those
tags (chunks tagged with either niche). Useful when the question bridges domains,
e.g. using a KG representation to guide population synthesis.

```json
{
  "query": "Can I use a demographic group of parameters defined within a demographic_model.yaml and use it as the demographic model step defined in knowledge graph to bootstrap this knowledge and synthesize populations with specific demographic structures? (e.g. aged populations)",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population", "knowledge-graphs"]
}
```

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "Can I use a demographic group of parameters defined within a demographic_model.yaml and use it as the demographic model step defined in knowledge graph to bootstrap this knowledge and synthesize populations with specific demographic structures? (e.g. aged populations)",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population", "knowledge-graphs"]
}'
```

Observed live run (200, `chunks_used: 3`, `search_mode: hybrid`):

| Field | Value |
|---|---|
| `sources` | `2408.09407` (VEPS population synthesis), `2008.11660` (Australian census synthpop) |
| `reasoning_steps` | `Validated query scope (score: 90/100)` → `Retrieved documents (1 attempt(s))` → `Graded documents (1 relevant)` → `Generated answer from context` |
| `retrieval_attempts` | `1` (`rewritten_query: null`) |
| `trace_id` | present (e.g. `7f1c662c8d8c75f8412fd7178a8fc379`) — feedback-ready |

Note the synthesis: retrieval found population-synthesis papers; the KG side of
the question was answered from general model knowledge rather than KG-domain
chunks. If you need actual KG literature cited, broaden `top_k` or sharpen the
`query` toward KG terms (embeddings, graph schema, relation types).

---

## Combining domains (multi-domain retrieval)

The default daily domain tag is **`cs-ai`** (all papers from the daily `cs.AI`
stream). Any `domains` list is an **OR**: chunks tagged with *any* of the listed
ids are eligible. Rule of thumb:

| Question type | Suggested `domains` |
|---|---|
| One niche only | `["synthetic-population"]`, `["knowledge-graphs"]`, or `["graph-traversal"]` |
| Bridges two niches | e.g. `["synthetic-population", "knowledge-graphs"]` or `["knowledge-graphs", "graph-traversal"]` |
| Method from generic AI applied to a niche | `["cs-ai", "<niche>"]` |
| Broad exploration / unsure | `["cs-ai", "synthetic-population", "knowledge-graphs", "graph-traversal"]` or omit `domains` |

More ids = larger candidate pool, but ranking still picks the most relevant
chunks; if off-topic chunks creep in, tighten the `query` or drop a domain.

### KG + generic AI (`cs-ai`) — usage recommendations

Useful when the question asks **how to use or apply** KG tooling/methods, since
`cs-ai` holds the generic ML literature (agents, LLM methods, RAG) that may
complement the KG niche papers.

```json
{
  "query": "How can I use Graphify to convert tabular data and text into a knowledge graph for exploring relations between entities?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["knowledge-graphs", "cs-ai"]
}
```

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "How can I use Graphify to convert tabular data and text into a knowledge graph for exploring relations between entities?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["knowledge-graphs", "cs-ai"]
}'
```

Note: **Graphify** (the tool) is not indexed in this corpus — expect KG-method
papers plus generic AI papers, and treat tool-specific claims as model
knowledge. Check `sources` to see which domain actually contributed.

### All three domains — open-ended exploration

```json
{
  "query": "What methods connect graph-based knowledge representations with synthetic population generation?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["cs-ai", "synthetic-population", "knowledge-graphs"]
}
```

---

## Example response shape

```json
{
  "query": "How does iterative proportional updating match both household and person attributes in synthetic populations?",
  "answer": "...",
  "sources": ["https://arxiv.org/pdf/....pdf"],
  "chunks_used": 3,
  "search_mode": "hybrid",
  "reasoning_steps": [
    "Validated query scope (score: 85/100)",
    "Retrieved documents (1 attempt(s))",
    "Graded documents (1 relevant)",
    "Generated answer from context"
  ],
  "retrieval_attempts": 1,
  "rewritten_query": null,
  "trace_id": "abc123-def456-..."
}
```

If `retrieval_attempts` > 1, inspect `rewritten_query` and re-run Step 1 with
that string in hybrid-search to see if retrieval improved.

---

## Example questions by niche

Reuse wording from [`example-queries.md`](../linear-rag/example-queries.md); agentic
benefits most from **under-specified** phrasing:

### Generic AI

- What are transformers and why does attention matter?
- Explain RAG vs fine-tuning in plain terms.
- ML stuff about agents and tools *(intentionally vague — tests rewrite)*

### Synthetic population

- How does IPU work for census populations?
- IPF vs IPU for household and person matching?
- Synthetic population from marginals *(vague)*

### Knowledge graphs

- R-GCN and link prediction on multi-relational graphs?
- How to build an interactive knowledge graph from a network?
- KG completion vs embedding models *(comparative)*

### Graph traversal

- What are common graph traversal algorithms used for?
- BFS vs DFS for reachability on process graphs?
- Shortest path and graph search *(vague)*

---

## Quick `curl`

```bash
curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "How can you turn a network into an interactive knowledge graph to discover hidden patterns?",
    "top_k": 3,
    "use_hybrid": true,
    "domains": ["knowledge-graphs"]
  }' | jq '{answer, sources, retrieval_attempts, reasoning_steps, trace_id}'
```

### Streaming (`POST /api/v1/ask-agentic/stream`)

Same body; the answer arrives as it is written. `-N` turns off curl's
buffering:

```bash
curl -sN -X POST 'http://localhost:8000/api/v1/ask-agentic/stream' \
  -H 'Content-Type: application/json' \
  -d '{"query": "How do IPF and IPU differ?", "domains": ["synthetic-population"]}'
```

One JSON object per `data:` line:

| Event | When |
|---|---|
| `{"step": "grade_documents"}` | A graph node starts (`guardrail`, `retrieve`, `tool_retrieve`, `grade_documents`, `rewrite_query`, `generate_answer`, `out_of_scope`) |
| `{"chunk": "IPF adjusts…"}` | A piece of the answer, while `generate_answer` writes it |
| `{"done": true, "answer": …, "citations": …, …}` | Last; the same fields as the `/ask-agentic` response. Its `answer` is the final one |
| `{"error": "LLM backend error: …"}` | The run failed after the stream started |

An empty question or an unconfigured backend gets a 422 before the stream
starts, as on `/ask-agentic`. Closing the connection stops the run.

---

## When agentic underperforms `/ask`

1. **Guardrail rejected** a valid niche question — check `reasoning_steps` for out-of-scope.
2. **Rewrite drift** — `rewritten_query` lost domain terms; tighten the original `query`.
3. **Empty index** — hybrid-search returned 0 hits; run domain backfill first.
4. **Wrong niche** — confirm `"domains": ["<playbook-id>"]` matches ingested literature.

Full pipeline + feedback: [`feedback-example-queries.md`](./feedback-example-queries.md).
