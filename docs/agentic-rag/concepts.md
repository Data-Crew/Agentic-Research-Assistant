# Agentic RAG concepts

How **agentic RAG**, **LangGraph**, **Langfuse**, and **feedback** fit together in
this repo. Aimed at teammates who have Swagger open but have not walked the code.

**Operational examples (do not duplicate here):**

| Need | Doc |
|---|---|
| Paste-ready `/ask-agentic` bodies + A/B vs `/ask` | [`example-queries.md`](./example-queries.md) |
| hybrid-search → ask → agentic → feedback walkthrough | [`feedback-example-queries.md`](./feedback-example-queries.md) |
| Langfuse UI login, API keys, `.env`, verify `trace_id` | [`langfuse-setup.md`](./langfuse-setup.md) |
| Hybrid retrieval theory | [`concepts.md`](../hybrid-search/concepts.md) |
| Architecture entry point | [`paper-curator-guide.md`](../paper-curator-guide.md) |

---

## 1. Code map — routers are thin; logic lives in services

**Important:** not everything lives in `agentic_ask.py`.

`src/routers/agentic_ask.py` is a thin HTTP layer. It defines **two routes in the
same file** (there is no separate `feedback.py`):

| Route | Role |
|---|---|
| `POST /api/v1/ask-agentic` | Accept JSON → call `AgenticRAGService.ask()` → whole answer at the end |
| `POST /api/v1/ask-agentic/stream` | Same body → `AgenticRAGService.ask_stream()` → Server-Sent Events: steps, answer text as it is written, then the full response |
| `POST /api/v1/feedback` | Accept `trace_id` + score → call `langfuse_tracer.submit_feedback()` |

### LangGraph (agent orchestration)

```text
src/services/agents/
├── agentic_rag.py          ← build and run the LangGraph workflow
├── factory.py              ← make_agentic_rag_service(..., model=settings.ollama_model)
├── config.py               ← GraphConfig (model, top_k, thresholds, …)
├── state.py                ← AgentState passed between nodes
├── context.py              ← per-request deps (OpenSearch, Ollama, domains, …)
├── retrieval.py            ← shared OpenSearch retrieval helpers
├── tools.py                ← retrieve_papers tool (fallback; graph prefers custom node)
├── prompts.py              ← prompt templates for guardrail / grade / rewrite / answer
├── models.py               ← Pydantic models (GuardrailScoring, SourceItem, …)
└── nodes/
    ├── guardrail_node.py
    ├── retrieve_node.py
    ├── tool_retrieve_node.py   ← actual hybrid search (OpenSearch)
    ├── grade_documents_node.py
    ├── rewrite_query_node.py
    ├── generate_answer_node.py
    └── out_of_scope_node.py
```

| File | One-line purpose |
|---|---|
| `agentic_rag.py` | Compile graph once; `ask()` sets Runtime Context and `ainvoke`s |
| `state.py` | Messages, retrieval attempts, grading, sources, metadata |
| `context.py` | Immutable clients + per-request `model_name`, `top_k`, `use_hybrid`, `categories`, `domains` |
| `retrieval.py` | `search_papers_as_documents` → `search_unified` (parity with `/ask`) |
| `tools.py` | LangChain `@tool retrieve_papers` (compile-time defaults; no per-request filters) |
| `nodes/retrieve_node.py` | Emit a synthetic `retrieve_papers` tool call (or fallback if max attempts) |
| `nodes/tool_retrieve_node.py` | **Custom node** (replaces `ToolNode`) — reads Context filters and searches |
| `nodes/guardrail_node.py` | LLM scope score vs `guardrail_threshold` |
| `nodes/grade_documents_node.py` | LLM relevance → `generate_answer` or `rewrite_query` |
| `nodes/rewrite_query_node.py` | Reformulate question; loop back to retrieve |
| `nodes/generate_answer_node.py` | Final grounded answer from tool context |
| `nodes/out_of_scope_node.py` | Polite rejection when guardrail fails |
| `prompts.py` | Prompt strings for those LLM nodes |

### Langfuse (observability + feedback)

```text
src/services/langfuse/
├── client.py      ← LangfuseTracer: client, submit_feedback, get_trace_id, spans
├── factory.py     ← construct tracer from settings
└── tracer.py      ← RAGTracer used by /ask and /stream (not the LangGraph agent)
```

