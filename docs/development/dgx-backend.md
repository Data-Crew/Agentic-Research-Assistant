# DGX backend — pointing generation at the DGX, and going back to Ollama

How to serve `/ask`, `/stream` and `/ask-agentic` from the **DGX node** instead of the
local **Ollama** container, and how to switch back. Embeddings (Jina), OpenSearch and
Langfuse are untouched by this: only text generation moves.

**Related docs:**

- [`uv-and-docker-compose.md`](./uv-and-docker-compose.md) — host vs container URLs
- [`../linear-rag/concepts.md`](../linear-rag/concepts.md) — `POST /ask` and `/stream`
- [`../agentic-rag/concepts.md`](../agentic-rag/concepts.md) — `POST /ask-agentic`

---

## 1. One-sentence summary

**Ollama stays the default.** Set the `DGX__*` variables and a request can opt into the
DGX with `llm_backend: "dgx"` (or a `dgx/` model prefix); leave them unset and nothing
about the current behaviour changes.

The DGX speaks the **OpenAI-compatible API** (`/v1/chat/completions` with a bearer
token), which is how Onoma's `OpenAIAPIClient` reaches it. The same client reaches any
serving stack behind that surface (SGLang, vLLM, Ollama), so only the URL and the model id
differ between them.

---

## 2. Enabling the DGX

Add to `.env` (placeholders live in `.env.example`; Compose passes `.env` to every
service, so no `compose.yml` change is needed):

```bash
DGX__API_URL=https://dgx.skymantics.net/v1     # OpenAI-compatible base URL, ends in /v1
DGX__API_KEY=<bearer token>                    # required for generation
DGX__MODEL=deepseek-v4.1-flash                 # model id the DGX serves (SGLang)
DGX__TIMEOUT=300
DGX__MAX_TOKENS=8192
DGX__REASONING_EFFORT=low                      # low | medium | high; blank = model default
```

**Note the double underscore.** `DGX__*` is a nested settings section, like
`OPENSEARCH__HOST` and `LANGFUSE__SECRET_KEY`. `onoma_pooler` spells the same two values
with a single underscore (`DGX_API_URL`, `DGX_API_KEY`), so a line copied straight from
that `.env` is silently ignored here.

The key is the raw token: no quotes, and no `Bearer ` prefix — the client adds that
itself. It is the same bearer token that `onoma_pooler` puts under `llm.api_key` in
the `onoma_pooler` stack configs under `configs/llm_stacks/` (the SGLang
DeepSeek stack and the `dgx_flash` stack share it). Keep it in `.env` (gitignored); the
placeholder in `.env.example` stays empty.

Verify the key is accepted — generation needs it even though `/v1/models` does not:

```bash
curl -s -o /dev/null -w '%{http_code}\n' https://dgx.skymantics.net/v1/chat/completions \
  -H "Authorization: Bearer $DGX__API_KEY" -H 'Content-Type: application/json' \
  -d '{"model": "deepseek-v4.1-flash", "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}'
# 200 = key good, 401 = key missing or wrong
```

Check what the endpoint serves — `/v1/models` answers without a token:

```bash
curl -s https://dgx.skymantics.net/v1/models | jq '.data[].id'
# 2026-12-07: "qwen4-35b-a3b", "qwen3.8-flash-next" (alias, see below), "deepseek-v4.1-flash"
```

Confirm the API picked it up (the `dgx` service only appears once configured):

```bash
curl -s localhost:8000/api/v1/health | jq '.services'
```

### Other models on the same endpoint

`dgx.skymantics.net` serves more than one model; switching is only `DGX__MODEL` (or a
per-request `model`, see §3). On 2026-12-07 it listed:

| Model id | Server | Context (`max_model_len`) |
| --- | --- | --- |
| `deepseek-v4.1-flash` | SGLang | 1,048,576 tokens |
| `qwen4-35b-a3b` | vLLM | 262,144 tokens |
| `qwen3.8-flash-next` | alias | answered by `qwen4-35b-a3b` |

