# Langfuse setup (tracing + feedback)

Step-by-step guide to connect **self-hosted Langfuse** in Docker to the Paper Curator
API so `POST /api/v1/ask-agentic` returns a non-null **`trace_id`** and
`POST /api/v1/feedback` can record scores.

**Architecture (why two HTTP calls):** [`concepts.md`](./concepts.md)  
**End-to-end evaluation pipeline:** [`feedback-example-queries.md`](./feedback-example-queries.md)

You do **not** need an account on [langfuse.com](https://langfuse.com). Everything
runs locally in Docker.

---

## What you need

| Piece | Purpose |
|---|---|
| Langfuse stack in Compose | UI + storage for traces |
| Project API keys | Python SDK sends traces from `ara-api` |
| `.env` with `LANGFUSE__*` | Client config read by `src/config.py` |

Only **`POST /api/v1/ask-agentic`** returns `trace_id` to the client. `/ask` may trace
internally but does not expose a feedback handle.

---

## 1. Start Langfuse services

From the repo root:

```bash
docker compose up -d \
  langfuse-postgres langfuse-redis langfuse-minio clickhouse \
  langfuse-worker langfuse-web api
```

Check health:

```bash
curl -s http://localhost:3001/api/public/health | jq .
docker compose ps langfuse-web langfuse-worker
```

Langfuse UI: **http://localhost:3001** (Compose maps container port `3000` → host `3001`).

Wait ~1–2 minutes on first boot (Postgres + ClickHouse migrations).

---

## 2. Sign in to the Langfuse UI

Compose seeds a default admin on **first startup** with an empty Langfuse database
(`LANGFUSE_INIT_*` in `compose.yml`):

| Field | Value |
|---|---|
| Email | `admin@example.com` |
| Password | `admin123` |
| Organization | **RAG Organization** |
| Project | **Agentic RAG** |

Use **Sign in** with those credentials. You do not need to register on langfuse.com.

**If login fails** (database existed before init vars were set):

- Use **Sign up** in the UI to create a local user, or
- Reset Langfuse Postgres volume and restart (see [Troubleshooting](#troubleshooting)).

---

## 3. Create project API keys

1. Open **RAG Organization** → project **Agentic RAG** (create the project if missing).
2. Go to **Settings** → **API Keys** → **Create new API keys**.
3. Copy **Public key** (`pk-lf-...`) and **Secret key** (`sk-lf-...`).

The secret is often shown only once — store it in `.env` immediately.

These keys are **not** the UI login password. They authenticate the Python SDK inside
`ara-api`.

---

## 4. Configure `.env` (Python client)

The FastAPI app reads **`LANGFUSE__`** (double underscore). Server-only secrets
(`LANGFUSE_SALT`, `LANGFUSE_ENCRYPTION_KEY`, …) use a **single** underscore and are
for `langfuse-web` / `langfuse-worker` only — see `.env.example`.

Add or update in `.env`:

```bash
# Python SDK (src/config.py — double underscore)
LANGFUSE__ENABLED=true
LANGFUSE__HOST=http://localhost:3001
LANGFUSE__PUBLIC_KEY=pk-lf-<paste-from-ui>
LANGFUSE__SECRET_KEY=sk-lf-<paste-from-ui>
LANGFUSE__DEBUG=true

# LangGraph CallbackHandler (SDK standard — single underscore, same keys)
LANGFUSE_PUBLIC_KEY=pk-lf-<paste-from-ui>
LANGFUSE_SECRET_KEY=sk-lf-<paste-from-ui>
LANGFUSE_HOST=http://localhost:3001
```

**Dual mode:** keep `LANGFUSE__HOST` and `LANGFUSE_HOST` as `localhost:3001` in `.env`
for `uv run`. When the API runs in Docker, `compose.yml` overrides both to
`http://langfuse-web:3000`.

---

## 5. Restart the API

```bash
make api
docker compose logs api --tail=20 | grep -i langfuse
```

**Expected (API in Docker):**

```text
Langfuse v3 tracing initialized (host: http://langfuse-web:3000)
```

If you see `disabled or missing credentials`, check the `LANGFUSE__` prefix and that
keys are present in `.env`.

Quick credential test from repo root:

```bash
uv run python tools/check_langfuse.py
```

Expected: `projects (auth): HTTP 200` and `auth_check: OK`.

---

## 6. Verify tracing and feedback

### 6a. Agentic request → `trace_id`

Swagger: http://localhost:8000/docs → **`POST /api/v1/ask-agentic`**

Example (synthetic-population niche):

```json
{
  "query": "How does iterative proportional updating match both household and person attributes in synthetic populations?",
  "top_k": 3,
  "use_hybrid": true,
  "domains": ["synthetic-population"]
}
```

In the response, confirm:

```json
"trace_id": "25240d9b532b8b83f3db3d02cc2c5e89"
```

(`null` means Langfuse client is not configured — repeat steps 3–5.)

Refresh **Traces** in the Langfuse UI — the run should appear within a few seconds.

### 6b. Submit feedback

Use the `trace_id` from step 6a:

```json
POST /api/v1/feedback
{
  "trace_id": "25240d9b532b8b83f3db3d02cc2c5e89",
  "score": 1,
  "comment": "Grounded in IPU / synthetic population papers"
}
```

| `score` | Meaning |
|---|---|
| `1` | Good / helpful / well grounded |
| `0` | Neutral or mixed |
| `-1` | Wrong, hallucinated, or off-topic |

In Langfuse UI, open the trace and confirm the score is attached.

Full four-step pipeline (hybrid → ask → agentic → feedback):
[`feedback-example-queries.md`](./feedback-example-queries.md).

### 6c. Reading the dashboard

- **Traces** lists one row per `ask-agentic` run (and per `/ask`/`/stream`
  call, which trace internally via `RAGTracer` but never expose a `trace_id`).
  Runs through `/ask-agentic/stream` (the Gradio demo) carry
  `metadata.streaming: true`; their `trace_id` arrives in the final `done` event.
- Open a trace to see the span breakdown — guardrail, retrieval, document
  grading, query rewrite, answer generation — plus token usage and latency per
  span.
- Scores submitted through `POST /api/v1/feedback` attach to the trace, so a
  `-1` next to a run marks it as a bad answer worth investigating.
- The Redis exact-match cache short-circuits repeat questions: the request
  still gets a trace, but it returns before retrieval/generation spans — see
  [`linear-rag/concepts.md`](../linear-rag/concepts.md) and the cache demo in
  [`../../notebooks/rag/linear_vs_agentic.ipynb`](../../notebooks/rag/linear_vs_agentic.ipynb).

---

## Checklist

```text
[ ] Langfuse services healthy (curl :3001/api/public/health)
[ ] Sign in UI (admin@example.com / admin123 or your Sign up user)
[ ] API keys created in project Agentic RAG
[ ] LANGFUSE__PUBLIC_KEY + LANGFUSE__SECRET_KEY in .env
[ ] make api
[ ] API logs: Langfuse initialized (langfuse-web:3000 in Docker)
[ ] POST /ask-agentic → trace_id non-null
[ ] Trace visible in Langfuse UI
[ ] POST /feedback → 200 (not 503)
```

---

## Troubleshooting

| Symptom | Action |
|---|---|
| UI login fails with default credentials | Sign up in UI, or reset Langfuse Postgres volume and restart stack |
| `trace_id: null` | Add `LANGFUSE__*` keys; rebuild API; check logs for “missing credentials” |
| API log shows `host: http://localhost:3000` inside Docker | Fix `compose.yml` override `LANGFUSE__HOST=http://langfuse-web:3000`; restart `api` |
| Traces never appear in UI | Wrong host from container — must be `langfuse-web:3000`, not `localhost` |
| Log: `Failed to export span batch code: 401` | Run `uv run python tools/check_langfuse.py`; fix keys or `organization_id` SQL below |
| `check_langfuse` / projects → 401 with keys in `.env` | After fresh volume reset: `UPDATE api_keys SET organization_id = 'default-org' WHERE organization_id IS NULL;` |
| `trace_id` set but Trace not found in UI | Spans failed to export (401) — fix env above, run new `ask-agentic` |
| `POST /feedback` → **503** | Langfuse disabled or client not initialized |
| Log: `Error creating CallbackHandler: … unexpected keyword argument 'trace_name'` | API built before 2026-12-07: Langfuse v3's handler takes only `public_key`. Rebuild with `make api`; the graph's LLM calls then appear under the request's trace |
| “Waiting for first trace” in UI | Normal until first successful `ask-agentic` with valid keys |

### Reset Langfuse (dev only — deletes trace history)

```bash
docker compose stop langfuse-web langfuse-worker langfuse-postgres
docker compose rm -f langfuse-web langfuse-worker langfuse-postgres
docker volume rm <project>_langfuse_v3_postgres_data   # docker volume ls | grep langfuse
docker compose up -d langfuse-postgres langfuse-redis langfuse-minio clickhouse langfuse-worker langfuse-web
```

After a **fresh Postgres volume**, headless init may create API keys with empty
`organization_id` (Langfuse quirk). If `tools/check_langfuse.py` or logs show
401 despite keys in `.env`, run once:

```bash
docker compose exec langfuse-postgres psql -U langfuse -d langfuse -c \
  "UPDATE api_keys SET organization_id = 'default-org' WHERE organization_id IS NULL;"
```

Then sign in again with `admin@example.com` / `admin123` (or use the seeded keys
in `.env` — they match `LANGFUSE_INIT_PROJECT_*` in `compose.yml`).

---

## Env var quick reference

| Variable | Read by | Notes |
|---|---|---|
| `LANGFUSE__ENABLED` | Python API | Master switch |
| `LANGFUSE__PUBLIC_KEY` | Python API | From UI → API Keys |
| `LANGFUSE__SECRET_KEY` | Python API | From UI → API Keys |
| `LANGFUSE__HOST` | Python API (`LangfuseTracer`) | Compose overrides in container |
| `LANGFUSE_PUBLIC_KEY`, `LANGFUSE_SECRET_KEY`, `LANGFUSE_HOST` | LangGraph `CallbackHandler` | Same keys; Compose overrides `LANGFUSE_HOST` |
| `LANGFUSE_NEXTAUTH_SECRET`, `SALT`, `ENCRYPTION_KEY`, … | Langfuse server | Leave as in `.env.example` for local dev |

Details: [`concepts.md` § Langfuse setup](./concepts.md#7-langfuse-setup-and-trace_id).