On API startup (`src/main.py`), one `LangfuseTracer` is created on `app.state` and
injected via dependencies (`AgenticRAGDep`, `LangfuseDep`).

### FastAPI router map

```text
src/routers/
├── hybrid_search.py   → OpenSearch only (no LLM, no feedback)
├── ask.py             → retrieve + Ollama + RAGTracer (optional Langfuse; no trace_id in response)
└── agentic_ask.py     → AgenticRAGService (LangGraph) + /feedback
```

**Only `/ask-agentic` and `/ask-agentic/stream` use LangGraph.** `/ask` and
`/stream` do not. Both agentic routes run the same graph: `ask()` calls
`graph.ainvoke`, `ask_stream()` calls `graph.astream` and forwards the steps
and the `generate_answer` node's tokens. The other nodes' tokens (guardrail,
grading, rewrite JSON) are not sent.

---

## 2. LangGraph vs Langfuse

| | **LangGraph** | **Langfuse** |
|---|---|---|
| What it is | Library to orchestrate a step graph (agent) | Tracing + evaluation platform |
| Role here | Decide: in scope? → search → grade docs → rewrite? → answer | Persist runs in DB/UI; collect user scores |
| Visible in API | `reasoning_steps`, `retrieval_attempts`, `rewritten_query` | `trace_id` (when wired) + `POST /feedback` |
| Without the other | Agent still runs | Langfuse does not replace the agent; it observes |

**Team analogy:**

> LangGraph = the librarian’s workflow (validate question → search shelves → review pages → retry → write the answer).  
> Langfuse = the camera + score notebook (what happened, how good was the answer).

---

## 3. Agentic request flow

```mermaid
sequenceDiagram
  participant C as Swagger/curl
  participant R as agentic_ask.py
  participant S as AgenticRAGService
  participant G as LangGraph nodes
  participant OS as OpenSearch
  participant O as Ollama
  participant L as Langfuse

  C->>R: POST /ask-agentic (AskRequest)
  R->>S: ask(query, domains, top_k, …)
  opt Langfuse enabled
    S->>L: start_as_current_span(agentic_rag_request)
  end
  S->>G: ainvoke(state, context)
  G->>O: guardrail (LLM score)
  alt score < threshold
    G-->>S: out_of_scope message
  else in scope
    G->>OS: tool_retrieve hybrid search (chunks)
    G->>O: grade documents (LLM)
    opt docs not relevant
      G->>O: rewrite query (LLM)
      G->>OS: search again
    end
    G->>O: generate answer
  end
  G-->>S: state + answer
  S->>S: get_trace_id() when Langfuse active
  S-->>R: result + reasoning_steps + trace_id
  R-->>C: AgenticAskResponse
```

**`reasoning_steps` in Swagger** is a **Python summary** built from graph state
(`_extract_reasoning_steps` in `agentic_rag.py`). It is **not** the LangGraph
Studio UI and not a raw Langfuse span dump.

### Graph nodes (from `AgenticRAGService._build_graph()`)

Defaults live in `GraphConfig`: `max_retrieval_attempts=2`, `guardrail_threshold=60`.

| Node | Decides / does | Inputs (concept) | Outputs (concept) |
|---|---|---|---|
| `guardrail` | Is this CS/AI/ML research-ish? | Latest user message | `guardrail_result` (score 0–100) |
| `out_of_scope` | Reject politely | — | Final AI message → END |
| `retrieve` | Start a search round or stop | Attempts vs `max_retrieval_attempts` | Tool-call AIMessage **or** fallback text |
| `tool_retrieve` | Run OpenSearch hybrid/BM25 | Context: `top_k`, `use_hybrid`, `categories`, `domains` | ToolMessages + `relevant_sources` + `chunks_retrieved` |
| `grade_documents` | Are chunks relevant? | Tool context + question | `routing_decision`: answer or rewrite |
| `rewrite_query` | Better wording | Original / latest question | New HumanMessage + `rewritten_query` → retrieve |
| `generate_answer` | Grounded answer | Context + sources | Final AI message → END |