`qwen3.8-flash-next` was replaced by `qwen4-35b-a3b` on 2026-12-07. The id is still
listed and still accepted, but the response's `model` field says `qwen4-35b-a3b`: use
the new id. Being listed in `/v1/models` does not prove a model is served; the
response's `model` field does.

The context window is set by the server (`max_model_len`); this project does not send
it. `DGX__NUM_CTX` stays empty for SGLang and vLLM.
`GET /api/v1/models` lists what each backend serves right now, and the Gradio demo
fills its model dropdown from it (`docs/gradio-demo.md`).

The older endpoints `coder.skymantics.net` (Cloudflare `530`, error `1033`: tunnel gone)
and `ollama2.skymantics.net` (no DNS record) no longer answer as of 2026-12-03.

`DGX__NUM_CTX` is sent as `options.num_ctx`; only an Ollama stack reads it, so leave it
empty for SGLang and vLLM.

---

## 3. Choosing a backend per request

`model` still works exactly as before. Two ways to reach the DGX:

| Request body | Backend | Model |
| --- | --- | --- |
| `{}` (neither field) | `LLM_BACKEND`, default `ollama` | `OLLAMA_MODEL` |
| `{"model": "llama3.2:1b"}` | `ollama` | `llama3.2:1b` |
| `{"llm_backend": "dgx"}` | `dgx` | `DGX__MODEL` |
| `{"llm_backend": "dgx", "model": "qwen4-35b-a3b"}` | `dgx` | that model |
| `{"model": "dgx/deepseek-v4.1-flash"}` | `dgx` | `deepseek-v4.1-flash` |
| `{"model": "ollama/llama3.2:1b"}` | `ollama` | `llama3.2:1b` |

**Which string picks which backend.** A plain model id goes to whichever backend
`llm_backend` (or `LLM_BACKEND`) selected — `llama3.2:1b` is an Ollama id,
`deepseek-v4.1-flash` is a DGX one, and neither name implies a backend on its own.
A `dgx/…`, `dgx:…`, `ollama/…` or `ollama:…` **prefix** picks the backend inline and
wins over `llm_backend`. Only a leading `ollama` or `dgx` followed by `/` or `:` counts
as a prefix, so ordinary ids keep working: `llama3.2:1b` keeps its tag and an
`org/model` id keeps its slashes.

Every response reports what actually served it:

```bash
curl -s localhost:8000/api/v1/ask \
  -H 'Content-Type: application/json' \
  -d '{"query": "What is a transformer?", "llm_backend": "dgx"}' \
  | jq '{llm_backend, model, answer}'
```

```bash
# Agentic RAG — guardrail, grade, rewrite and generate all run on this backend
curl -s localhost:8000/api/v1/ask-agentic \
  -H 'Content-Type: application/json' \
  -d '{"query": "What is a transformer?", "model": "dgx/deepseek-v4.1-flash"}' \
  | jq '{llm_backend, model, reasoning_steps}'
```

```bash
# Streaming — the first SSE event carries the backend
curl -N -s localhost:8000/api/v1/stream \
  -H 'Content-Type: application/json' \
  -d '{"query": "What is a transformer?", "llm_backend": "dgx"}'
```

---

## 4. Going back to Ollama

Any one of these, in increasing order of permanence:

1. **Per request** — omit `llm_backend`, or send `"llm_backend": "ollama"`, or prefix the
   model with `ollama/`.
2. **Per deployment** — set `LLM_BACKEND=ollama` in `.env` (this is the default).
3. **Disable the DGX entirely** — blank out `DGX__API_URL`. The backend then disappears:
   `/health` stops reporting `dgx`, and any request asking for it is refused with a
   message naming the variable to set.

Recreate the API after changing `.env`: `make api`, or re-run
`uv run uvicorn src.main:app`. `docker compose restart api` is not enough: it
keeps the environment the container was created with.

