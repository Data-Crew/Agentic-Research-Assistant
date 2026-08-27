# Feedback & evaluation workflow

Concepts (agent + Langfuse + why feedback is a separate call):
[`concepts.md`](./concepts.md).

**First-time Langfuse setup (login, API keys, `.env`):**
[`langfuse-setup.md`](./langfuse-setup.md).

End-to-end guide: **hybrid-search → ask → ask-agentic → feedback**.

Use this when you want to judge retrieval quality, compare RAG modes, and
(optionally) record scores in **Langfuse** via **`POST /api/v1/feedback`**.

Swagger: [http://localhost:8000/docs](http://localhost:8000/docs)

Related: [`example-queries.md`](../hybrid-search/example-queries.md) · [`example-queries.md`](../linear-rag/example-queries.md) · [`example-queries.md`](./example-queries.md)

---

## Overview

| Step | Endpoint | LLM? | Purpose |
|---|---|---|---|
| 1 | `POST /api/v1/hybrid-search/` | No | See raw chunks — retrieval quality |
| 2 | `POST /api/v1/ask` | Yes | Baseline grounded answer |
| 3 | `POST /api/v1/ask-agentic` | Yes | Agent loop + `reasoning_steps` + `trace_id` |
| 4 | `POST /api/v1/feedback` | No | Score step 3 in Langfuse |

Steps 1–3 should use the **same niche** (`domains`) and compatible query text.
Step 1 uses **keywords**; steps 2–3 use the **same natural-language question**.

---

## Worked example: synthetic population (IPU)

Domain playbook: `synthetic-population` (after `extend_domain.py` ingest).

### Step 1 — Hybrid search (retrieval check)

**POST /api/v1/hybrid-search/**

```json
{
  "query": "iterative proportional updating synthetic population household person attributes",
  "size": 5,
  "use_hybrid": true,
  "domains": ["synthetic-population"]
}
```

**Evaluate:** Are `hits[].title` on-topic? Is `chunk_text` usable?

If `total` is 0 or titles are wrong → fix ingest / `domains` / query before `/ask`.

---

### Step 2 — Baseline RAG (`/ask`)

**POST /api/v1/ask**

```json
{
  "query": "How does iterative proportional updating match both household and person attributes in synthetic populations?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

**Evaluate:**

- `answer` — accurate vs chunks you saw in step 1?
- `sources` — PDF URLs from the right niche?
- `chunks_used`, `search_mode`

**No `trace_id`** on `/ask` — feedback endpoint is for agentic traces only.

---

### Step 3 — Agentic RAG (`/ask-agentic`)

**Same body as step 2** (copy-paste).

**POST /api/v1/ask-agentic**

```json
{
  "query": "How does iterative proportional updating match both household and person attributes in synthetic populations?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

**Evaluate vs step 2:**

| Field | Question |
|---|---|
| `answer` | Clearer, more grounded, or worse? |
| `sources` | Same PDFs or different after rewrite? |
| `reasoning_steps` | Guardrail pass? Docs graded relevant? |
| `retrieval_attempts` | >1 means the agent re-searched |
| `rewritten_query` | If set, was the rewrite helpful? |
| `trace_id` | Copy for step 4 if present |

A **full captured response** from a real run (same request body) is in
[Captured run: IPU](#captured-run-ipu-request--response--feedback) below — use it
to practice step 4 scoring.

---

### Step 4 — Feedback (Langfuse)

**POST /api/v1/feedback**

Requires Langfuse enabled in the stack. Use `trace_id` from step 3.
See [`langfuse-setup.md`](./langfuse-setup.md) if `trace_id` is null.

`comment` is **optional** (max 1000 chars). Write a short note for your team in
Langfuse — *why* you chose that score, tied to `answer`, `sources`, and
`reasoning_steps`.

**Template** (replace `trace_id`):

```json
{
  "trace_id": "<paste trace_id from ask-agentic response>",
  "score": 1,
  "comment": "Grounded in IPU / synthetic population papers"
}
```

| `score` | Typical meaning |
|---|---|
| `1` | Good / helpful / well grounded |
| `0` | Neutral or mixed |
| `-1` | Wrong, hallucinated, or off-topic |

Returns:

```json
{
  "success": true,
  "message": "Feedback recorded successfully"
}
```

If Langfuse is disabled → **503** with a clear message.

---

## Captured run: IPU (request → response → feedback)

Real **`POST /api/v1/ask-agentic`** run on domain `synthetic-population` after
Langfuse setup. Use this block to copy-paste step 3–4 in Swagger.

### Request (step 3)

**POST /api/v1/ask-agentic**

```json
{
  "query": "How does iterative proportional updating match both household and person attributes in synthetic populations?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

### Response (step 3 — full body)

```json
{
  "query": "How does iterative proportional updating match both household and person attributes in synthetic populations?",
  "answer": "Based on the provided research papers, iterative proportional updating (IPU) is a deterministic reweighting technique used to merge data distributions at different aggregation levels. In the context of population synthesis, IPU can be applied to both household and person-level attributes.\n\nAccording to [18], IPU synthesizes a population with both person-level and household-level attributes by iteratively adjusting the sample-free algorithm to match the desired joint marginal distributions from census data. This process involves using a set of marginal distributions for each attribute (person or household) and a disaggregate data sample from the underlying population.\n\nIn [18], it is mentioned that IPU can be used to synthesize populations with both person-level and household-level attributes, including those with overlapping attributes. The algorithm uses a combination of iterative proportional fitting (IPF) and reweighting techniques to converge on a set of parameters that match the desired joint marginal distributions.\n\nRegarding the matching of household and person attributes in synthetic populations, [18] notes that IPU can be used to generate households by selecting suitable persons from corresponding pools without replacement. This process is based on population heuristics, which are used to place individuals into households.\n\nIn contrast, [10] presents a different approach for generating households using heuristics. The authors propose a method where household instances are formed by selecting a household and suitable persons from corresponding pools, without replacement, according to population heuristics. This approach is based on the idea that household structures can be inferred from known person-level distributions.\n\nIn summary, IPU can be used to synthesize populations with both household and person attributes, including those with overlapping attributes. The algorithm uses a combination of iterative proportional fitting (IPF) and reweighting techniques to converge on a set of parameters that match the desired joint marginal distributions. However, the matching of household and person attributes in synthetic populations is achieved through different approaches, such as population heuristics or heuristics-based methods like [10].",
  "sources": [
    "https://arxiv.org/pdf/2008.11660.pdf"
  ],
  "chunks_used": 3,
  "search_mode": "hybrid",
  "reasoning_steps": [
    "Validated query scope (score: 75/100)",
    "Retrieved documents (1 attempt(s))",
    "Graded documents (1 relevant)",
    "Generated answer from context"
  ],
  "retrieval_attempts": 1,
  "rewritten_query": null,
  "trace_id": "25240d9b532b8b83f3db3d02cc2c5e89"
}
```

### How to read this response (before scoring)

| Signal | This run | Implication |
|---|---|---|
| Guardrail | `75/100` → retrieve followed | In-scope for agent |
| Retrieval | `retrieval_attempts: 1`, no `rewritten_query` | First search was enough |
| Grounding | `sources` has one PDF; answer cites `[18]` and `[10]` | Check whether inline refs match listed sources |
| Content | IPU + household/person marginals on-topic | Niche query worked |
| Quality | Some repetition; heuristics vs IPU conflated at end | Reason to prefer `1` or `0`, not automatic `-1` |

Pick **one** score per trace. Submit **one** feedback request — the examples
below show alternative comments depending on your judgment.

### Feedback (step 4) — score `1` (positive)

Use when the answer is on-topic, the agent path looks sane, and you would trust
it for a demo or internal note.

**POST /api/v1/feedback**

```json
{
  "trace_id": "25240d9b532b8b83f3db3d02cc2c5e89",
  "score": 1,
  "comment": "Guardrail 75, 1 retrieval, docs graded relevant. Answer explains IPU for household+person marginals; source 2008.11660 on-topic for synthetic-population domain."
}
```

### Feedback (step 4) — score `0` (mixed)

Use when the answer is partially helpful but you see issues worth logging —
repetition, weak source attribution, or vague contrast with heuristics.

**POST /api/v1/feedback**

```json
{
  "trace_id": "25240d9b532b8b83f3db3d02cc2c5e89",
  "score": 0,
  "comment": "On-topic IPU content but repetitive; only one source in sources[] while answer cites [10] and [18]. retrieval_attempts=1, no rewrite — retrieval OK, generation attribution weak."
}
```

### Feedback (step 4) — score `-1` (negative)

Use when the answer is misleading, off-topic, or clearly not supported by the
retrieved chunks — e.g. if `[18]`/`[10]` look hallucinated relative to `sources`.

**POST /api/v1/feedback**

```json
{
  "trace_id": "25240d9b532b8b83f3db3d02cc2c5e89",
  "score": -1,
  "comment": "Inline citations [18]/[10] not mapped to sources[]; conflates IPU with household heuristics without clear chunk evidence. Would not use as-is for synthetic-population Q&A."
}
```

### Minimal feedback (no comment)

`comment` is optional. This is valid if you only want the numeric score in Langfuse:

```json
{
  "trace_id": "25240d9b532b8b83f3db3d02cc2c5e89",
  "score": 1
}
```

**Note:** Each `trace_id` should be scored once per evaluation. Re-running
`ask-agentic` produces a **new** `trace_id` — copy the fresh value from that response.

---

## Worked example: knowledge graphs

Same four steps; swap domain and queries.

### Step 1 — Hybrid search

```json
{
  "query": "R-GCN link prediction knowledge graph embedding multi-relational",
  "size": 5,
  "use_hybrid": true,
  "domains": ["knowledge-graphs"]
}
```

### Steps 2 & 3 — Ask and ask-agentic (identical body)

```json
{
  "query": "How can you turn a network into an interactive knowledge graph to discover hidden patterns?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["knowledge-graphs"]
}
```

Run on **`/ask`**, then **`/ask-agentic`**, compare as in the IPU example.

### Step 4 — Feedback

```json
{
  "trace_id": "<from ask-agentic>",
  "score": 1,
  "comment": "Retrieval stayed in knowledge-graphs niche; answer cited GNN/KG papers"
}
```

---

## Worked example: generic AI (`cs-ai`)

### Step 1 — Hybrid search

```json
{
  "query": "transformer attention mechanism self-attention",
  "size": 5,
  "use_hybrid": true,
  "domains": ["cs-ai"]
}
```

### Steps 2 & 3

```json
{
  "query": "What is retrieval-augmented generation and how does it reduce hallucinations?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["cs-ai"]
}
```

---

## Quick `curl` chain (knowledge-graphs)

Terminal automation of the same **4-step pipeline** above (hybrid-search → ask →
ask-agentic → feedback) — not a separate product surface.

```bash
# 1 — retrieval
curl -s -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{"query":"R-GCN link prediction knowledge graph","size":5,"use_hybrid":true,"domains":["knowledge-graphs"]}' \
  | jq '{total, titles: [.hits[].title]}'

# 2 — baseline ask
curl -s -X POST 'http://localhost:8000/api/v1/ask' \
  -H 'Content-Type: application/json' \
  -d '{"query":"How can you turn a network into an interactive knowledge graph to discover hidden patterns?","top_k":3,"use_hybrid":true,"domains":["knowledge-graphs"]}' \
  | jq '{answer, sources, chunks_used}'

# 3 — agentic
TRACE=$(curl -s -X POST 'http://localhost:8000/api/v1/ask-agentic' \
  -H 'Content-Type: application/json' \
  -d '{"query":"How can you turn a network into an interactive knowledge graph to discover hidden patterns?","top_k":3,"use_hybrid":true,"domains":["knowledge-graphs"]}' \
  | tee /tmp/agentic.json | jq -r '.trace_id')

# 4 — feedback (if trace_id non-null and Langfuse up)
curl -s -X POST 'http://localhost:8000/api/v1/feedback' \
  -H 'Content-Type: application/json' \
  -d "{\"trace_id\":\"$TRACE\",\"score\":1,\"comment\":\"KG niche OK\"}" | jq .
```

---

## Checklist (copy for each experiment)

```text
[ ] hybrid-search: hits on-topic for domains?
[ ] /ask: answer grounded in those sources?
[ ] /ask-agentic: answer vs /ask — better / same / worse?
[ ] reasoning_steps make sense?
[ ] retrieval_attempts > 1? inspect rewritten_query
[ ] feedback submitted with trace_id (optional)
```

---

## Troubleshooting

| Symptom | Action |
|---|---|
| Empty hybrid-search hits | Domain not ingested — `extend_domain.py` + [`guide.md`](../domain-extension/guide.md) |
| `/ask` OK, agentic out-of-scope | Guardrail; rephrase with clear CS/ML or domain terms |
| No `trace_id` | Langfuse not configured — [`langfuse-setup.md`](./langfuse-setup.md) |
| Feedback 503 | Enable Langfuse + API keys in `.env`; restart `api` |
| Mixed cs.AI noise | Always set `"domains": ["<playbook-id>"]` on steps 1–3 |