```mermaid
flowchart TD
  START([START]) --> guardrail
  guardrail -->|score >= threshold| retrieve
  guardrail -->|score < threshold| out_of_scope
  out_of_scope --> END1([END])
  retrieve -->|tool_calls| tool_retrieve
  retrieve -->|max attempts / no tools| END2([END])
  tool_retrieve --> grade_documents
  grade_documents -->|relevant| generate_answer
  grade_documents -->|not relevant| rewrite_query
  rewrite_query --> retrieve
  generate_answer --> END3([END])
```

### State, Context, and the three conditional edges

Three mechanisms make the graph behave like an agent instead of a fixed
pipeline. They map directly onto `src/services/agents/agentic_rag.py`
(`_build_graph`) and `state.py`.

**1. State — `AgentState` (a `TypedDict`, not a class).**
[`state.py`](../../src/services/agents/state.py) carries `messages` with the
`add_messages` reducer (each node appends; nothing overwrites the history),
`original_query`, `rewritten_query`, `retrieval_attempts`,
`guardrail_result`, `routing_decision`, `sources`, `relevant_sources`,
`relevant_tool_artefacts`, `grading_results`, and `metadata`.
`retrieve_node` stores the user's question in
`original_query` **once** (only when it is still `None`), so the
`rewrite_query` node can set `rewritten_query` without losing what the user
actually asked. The retrieve node also records how many chunks it pulled into
`metadata["chunks_retrieved"]` — a metadata entry, not a top-level field —
which `_extract_reasoning_steps` reads back as the API response's
`chunks_used` (falling back to `len(sources)` when it is 0).
`retrieval_attempts` is incremented on every retrieve pass and
is what stops the loop: at `GraphConfig.max_retrieval_attempts` (default **2**)
the `retrieve` node emits a fallback message instead of a tool call and the
graph ends — no third search.

**2. Context — per-request dependencies, not graph state.**
[`context.py`](../../src/services/agents/context.py) defines a `Context`
dataclass holding the resolved LLM client plus the request-scoped values:
`model_name`, `llm_backend`, `top_k`, `use_hybrid`, `categories`, `domains`,
`guardrail_threshold`, `max_retrieval_attempts`. `AgenticRAGService.ask()`
builds it **once per request** and passes it to `graph.ainvoke(...,
context=...)`; nodes read it through LangGraph's `Runtime[Context]`. That is
why the compiled graph is built once in `__init__` and reused for every
request — filters never get baked into the graph.

**3. Conditional edges — the three decisions.**
`_build_graph` wires exactly three routing points:

| Edge | Function | Decides |
|---|---|---|
| `guardrail → retrieve / out_of_scope` | `continue_after_guardrail` | LLM scope score vs `guardrail_threshold` (**60**): pass → retrieve; fail → polite rejection, no search |
| `retrieve → tool_retrieve / END` | tools condition | Emits a `retrieve_papers` tool call → `tool_retrieve`; at `max_retrieval_attempts` or no tools → fallback message → END |
| `grade_documents → generate_answer / rewrite_query` | routing on `routing_decision` | Chunks judged relevant → `generate_answer` → END; not relevant → `rewrite_query` → back to `retrieve` |

`rewrite_query` appends a new human message with the reformulated question and
sets `rewritten_query`, then loops back to `retrieve` — which is why a vague
question can cost a second retrieval round before answering.

`reasoning_steps` in the API response is still the **Python summary** built by
`_extract_reasoning_steps` from the final state — not LangGraph state and not a
LangGraph Studio trace.

**Telegram:** an optional bot (`src/services/telegram/bot.py`, enabled with
`TELEGRAM__*` in `.env`) calls the same retrieval + Ollama services directly —
it does **not** go through the LangGraph agent. There is no dedicated doc;
read the module when you need it.

---

## 4. How agentic retrieval relates to hybrid search

`tool_retrieve` does **not** invent a second search stack. It calls
`search_papers_as_documents` in `src/services/agents/retrieval.py`, which calls
`OpenSearchClient.search_unified(...)` with the same semantics as
`/ask` → `_prepare_chunks_and_sources`:

- `size=top_k`, `use_hybrid`, `categories`, `domains`
- Query embedding via Jina when hybrid is on
- Same index `arxiv-papers-chunks` and RRF pipeline

Per-request filters come from **Runtime Context** (set in `ask()` from
`AskRequest`), not from rebuilding the LangGraph. The older `ToolNode` +
`create_retriever_tool` closure could not see per-request `domains`; the custom
`ainvoke_tool_retrieve_step` node fixes that.