---

## 5. Making the agentic graph use the DGX

Nothing extra to do — this is wired, not configured. `/ask-agentic` resolves the backend
once per request and hands that client to every node through the LangGraph runtime
context, so `guardrail`, `grade_documents`, `rewrite_query` and `generate_answer` all run
where the request asked. Nodes never reach for a local Ollama.

The guardrail and grading nodes need **structured output**. On the DGX this is coerced
with `response_format: json_schema`, which SGLang and vLLM implement through constrained
decoding and which needs none of the tool-calling server flags that function calling
would (checked on `deepseek-v4.1-flash` on 2026-12-03). If your
endpoint prefers another route:

```bash
DGX__STRUCTURED_OUTPUT_METHOD=json_mode         # or function_calling
```

---

## 6. When the DGX does not answer

Errors name the backend and the model, so you can tell a misconfiguration from an
outage:

| Symptom | Meaning | Fix |
| --- | --- | --- |
| `422` — "The DGX backend was requested but is not configured" | `DGX__API_URL` is empty | set it, restart the API |
| `422` — "The DGX backend has no default model" | `DGX__MODEL` is empty and the request sent no model | set `DGX__MODEL`, or pass `model` |
| `422` — "Conflicting backends" | the `model` prefix and `llm_backend` disagree | drop one of the two |
| `502` — "… status 530" (body `error code: 1033`) | the Cloudflare tunnel behind the host is down or was removed | ask the DGX owner for the current URL |
| `502` — "Cannot connect to DGX endpoint …" | host unreachable (DNS, VPN, firewall) | check the URL and your network path |
| `502` — "… status 401: Unauthorized" | token missing or wrong | fix `DGX__API_KEY` |
| `502` — "… timed out" | request exceeded `DGX__TIMEOUT` | raise it, or lower `DGX__MAX_TOKENS` |
| `502` — "… without writing any text" | a reasoning model spent all of `DGX__MAX_TOKENS` reasoning | raise it, or lower `DGX__REASONING_EFFORT` |

Every DGX call streams, even when the API returns one complete answer. The endpoint
sits behind a Cloudflare proxy that answers `524` when it receives no bytes for 120
seconds, and a reasoning model can think for longer than that before writing.
`DGX__TIMEOUT` cannot extend that limit.

`/ask-agentic` reports these failures the same way as `/ask`. A guardrail score of
exactly 50 means the model returned output the node could not use, not an outage.

`/stream` has already sent its response headers by the time generation starts, so a
failure there arrives as an SSE `{"error": "..."}` event with the same message rather
than an HTTP error code.

`/health` reports the DGX whenever it is configured, and probing it needs no token:

```bash
curl -s localhost:8000/api/v1/health | jq '.services.dgx'
```

---

## 7. What this does *not* change

- **Embeddings stay on Jina** (`JINA_API_KEY`). The DGX is never used for embeddings.
- **OpenSearch stays where it is** (`OPENSEARCH__HOST`). Retrieval is untouched.
- **Langfuse is unchanged** — traces gain the backend in their metadata and the
  generation span is labelled `backend/model`, so you can compare the two side by side.
- **The cache stays correct** — `llm_backend` is part of the cache key, so an Ollama
  answer is never served to a DGX request.

---

## 8. Where the code lives

```text
src/services/llm/
├── backends.py     ← pure selector: (model, llm_backend) → (backend, model id)
├── base.py         ← the surface every backend implements
├── dgx_client.py   ← DGX client over the OpenAI-compatible API
├── registry.py     ← per-request resolution; builds the DGX client lazily
└── factory.py      ← constructors used by src/main.py

tests/unit/services/llm/   ← selector, registry and client tests (no network)
```

The local Ollama client stays at `src/services/ollama/client.py` and implements the same
surface, so routers and nodes never branch on which backend they got.
