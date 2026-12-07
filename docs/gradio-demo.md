# Gradio demo — agentic research console

Browser UI for the agentic endpoint (`POST /api/v1/ask-agentic/stream`) over the **mixed index**: scientific
profiles (arXiv `cs-ai`, synthetic populations, knowledge graphs) and
operational corpora (IRS publications, FAA curator protocols).

## Launch

```bash
uv run python gradio_launcher.py
```

→ <http://localhost:7861>

The UI binds to `127.0.0.1` only — it is not reachable from other machines on
the LAN.

What must be up:

- **The API** at `http://localhost:8000` (`uv run uvicorn src.main:app`). The UI
  calls `GET /api/v1/health` and `GET /api/v1/models` on load, and
  `POST /api/v1/ask-agentic/stream` per question. An API built before that
  route existed answers 404; the UI then says to rebuild it with `make api`.
- **Ollama** for the default backend — or the **DGX** when `DGX__*` is
  configured on the API (see [`development/dgx-backend.md`](./development/dgx-backend.md)).
- Retrieval still needs OpenSearch + Jina; generation needs the chosen backend.
  A question triggers the full agentic pipeline (guardrail, retrieval, grading,
  possible rewrite, generation), so answers can take a while.

## Controls

- **Question** — free text; Enter submits. While a question runs, the
  question and the Ask button are locked. The answer area shows, in turn:
  - "⏳ Working… N s" with the backend, the model and the agent's current
    step ("Searching the index…", "Grading the retrieved chunks…"), updated
    every second;
  - the answer as it is written, with "Writing… N s" under it;
  - the final answer with its run details and citations. The final answer
    replaces the streamed text; they normally match.

  If the run fails after the answer started, the text so far stays and the
  error appears under it. Closing the page stops the run on the API.
- **Corpus domains** — checkbox multi-select, OR filter. Known tags: `cs-ai`,
  `synthetic-population`, `knowledge-graphs`, `ye-2009-ipu`, `irs-2025`,
  `faa-curator`. Leave all unchecked to search the whole index.
- **Extra domain tags** — free text, comma/space separated, merged with the
  checkboxes. Use it for doc-level tags such as `irs:p596-2025` or
  `faa:edct-curator-protocol`.
- **LLM backend** — `ollama` or `dgx`; sent as `llm_backend`. On load the UI
  probes `GET /api/v1/health` and handles three cases: `services.dgx` present →
  both backends selectable; health answers without `services.dgx` (the API only
  reports it when `DGX__*` is configured) → the DGX option disappears and a note
  explains why; the API does not answer at all → both stay selectable and the
  ask shows a connection error with the URL. A reachable API that refuses a
  DGX request still surfaces its 422/502 reason in the response — that is an
  HTTP answer, not the "API down" case.
- **Model** — a dropdown under the backend control, filled on page load from
  `GET /api/v1/models`, which asks Ollama (`/api/tags`) and the DGX
  (`/v1/models`) what they serve at that moment, each within 5 s and in
  parallel, so a stalled backend does not hide the other one's models.
  - Entries are plain model ids. The backend default (`OLLAMA_MODEL` /
    `DGX__MODEL`) is pre-selected and named in the note under the dropdown.
    Switching the backend shows that backend's models and selects its default.
  - Empty sends `model: null`, which also means the backend default.
  - An id that the API would read as a backend prefix (`dgx`, `dgx:latest`,
    `ollama/foo`, …) is listed with its own backend in front, e.g.
    `ollama/dgx:latest`, so it still reaches the backend that listed it.
  - The list is read once per page load: reload the page to see models the
    DGX operator added or removed. When the listing fails, the list holds only
    the default (if one is configured) and the note says why.
  - Clicking an example sets its backend and model and keeps the listed models.
  - You can still type an id. A `dgx/`, `dgx:`, `ollama/` or `ollama:` prefix
    (bare `dgx`/`ollama` too, any case) picks the backend inline, overrides the
    backend control, and the UI then sends `llm_backend: null` so the API never
    sees a conflict.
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
| `faa-curator` | Examples #22–23 in [`ingestion/example-queries.md`](./ingestion/example-queries.md): #22 asks for the main Schedule F concept classes (`irs:i1040sf-2025`), #23 generates the EDCT curator protocol (`irs:i1040sf-2025` + `faa-curator`); both use `llama3.2:3b` |
| `knowledge-graphs` | #4: "Can a knowledge graph schema guide demographic constraints for population synthesis?" — select `knowledge-graphs` **and** `synthetic-population` together (OR union) |
| `cs-ai` | No canned queries in `example-queries.md` yet — ask corpus questions directly with the domain checked |
| *(none — whole index)* | "What is iterative proportional fitting?" |

Request/response contract: [`agentic-rag/concepts.md`](./agentic-rag/concepts.md).
