# Gradio demo — agentic research console

Browser UI for `POST /api/v1/ask-agentic` over the **mixed index**: scientific
profiles (arXiv `cs-ai`, synthetic populations, knowledge graphs) and
operational corpora (IRS publications, FAA curator protocols).

## Launch

```bash
uv run python gradio_launcher.py
```

→ <http://localhost:7861>

What must be up:

- **The API** at `http://localhost:8000` (`uv run uvicorn src.main:app`). The UI
  calls `GET /api/v1/health` on load and `POST /api/v1/ask-agentic` per question.
- **Ollama** for the default backend — or the **DGX** when `DGX__*` is
  configured on the API (see [`development/dgx-backend.md`](./development/dgx-backend.md)).
- Retrieval still needs OpenSearch + Jina; generation needs the chosen backend.
  A question triggers the full agentic pipeline (guardrail, retrieval, grading,
  possible rewrite, generation), so answers can take a while.

## Controls

- **Question** — free text; Enter submits.
- **Corpus domains** — checkbox multi-select, OR filter. Known tags: `cs-ai`,
  `synthetic-population`, `knowledge-graphs`, `ye-2009-ipu`, `irs-2025`,
  `faa-curator`. Leave all unchecked to search the whole index.
- **Extra domain tags** — free text, comma/space separated, merged with the
  checkboxes. Use it for doc-level tags such as `irs:p596-2025` or
  `faa:edct-curator-protocol`.
- **LLM backend** — `ollama` or `dgx`; sent as `llm_backend`. The DGX option is
  only selectable when `/health` reports `services.dgx` (i.e. `DGX__*` is set).
  If the API is unreachable or DGX fails, the API's 422/502 reason is shown.
- **Model (optional)** — empty sends `model: null`, so the backend's configured
  default applies (`OLLAMA_MODEL` / `DGX__MODEL`). Type an id to override; a
  `dgx/` or `ollama/` prefix wins over the backend control (resolved API-side).
- **Search & generation options** (collapsed) — `top_k` (chunks retrieved,
  1–10), hybrid search toggle (BM25 + vector; off = keyword-only), and an
  optional arXiv `categories` filter, empty by default.

## Reading the response

- **Answer** — the generated text, then run metadata: backend, model, search
  mode, chunks used, retrieval attempts, the rewritten query when the agent
  rewrote it, and the Langfuse trace id.
- **Agent reasoning** — the agent's decision steps (retrieve / grade / rewrite /
  generate).
- **Citations** — one entry per chunk, grouped by document. The title is bold
  and linked only when the source is an `http(s)` PDF; local documents show
  title + id + pages as plain text (no broken link). Each chunk shows its
  section, page range (`p. 3` or `pp. 4–6`), retrieval score, and a collapsed
  snippet. When a response has no per-chunk citations, the raw `sources` list
  is shown instead, with links only for `http(s)` strings.

## Example questions

The UI ships examples for the main corpora. More per-tag queries with request
bodies and asserts: [`ingestion/example-queries.md`](./ingestion/example-queries.md).

| Domains | Try |
|---|---|
| `synthetic-population` | "How do IPF and IPU differ, and when should I use each to reconstruct a demographic profile versus synthesize a local population?" · "How does IPU match both household and person attributes, while IPF only matches household-level attributes?" · "Write a prompt and spec for an IPU/IPF synthetic population simulator" |
| `ye-2009-ipu` (one document) | "Explain step-by-step how IPU works according to this paper" · "What is the main idea of the abstract?" · "What does this paper say IPF cannot control?" |
| `irs-2025` | "What are the 2025 EIC AGI limits for married filing jointly by number of qualifying children?" · "What are the 8 qualifying child tests for the EIC?" · "What is the 2025 EIC investment income cap?" |
| `irs:p596-2025` (extra tag) | "What are the maximum EIC amounts for 2025?" · "When should a taxpayer use Worksheet A versus Worksheet B for the EIC?" |
| `faa-curator` (+ `irs:i1040sf-2025`) | EDCT curator-protocol generation — see example #23 in [`ingestion/example-queries.md`](./ingestion/example-queries.md) (needs `llama3.2:3b`) |
| `knowledge-graphs`, `cs-ai` | No canned queries in `example-queries.md` yet — ask corpus questions directly with the domain checked |
| *(none — whole index)* | "What is iterative proportional fitting?" |

Request/response contract: [`agentic-rag/concepts.md`](./agentic-rag/concepts.md).
