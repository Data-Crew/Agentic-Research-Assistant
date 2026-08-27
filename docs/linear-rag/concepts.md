# Linear RAG concepts

How the **simple** RAG path works in this project: one retrieve step, then one
LLM answer — no LangGraph loop.

Swagger: [`POST /api/v1/ask`](http://localhost:8000/docs) and
[`POST /api/v1/stream`](http://localhost:8000/docs).

**Operational examples:** [`example-queries.md`](./example-queries.md)  
**Retrieval theory:** [`../hybrid-search/concepts.md`](../hybrid-search/concepts.md)  
**Agentic contrast:** [`../agentic-rag/concepts.md`](../agentic-rag/concepts.md)  
**Architecture:** [`../paper-curator-guide.md`](../paper-curator-guide.md)

---

## 1. Linear vs agentic (same corpus, different control)

| | **Linear RAG** (`/ask`, `/stream`) | **Agentic RAG** (`/ask-agentic`) |
|---|---|---|
| Orchestration | Fixed pipeline in `src/routers/ask.py` | LangGraph in `src/services/agents/` |
| Retrieval | Once (unless you call again) | May rewrite query and search again |
| Guardrail / grade | No | Yes |
| Response extras | `sources`, `chunks_used`, `search_mode` | + `reasoning_steps`, `trace_id`, … |
| Feedback handle | No client `trace_id` | Designed for `POST /feedback` |
| Best when | Retrieval already looks good; fast answers | Vague questions; transparency; eval |

Both use the **same** `AskRequest` body (`query`, `top_k`, `use_hybrid`, `model`,
`categories`, `domains`) and the **same** OpenSearch hybrid path.

---

## 2. Code map

```text
src/routers/ask.py
├── ask_router POST /ask          ← JSON answer
└── stream_router POST /stream    ← SSE / chunked tokens

Helpers in the same file:
└── _prepare_chunks_and_sources() ← embed (optional) + search_unified

Observability:
src/services/langfuse/tracer.py   ← RAGTracer (spans for /ask|/stream)
src/services/langfuse/client.py   ← underlying Langfuse client

Generation:
src/services/ollama/client.py     ← generate_rag_answer / stream
```

| Piece | Role |
|---|---|
| `ask.py` | HTTP + retrieve + prompt + Ollama; optional Redis exact-match cache |
| `_prepare_chunks_and_sources` | Parity target for agentic `retrieval.py` |
| `RAGTracer` | Internal Langfuse spans — **does not** expose `trace_id` in the JSON body |
| Redis cache | Same question + params → cached `AskResponse` (when enabled) |

Routers stay thin; OpenSearch / embeddings / Ollama live under `src/services/`.

---

## 3. Request flow

```mermaid
sequenceDiagram
  participant C as Swagger/curl
  participant R as ask.py
  participant Cache as Redis
  participant E as Jina
  participant OS as OpenSearch
  participant O as Ollama
  participant L as Langfuse RAGTracer

  C->>R: POST /ask (AskRequest)
  opt cache hit
    R->>Cache: find_cached_response
    Cache-->>R: AskResponse
    R-->>C: cached answer
  end
  opt use_hybrid
    R->>E: embed_query
  end
  R->>OS: search_unified(top_k, domains, …)
  OS-->>R: ranked chunks
  opt Langfuse enabled
    R->>L: embedding / search / generation spans
  end
  R->>O: generate_rag_answer(query, chunks)
  O-->>R: answer text
  R-->>C: AskResponse (no trace_id)
```

`/stream` runs the **same** retrieval + prompt path; only the response transport
differs (token events vs one JSON body). Prefer `/ask` in Swagger.

---

## 4. How retrieval relates to hybrid search

Linear RAG does **not** invent a second index. It calls
`OpenSearchClient.search_unified` with:

- `size=request.top_k`
- `use_hybrid` + query embedding when hybrid is on
- `categories`, `domains`

Same index `arxiv-papers-chunks`, same RRF pipeline. Validate chunks first with
[`../hybrid-search/example-queries.md`](../hybrid-search/example-queries.md), then
promote the question to `/ask`.

---

## 5. Reading the response

| Field | Meaning |
|---|---|
| `answer` | Ollama generation grounded on retrieved chunks |
| `sources` | PDF URLs derived from hit `arxiv_id`s |
| `chunks_used` | Number of chunks passed to the prompt |
| `search_mode` | `hybrid` or `bm25` |

Empty `sources` / weak answers → fix **retrieval** (domains, keywords, ingest)
before blaming the model. Domain isolation:
[`../domain-extension/guide.md`](../domain-extension/guide.md).

---

## 6. When to use which endpoint

```mermaid
flowchart TD
  Q[Have a question] --> HS{Validate retrieval?}
  HS -->|yes| H[POST /hybrid-search/]
  H --> OK{Hits on-topic?}
  OK -->|no| D[Ingest / domains / query]
  OK -->|yes| Mode{Need agent loop or feedback?}
  Mode -->|no| Ask[POST /ask or /stream]
  Mode -->|yes| Ag[POST /ask-agentic]
  Ag --> Fb[Optional POST /feedback]
```

Paste-ready `/ask` bodies: [`example-queries.md`](./example-queries.md).