Background on BM25 / vectors / RRF: [`concepts.md`](../hybrid-search/concepts.md).

---

## 5. Feedback flow — separate HTTP call

```mermaid
sequenceDiagram
  participant C as Client
  participant R as agentic_ask.py /feedback
  participant L as Langfuse

  C->>R: trace_id + score + comment
  R->>L: submit_feedback(trace_id, score)
  L-->>R: ok
  R-->>C: FeedbackResponse success
```

| Fact | Detail |
|---|---|
| Feedback does **not** search OpenSearch | No retrieval on this call |
| Feedback does **not** call Ollama | No generation |
| It only labels a previous agentic run | Score attached to that `trace_id` in Langfuse |
| Feedback loop is for **ask-agentic** | `hybrid-search` and `/ask` do **not** return `trace_id` to the client (`/ask` may still trace internally via `RAGTracer`) |

Operational walkthrough → [`feedback-example-queries.md`](./feedback-example-queries.md).  
A/B examples → [`example-queries.md`](./example-queries.md).

---

## 6. Reading `reasoning_steps`

To interpret runs: the first step that includes a score (e.g.
`Validated query scope (score: 85/100)`) is the **guardrail**. If that step
appears and is followed by retrieve/grade steps, the guardrail **passed**.

| Pattern | Meaning |
|---|---|
| Guardrail score then retrieve/grade/generate | In-scope; normal agent path |
| Guardrail only / out-of-scope answer | Score below threshold (default 60) or LLM guardrail failed → conservative reject |
| `retrieval_attempts` > 1 + `rewritten_query` | Grade failed once; rewrite loop ran |
| `chunks_used` | Actual chunks retrieved (not blindly `top_k`) |

---

## 7. Langfuse setup and `trace_id`

**Operator walkthrough (UI login, API keys, `.env`, verify):**
[`langfuse-setup.md`](./langfuse-setup.md).

### Env vars (API client)

`LangfuseSettings` in `src/config.py` uses prefix **`LANGFUSE__`**:

| Variable | Role |
|---|---|
| `LANGFUSE__ENABLED` | Master switch |
| `LANGFUSE__PUBLIC_KEY` | Project public key |
| `LANGFUSE__SECRET_KEY` | Project secret key |
| `LANGFUSE__HOST` | API host (Compose often points the API at `http://langfuse-web:3000`) |

Also see `.env.example` and Compose services `langfuse-web` / worker / Postgres /
Redis / MinIO (server-side secrets use `LANGFUSE_*` without nested `__`).

### Dual mode (host vs Docker)

| Consumer | Prefix | Example |
|---|---|---|
| FastAPI / `uv run` on laptop | `LANGFUSE__` | `LANGFUSE__HOST=http://localhost:3001` in `.env` |
| `api` container in Compose | `LANGFUSE__` | `compose.yml` overrides → `http://langfuse-web:3000` |
| Langfuse UI/worker containers | `LANGFUSE_` | `LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY`, … |

Keep project API keys in `.env` once; only `LANGFUSE__HOST` changes by runtime.
Verify after `docker compose up api`: logs should show `host: http://langfuse-web:3000`.

When disabled or keys missing: tracer has `client=None` → `trace_id` stays
`null`; **`POST /feedback` returns 503**.

### Code path (fixed)

1. `ask()` opens `start_as_current_span(name="agentic_rag_request")` when client exists.
2. After `graph.ainvoke`, `_run_workflow` sets  
   `trace_id = langfuse_tracer.get_trace_id(trace)` (span `trace_id`, else current OTEL id).
3. Router maps `result["trace_id"]` into `AgenticAskResponse`.

Factory wiring: `dependencies.get_agentic_rag_service` →
`make_agentic_rag_service(..., model=settings.ollama_model)` (valid kwarg on
`GraphConfig`).

### Verify (manual)

```text
1. API logs show Langfuse initialized (or “disabled / missing credentials”)
2. POST /api/v1/ask-agentic  →  trace_id non-null when enabled
3. POST /api/v1/feedback     →  { "trace_id": "...", "score": 1, "comment": "..." }
4. Open Langfuse UI and find the scored run
```

If `trace_id` is null with keys set: rebuild the API image so it includes the
service return field, confirm `LANGFUSE__*` / Compose host, and check API logs.
