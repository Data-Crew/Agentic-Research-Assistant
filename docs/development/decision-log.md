# Decision log

Shared memory for every agent and session working on this repo: Claude, Grok,
Devin, a human contributor, or the owner. A new session should be able to
start work from this file alone. Read it before any change, whatever the
area.

**How to read it.** **Current state**, **What's pending** and **Do not run**
are the present. **History** is what happened, newest first. **Decisions**
and **Incidents** explain why the rules are what they are.

**Rules**

- **Current state** and **What's pending** are rewritten, not appended: when
  you finish a task, edit them so they are true now, and delete what is no
  longer true.
- **History**, **Decisions** and **Incidents** are append-only, newest first.
  Add a dated History entry for every task that lands work or changes data. To
  reverse a decision, add a new entry that supersedes it; do not edit the old
  one.
- Every number says when and how it was measured. Re-measure before acting on
  it.

---

## Current state

_Last rewritten: 2026-12-07 by Claude (agentic answer streaming). Counts
measured 2026-11-27 by Claude with read-only queries._

**Code.** `main` holds every merged task. Open: `feat/agentic-stream`
(PR #18). Landed so far:

- PR #3: indexer fix with stable chunk ids (D-003, D-006), recovery script
  (D-004), page backfill fixes, cache key on the resolved backend/model, DGX
  generation backend.
- PR #5 and #6: the `family_directory_ingestion` DAG and its Airflow mount fix
  (INC-003).
- PR #7: the Gradio demo, "ARA — Semantic Evidence Desk"
  (`docs/gradio-demo.md`).
- PR #8: the operator `README.md`, three concept notebooks
  (`notebooks/README.md`), and docs cleanup.
- Later commits on `main`: Airflow operator map (`docs/airflow-dag/README.md`),
  the `make health` checks, and the `make inspect-db` / `make gradio`
  shortcuts (`ed52c6f`).
- PR #9: this log restructured as a handoff, and `AGENTS.md`.
- PR #10 and #11: fixes to the decision-log PR check.
- PR #12: DGX docs and examples moved to the SGLang DeepSeek stack (INC-004).
- PR #13: `GET /api/v1/models` and the Gradio model dropdown filled from it.
- PR #14: fixes for the four Devin Review findings on PR #13 and on the fix
  itself (INC-005).
- PR #15: the `make api` shortcut.
- PR #16: DGX docs for `qwen4-35b-a3b`.
- PR #17: a running timer in Gradio while a question runs.
- `feat/agentic-stream` (not merged): `POST /api/v1/ask-agentic/stream`, the
  Gradio demo showing the agent's step and the answer as it is written, and
  the fix for the Langfuse `CallbackHandler` `trace_name` error.

**Checks.** `.github/workflows/decision-log.yml` fails a PR to `main` that
changes code or runtime config (`src/`, `airflow/`, `tools/`, `config/`,
`notebooks/`, `agentic-playbooks/`, `compose.yml`, `Dockerfile`, `Makefile`,
`pyproject.toml`, `uv.lock`, `gradio_launcher.py`, `.env.example`) without
changing this file.
- It compares against the merge base, without rename detection.
- Only adding or modifying this file counts as an update; moving or deleting
  it does not.
- `README.md` files do not count as code; playbook `PROMPT.md` / `SKILL.md` /
  `SPEC.md` do.
- The label `skip-decision-log` bypasses it. Direct pushes to `main` are not
  checked.

**Services.**

- The API runs in Docker (`ara-api`). It was rebuilt on 2026-11-12, and
  `/api/v1/health` reports `dgx`. Rebuild it after any code or `.env` change
  it serves: `make api` (rebuilds, recreates, waits for `/health`, prints it).
- DGX (optional generation backend; Ollama stays the default,
  `LLM_BACKEND=ollama`): `DGX__API_URL=https://dgx.skymantics.net/v1`,
  `DGX__MODEL=deepseek-v4.1-flash` (SGLang), same bearer token as before.
  Probed directly on 2026-12-03 (`/v1/models` 200, chat 200, `json_schema`
  output valid). The old `coder.skymantics.net` and `ollama2.skymantics.net`
  are gone (INC-004). The endpoint also serves `qwen4-35b-a3b` (vLLM,
  262,144-token context), selectable per request or in the Gradio dropdown;
  `qwen3.8-flash-next` is now only an alias for it (2026-12-07).
- Airflow mounts `./src` and `./airflow/dags` from the **main checkout's
  working tree**, so DAGs run whatever is checked out there. Keep that
  checkout on `main` and do feature work in a separate worktree.
- DAGs:
  - `arxiv_paper_ingestion`: weekdays 06:00 UTC, active.
  - `family_directory_ingestion`: Monday and Thursday 07:00 UTC, active.
  - `hello_world_week1`: manual only, paused.

**Data (2026-11-27).**

| | Value |
|---|---|
| Papers in Postgres | 542 (5 `local`) |
| Papers without text | 24. Causes: PDFs over the 20 MB parser limit, other parse failures |
| OpenSearch `arxiv-papers-chunks` | 16,945 chunks from 518 papers |
| Chunks without `embedding` | 0 |
| Chunks without `page_start` | 8, all in the two FAA YAML/Markdown docs (no pages by nature) |

Every paper with text has chunks: 542 − 24 = 518.

**Jina.**

- One-time top-up on 2026-11-09 (D-002); auto top-up is off.
- The runs logged here spent ~8.6M tokens by 2026-11-11.
- The daily DAGs keep spending, and that spend is not tracked here.
- Check the dashboard balance before any paid run.

**Ways to ingest.**

- Scheduled:
  - `arxiv_paper_ingestion` for arXiv;
  - `family_directory_ingestion` for files under
    `data/ingest_pdfs/<profile>/<domain>/`.
- By hand: `tools/ingest_local.py` (or `docker compose run --rm ingest …`).
- Repair:
  - `tools/reindex_missing_chunks.py` (dry-run by default);
  - `tools/backfill_pages.py` (dry-run by default).

**Ways to query.**

- API: `/api/v1/hybrid-search`, `/ask`, `/stream`, `/ask-agentic`, and on
  `feat/agentic-stream` `/ask-agentic/stream`. Try them in Swagger at
  `:8000/docs`. `/api/v1/models` lists the models each backend
  serves.
- Gradio: `make gradio` (or `uv run python gradio_launcher.py`) →
  `127.0.0.1:7861`.
- Postgres from the host: `make inspect-db ARGS=…` (`tools/inspect_db.py`).
- The Telegram bot.
- The notebooks under `notebooks/`.

---

## What's pending

Open items, highest value first. Remove an item when it is done, and record
the outcome in History.

1. **Telegram bot and the cache key.** Do this **before changing the default
   backend or model**. The owner will probably deprecate the bot (2026-12-03):
   a chat bot is too small a surface for the agentic assistant over several
   corpora. Removing it also closes this item.
   - `src/services/telegram/bot.py` bypasses the LLM registry and always
     generates with `ollama/llama3.2:1b`.
   - Its `AskRequest` carries no `llm_backend` or `model`, so its answers are
     cached under the resolved default.
   - Harmless while the default is `ollama/llama3.2:1b`. Once the default
     changes, API requests can get bot answers labelled with the wrong
     backend.
   - Fix: route the bot through the registry, or key its requests on what it
     really generates.
2. **24 papers without text** (2026-11-27; 14 on 2026-11-11, and the DAG keeps
   adding).
   - They are not searchable at all.
   - On 2026-11-11, 5 `cs-ai` papers had PDFs over
     `PDF_PARSER__MAX_FILE_SIZE_MB=20` (21.7–47.1 MB).
   - Option: one backfill run with `PDF_PARSER__MAX_FILE_SIZE_MB=60` set only
     for that run, first on 2 papers. Docling on CPU may be slow or still
     fail; a failure leaves the paper as it is. This is a paid run.
3. **Visibility of skipped PDFs** (proposed 2026-11-11, not started).
   - Today the parser leaves a generic note
     (`parser_metadata = {"note": "PDF processing not available or failed"}`,
     `src/services/metadata_fetcher.py`). The real reason is only in the logs.
   - The PDF is downloaded before its size is checked
     (`src/services/pdf_parser/docling.py`).
   - `PaperRepository.get_unprocessed_papers` exists, but nothing calls it.
   - Improvements, in order:
     1. Store the skip reason (e.g. `{"skip_reason": "too_large", "size_mb":
        35.4, "limit_mb": 20}`).
     2. Report `pdf_processed=false` papers, e.g. in the DAG's verification
        task.
     3. Check the size before downloading (HTTP `HEAD`, `Content-Length`).
     4. Index title + abstract for papers without text.
4. **Backfill follow-ups** (Devin CLI audit, 2026-11-11, none blocking).
   - `format_plan_line` does not mark `page_check_failed` rows.
   - A paper with pages in Postgres but no paged chunk goes to `reparse`;
     indexing from Postgres would be cheaper.
   - Untested: `--no-dry-run` with `page_check_failed`, a missing `statuses`
     key, an `empty` state counted as a failure.
   - Minor:
     - page counts run while the Postgres session is open;
     - `--index-delay` is skipped after a failed index;
     - `sections_have_page` uses truthiness.
5. **Three seed rows with stale paths.** The first `family_directory_ingestion`
   run reported `missing=3`: their `pdf_url` still points to the old flat
   paths from before the files moved under `data/ingest_pdfs/<profile>/`.
   Harmless; the files were adopted by their new paths.
6. **Zero-chunk papers from 2026-11-09.** 8 papers stored by a DAG run around
   15:04 UTC ended with zero chunks; the recovery covered them. The cause in
   that run's Airflow log was never checked.
7. **Try the agentic stream on the real stack.** `feat/agentic-stream` is
   covered by unit tests with fake models only. After merging: `make api`,
   restart `make gradio`, ask one question on each backend, and check that
   the text appears while the answer is written and that Langfuse shows the
   graph's LLM calls under the request's trace (the #7 fix).
8. **Telegram setup docs.** How to create the bot and set
   `TELEGRAM__BOT_TOKEN` is not documented; `docs/agentic-rag/concepts.md`
   only points to the code.

---

## Do not run

**Never, without a new decision here:**

- `setup_indices(force=True)`: it recreates the index and drops every chunk.
- Writing vectors from another model, or zero/placeholder vectors, into
  `embedding`: it breaks kNN for everything already indexed.
- Changing the `embedding` dimension in place.
- Enabling Jina auto top-up.

**Only with the owner's approval for that exact command:**

- Anything that calls Jina:
  - `tools/reindex_missing_chunks.py --no-dry-run`
  - `tools/backfill_pages.py --no-dry-run`
  - `tools/ingest_local.py`
  - a manual DAG trigger
  - a notebook with `CALL_JINA` or `USE_JINA` set to `True`
- Anything that writes to OpenSearch or Postgres outside the scheduled DAGs.
- For implementing agents (D-006): any command that connects to the real
  Postgres, OpenSearch, API or LLM, including read-only dry-runs.
- `git push` and opening PRs (D-007).

If an approved command fails, stop and report it; do not try a variant
(INC-002).

**Before merging a change to container mounts or environment,** run it in
the container (INC-003); unit tests run outside it.

---

## History

Newest first. Entries before 2026-11-27 were moved here unchanged from the old
"Current state", which used to keep every update. Their "Next" lines describe
the plan at the time, not now.

### 2026-12-07

**Agentic answers stream as they are written; Langfuse callback fixed
(Claude, `feat/agentic-stream`).** The owner asked whether showing the
agent's steps was worth it. Measured first, on the DGX directly (one
streaming chat request to `deepseek-v4.1-flash` with the app's settings,
`reasoning_effort` low, script in the session scratchpad): first reasoning
token at 1.4 s, first answer token at 5.4 s, 258 words done at 19.3 s, so the
model thinks for ~4 s and then writes ~18 words/s. The API log for the
owner's three `/ask-agentic` runs that day: 41–57 s end to end, of which
10–23 s before generation and 30–36 s generating ~7,000–7,850 characters.
With streaming the text should start at ~15–28 s instead of 41–57 s. Steps
alone would not help much: generation is most of the wait.

- **API.** New `POST /api/v1/ask-agentic/stream`, same `AskRequest`,
  Server-Sent Events: `{"step": <node>}`, `{"chunk": <text>}`, a final
  `{"done": true, …}` with the `/ask-agentic` response fields, or
  `{"error": …}`. An empty question or an unconfigured backend is still a 422
  before the stream starts. `/ask-agentic` is unchanged.
- **Service.** `AgenticRAGService.ask_stream()` runs the same graph with
  `graph.astream(stream_mode=["tasks", "messages", "values"])` and forwards
  node starts and the `generate_answer` node's tokens; the other nodes'
  tokens (structured JSON) are dropped. No node changed: LangChain streams a
  node's `ainvoke` when LangGraph's message handler is attached. The run
  goes in its own task so the Langfuse span opens and closes in one context;
  closing the stream cancels it. `ask()` still uses `graph.ainvoke`.
- **Gradio.** `ask_agentic_streaming` replaces the timer-only handler: the
  timer now names the current step, then the answer appears as it is
  written (redrawn at most every 0.25 s), then the final answer with
  citations replaces it. An error after the text started keeps the text.
  A 404 from an old API says to run `make api`.
- **Pending #7 fixed.** Langfuse 3.9's `CallbackHandler` takes only
  `public_key` and `update_trace`; `get_callback_handler` passed
  `trace_name`, `user_id`, … and every agentic request logged a
  `TypeError`, so the graph's LLM calls were not traced. It now passes the
  public key only; trace attributes stay on the request span. The unused
  `trace_langgraph_agent` helper went with it.
- **Devin Review finding on PR #18.** OpenAPI listed the stream's 200
  response as `application/json`. The route now declares
  `response_class=StreamingResponse` and a `text/event-stream` 200 response;
  a test checks `/openapi.json`.

Tests: 21 new (service events and filtering, a real LangGraph graph with a
fake chat model, cancellation, router SSE and errors, Gradio reducer and
handler, SSE parsing over `httpx.MockTransport`, the Langfuse handler);
`uv run pytest`: 533 passed. Not tried against the running API or in a
browser (pending #7).

**Gradio shows that a question is running (Claude,
`feat/gradio-ask-progress`).** The owner reported that after clicking Ask the
page looked frozen until the answer came. Gradio's own indicator was a small
"processing" counter over the output areas. Ask and Enter now run
`ask_agentic_with_progress`, an async generator that starts `ask_agentic` as a
task and yields every second: the answer area shows "⏳ Working… N s" with the
backend and model, and the Ask button and the question are locked so Enter
cannot start a second run. The result unlocks both. Leaving the page cancels
the request. Gradio's overlay is hidden for these events. Tests: 5 new
(`format_progress`, inputs locked until the answer, empty question);
`uv run pytest`: 513 passed. `create_gradio_interface()` builds. Not tried in
a browser.

**DGX: `qwen3.8-flash-next` replaced by `qwen4-35b-a3b` (Claude,
`docs/dgx-qwen4`).** The DGX operator announced the swap. Probes on
2026-12-07 with `curl`, using the existing `DGX__API_KEY`:
- `https://dgx.skymantics.net/v1/models` lists `qwen4-35b-a3b` (vLLM,
  `max_model_len` 262,144), `qwen3.8-flash-next` (same) and
  `deepseek-v4.1-flash` (SGLang, 1,048,576).
- A chat with `max_tokens` 300 sent to `qwen3.8-flash-next` and one sent to
  `qwen4-35b-a3b` both returned 200 with `"model": "qwen4-35b-a3b"`: the old
  id is an alias. Listing a model does not prove it is served.
- The running API's `GET /api/v1/models` already listed `qwen4-35b-a3b`; the
  Gradio dropdown shows it after a page reload. Nothing in `.env` names it.

`dgx-backend.md` now has a table of the endpoint's models, notes the alias,
and says the context window comes from the server. The example in the
`/models` schema uses the new id. `DGX__MODEL` stays `deepseek-v4.1-flash`.

**First `/ask-agentic` run on `deepseek-v4.1-flash` (2026-12-03, owner in
Gradio, timings from the API log).** Question on IPF/IPU solver design,
`synthetic-population` domain: guardrail 7.8 s, retrieval ~1 s, grading
14.4 s, generation 197.8 s (7,383-character answer, 2 sources); 3 min 41 s
end to end, HTTP 200. `/ask-agentic` does not stream, so Gradio shows only
its "processing" timer meanwhile. The same log shows `Error creating
CallbackHandler: ... unexpected keyword argument 'trace_name'` on every
agentic request (see What's pending).

### 2026-12-03

**`make api` (Claude, `chore/make-api`, stacked on `fix/gradio-model-picker`).**
New Makefile target for the most repeated step after a merge: `docker compose
up -d --build --force-recreate api`, then it polls `/api/v1/health` for up to
120 s and prints it with `jq`. `--force-recreate` because the container reads
`.env` only when it is created. `AGENTS.md`, `README.md`, this log and the docs
that gave the long command now say `make api`. `dgx-backend.md` said
`docker compose restart api` after an `.env` change, which keeps the old
environment; corrected. Not run: it rebuilds the real API, which is the
owner's step. `make -n api` prints the expected commands. Devin Review found
that `curl -sf … | jq .` exited 0 when the API never answered (`jq` accepts
empty input); the final check now stores the response and fails with the logs
hint when `curl` fails. Checked with that line against a closed port (exit 2,
message printed) and a local `http.server` serving `{"status":"ok"}` (JSON
printed, exit 0). A second finding: the wait counted sleeps only, and a
`/health` request stuck on a stalled DGX probe (300 s default timeout) could
hold it well past 120 s. One deadline (`API_WAIT`, default 120 s) now covers
the whole wait; each `curl` gets `--max-time` set to the seconds left.
Checked with `make api` against port 18999, the `docker compose` line
removed: closed port and a server that accepts but never answers both fail
after 5 s with `API_WAIT=5`; a server that starts after 3 s prints its JSON
after 4 s.

**Gradio model picker fixes (Claude, `fix/gradio-model-picker`).** Devin Review
flagged three problems on PR #13 after it was merged. All three were confirmed
by reading the installed Gradio 5.45.0 and the clients:
1. *Labels sent as model ids.* The single-select dropdown's blur handler does
   `value = input_text` when `allow_custom_value` is on, and `input_text` is
   the visible label. Focusing and leaving "Backend default (…)" sent that
   label; picking "deepseek-v4.1-flash (default)" sent the suffix too.
   Choices are now plain ids, and the default is pre-selected and named in
   the note.
2. *Examples erased the list.* `gr.Examples.load_example` returns
   `update(value=…, **component_props)` with the build-time props, so a click
   restored the empty model list and offered `dgx` again when it is not
   configured. A `load_input_event.then(on_example_loaded)` puts both lists
   back and keeps the example's values.
3. *One stalled backend hid all models.* The router listed the backends one
   after the other with the clients' 300 s generation timeouts, and Gradio
   gives up after 15 s. Each backend is now listed in parallel, with
   `asyncio.wait_for` and 5 s (`LIST_TIMEOUT_SECONDS`), and a timeout becomes
   that backend's `error`.

A second Devin Review pass on the fix PR found a fourth problem, confirmed in
`split_model_prefix`:
4. *Prefix-like ids misrouted.* Once the picker sent the default explicitly,
   an id such as `dgx:latest` on Ollama, `ollama/foo` as `DGX__MODEL`, or a
   bare `dgx` was read by the API as a backend prefix and routed to the other
   backend. Before PR #13 the default was sent as `model: null` and never
   parsed. `qualify_model_id` now puts the listing backend in front of such
   ids (`ollama/dgx:latest`); the API strips only the first prefix. This
   applies to every listed id, not only the default.

Tests: `uv run pytest`: 508 passed, including a check that every listed id
resolves through `resolve_llm_target` to the backend that listed it. `create_gradio_interface()` builds. The
blur behaviour was read in the frontend bundle, not tried in a browser.

**Gradio model dropdown filled from the backends (Claude,
`feat/gradio-model-selector`, stacked on `docs/dgx-deepseek-stack`).** The DGX
now serves two models (`deepseek-v4.1-flash`, `qwen3.8-flash-next`), and the
owner asked for a picker that follows the endpoint instead of a fixed list.
- New `GET /api/v1/models` (`src/routers/models.py`): default backend, then
  per configured backend its default model, the ids it lists right now
  (Ollama `/api/tags`, DGX `/v1/models`) and an `error` when listing fails.
  The DGX entry only appears when `DGX__API_URL` is set.
- `DGXClient.list_models()`; `health_check()` now uses it.
- Gradio: the free-text "Model (optional)" field became a dropdown under the
  backend control, outside the collapsed options. First entry "Backend
  default (…)" sends `model: null`. Switching backends (`.input`, so examples
  keep their model) shows that backend's list. Typed ids and `dgx/` prefixes
  still work. The list is read once per page load.
- Tests: 10 new (3 router, 3 DGX client with `httpx.MockTransport`, 4
  `model_choices`); `uv run pytest`: 498 passed. `create_gradio_interface()`
  builds. Not tried against the running API or in a browser: needs the API
  rebuilt from this branch.

**DGX moved to the SGLang DeepSeek stack (Claude, `docs/dgx-deepseek-stack`).**
The owner reported that the DGX operator changed the serving setup. Probes on
2026-12-03 (`curl`, read-only except one-token chat completions):
- `https://coder.skymantics.net/v1/models` and `/chat/completions`: HTTP 530,
  Cloudflare `error code: 1033`. `/api/v1/health` reported `dgx` unhealthy
  with the same 530; database, OpenSearch and Ollama healthy.
- `ollama2.skymantics.net`: no DNS record.
- `https://dgx.skymantics.net/v1/models`: 200, serves `qwen3.8-flash-next`
  (vLLM, 262,144 ctx) and `deepseek-v4.1-flash` (SGLang, 1,048,576 ctx).
- Chat on `deepseek-v4.1-flash` with the existing `DGX__API_KEY`, `max_tokens=1`:
  200. With `reasoning_effort=low` and a strict `json_schema`
  `response_format`, `max_tokens=600`: content `{"ok": true}`, `stop`, 55
  reasoning tokens out of 61. With `max_tokens=40` the reasoning used the whole
  budget and the content was empty, so `DGX__MAX_TOKENS=8192` stays.

Model swap in local `.env` (not in git):
- Before: `DGX__API_URL=https://coder.skymantics.net/v1`,
  `DGX__MODEL=qwen3.8-flash-next` (vLLM). The docs still showed the older
  `Qwen/Qwen3-Coder-Next-FP8`.
- After: `DGX__API_URL=https://dgx.skymantics.net/v1`,
  `DGX__MODEL=deepseek-v4.1-flash` (SGLang).
- The other `DGX__*` values and the bearer token are unchanged.
- `qwen3.8-flash-next` is still listed on the new endpoint but was not tested
  there.
The branch updates `docs/development/dgx-backend.md` (setup, examples, a 530 /
1033 row in the error table), the `.env.example` and `src/config.py` comments,
and the example model id in the `/ask` schema description, the
`backends.py` error message and the Gradio placeholder. No behaviour changed;
the test fixtures keep `Qwen/Qwen3-Coder-Next-FP8` as a sample id with slashes.
The API container still has to be restarted to read the new `.env`.

### 2026-11-27

**Decision-log check: renames to README no longer hide code removals (Devin,
`fix/decision-log-renames`).** Two Devin Review findings on PR #10:
1. *Renames.* `git diff --name-only` lists only the destination of a detected
   rename, so moving a DAG to `airflow/dags/README.md` showed only the README,
   which is exempt, and passed without a log entry. The diff now uses
   `--no-renames`: the old path counts as a deletion.
2. *Snapshot.* PR #10 added History but left "Current state" without the
   check. "Current state" now lists PR #9 and #10 and describes the check.
   "What's pending" was still true and is unchanged.

Devin Review on this branch then found that, with `--no-renames`, moving or
deleting this file listed its path as changed and passed the check. The log
now counts as updated only when it is added or modified
(`--diff-filter=AM`).

Tested the workflow script on throwaway commits in a scratch clone: a DAG
renamed to `README.md` fails (passed before the fix); a README-only edit
passes; a DAG renamed to `README.md` plus a log update passes; a DAG edit
with the log moved or deleted fails; a DAG edit plus a log update passes.

**Decision-log check fixed after Devin Review on PR #9 (Claude,
`fix/decision-log-check`).** Three flags, all confirmed:
1. *Base changes skewed the diff.* `git diff BASE HEAD` counted what `main`
   gained after the PR branched: a log update on `main` let a code PR pass,
   and a code change on `main` failed a docs PR. Now `BASE...HEAD` (only the
   PR's own changes since the merge base).
2. *`.env.example` was not checked.* The quickstart copies it into `.env`; it
   now requires a log update.
3. *README-only edits failed.* `README.md` files under `airflow/`,
   `notebooks/` and `agentic-playbooks/` no longer count as code. Playbook
   `PROMPT.md` / `SKILL.md` / `SPEC.md` still do: they are agent instructions.

Tested the workflow script on throwaway commits in a scratch clone: code
from an old base with a later log update on `main` fails; docs from an old
base passes; README-only passes; `.env.example` fails; a playbook `SKILL.md`
fails; code plus log passes.

**Decision log restructured (Claude, `docs/agent-handoff`).**
- "Current state" is now a short snapshot that is rewritten each time.
- Open items moved to "What's pending", and the rules to "Do not run".
- Every earlier update moved to this History section unchanged.
- `AGENTS.md` applies to any agent and any task, and lists the working rules.
- New PR check `.github/workflows/decision-log.yml`: a PR to `main` that
  changes code or runtime config (`src/`, `airflow/`, `tools/`, `config/`,
  `notebooks/`, `compose.yml`, `Makefile`, `pyproject.toml`, …) fails unless
  it also changes this file. The label `skip-decision-log` bypasses it.
  Direct pushes to `main` are not checked. Simulated on past ranges: it fails
  the two Makefile-only commits (`35bfd3e`, `ed52c6f`) and passes PR #8.
- No code or data change.

### 2026-11-18

**Airflow operator map (2026-11-18, Grok).** Added
`docs/airflow-dag/README.md`: the two scheduled DAGs
(`arxiv_paper_ingestion` weekdays 06:00 UTC, `family_directory_ingestion` Mon
& Thu 07:00 UTC) and the `docker compose run --rm ingest …` command that
creates a container, runs `tools/ingest_local.py`, and deletes it. Linked from
the root README, `docs/README.md`, `airflow/README.md`,
`docs/ingestion/README.md`, `docs/ingestion/local-source.md`, and the Airflow
concepts and debugging pages. No pipeline, index, or schedule change.

### 2026-11-12

**Operator README + concept notebooks (2026-11-12, Devin,
`docs/operator-readme`, pushed to origin for audit — no PR).** Root `README.md`
was rewritten as a one-screen operator quickstart: prerequisites, `make
start`/`health`, the Compose service table (Langfuse web on host port **3001**),
DGX described as a remote backend (not a container), the `ingest` profile, the
Gradio launcher (`uv run python gradio_launcher.py` → `127.0.0.1:7861`,
`docs/gradio-demo.md`), the three DAGs under `airflow/dags/`
(`arxiv_paper_ingestion`, `family_directory_ingestion`, unscheduled
`hello_world_week1`), Dev Tools link, Jina key location, and three read-only
`psql` checks. `notebooks/week1`–`week7` were deleted; the tree now has three
concept notebooks plus `notebooks/README.md`:
`parsing/docling_toy.ipynb` (Docling → `PdfContent`, local PDF only, no
Airflow/Postgres/Jina), `retrieval/chunking_and_embeddings.ipynb` (Postgres →
`TextChunker` → optional gated Jina call + read-only OpenSearch check), and
`rag/linear_vs_agentic.ipynb` (in-process cache hit/miss + compiled-graph state
for out-of-scope / relevant / rewrite paths; calls the LLM when run). Week
material was folded into existing docs: chunking parameters →
`hybrid-search/concepts.md`, Dev Tools intro + `terms`/`boosting`/`should`
shapes → `hybrid-search/opensearch-queries.md`, DAG table +
`hello_world_week1` → `airflow-dag/concepts.md`, state/context/conditional
edges + Telegram pointer → `agentic-rag/concepts.md`, dashboard reading →
`agentic-rag/langfuse-setup.md`. Audit pass (Grok + Claude) on the same
branch: notebooks gained a repo-root bootstrap cell (`compose.yml`
walk-up, `os.chdir`, `sys.path`) and localhost host overrides before the
first `src` import; `linear_vs_agentic` defaults `USE_JINA=False`
(BM25-only, no Jina) and documents its LLM/OpenSearch/Redis/Langfuse side
effects; `chunking_and_embeddings` states the Postgres `startup()`
`papers.source` backfill and reads overlap from chunk metadata;
`docling_toy` defaults to `data/ingest_pdfs/operational/irs-2025/p596.pdf`;
README gained the Ollama model pull, Langfuse worker port 3030, and the
Python 3.12 pin; Makefile `health` probes `/api/v1/health`; concepts docs
corrected (`AgentState` fields, literal section thresholds). No code,
Compose, DAG, index, or embedding changes; no notebook was executed; no
index run, Jina call, or OpenSearch write happened in this task.

**Gradio demo merged (2026-11-12).** PR #7 (`43f4cf0`): "ARA — Semantic
Evidence Desk", `uv run python gradio_launcher.py` → `127.0.0.1:7861`, calls
`POST /ask-agentic` with `domains` and `llm_backend`; usage in
`docs/gradio-demo.md`. Audited by Grok and Claude, fixes in `2030b9f`.
`family_directory_ingestion` is unpaused (PR #6 `8f6626c` merged, Airflow
recreated).

**Stale API container.** `ara-api` runs an image built 2026-08-28, before
the DGX backend (`9af0af8`). Its `/health` has no `services.dgx`, so Gradio
hides DGX, and its `AskRequest` has no `llm_backend`: the field is silently
dropped and every ask goes to Ollama. Fix: `docker compose up -d --build api`
(no Jina, no OpenSearch writes), then check that `/api/v1/health` lists
`dgx`. After code changes that the API serves, rebuild it.

**`family_directory_ingestion` live (2026-11-12).** PR #5 merged
(`0503f2b`), Airflow recreated with the read-only mounts. First run (via
`airflow tasks test`, the DAG was still paused then): `adopted=3`
(`ye-2009-ipu`, `irs:p596-2025`, `irs:i1040sf-2025`), `missing=3` from the
seed (their `pdf_url` still points to the old flat paths), `failed=0`, no
Jina call, no OpenSearch write (3 read-only `_count` requests). Second run:
"nothing to do (3 file(s) seen, all unchanged)". The run first failed on
INC-003, patched in the container and fixed on `fix/airflow-arxiv-cache-dir`.
Next: merge that fix, recreate Airflow, unpause the DAG; then audit the
Gradio branch (`feat/gradio-agentic-demo`).

### 2026-11-11

**Devin Review fixes on PR #5 (Claude, 2026-11-11, `feat/family-ingestion-dag`).**
Four flags, all confirmed against the code and fixed:
1. *Failed revision sealed with old text.* `HybridIndexingService` classified
   a paper as `success` whenever the ids read back equalled `{id}:0..n-1`. A
   revision with the same chunk count re-uses those ids, so a bulk that wrote
   nothing still read back as success and the DAG stored the new hash over
   the old text. `success` now requires the expected ids **and** a complete
   bulk; a raised or partial bulk with matching ids is `mixed_chunks`. This
   closes the blind spot noted in the 2026-11-09 review. A bulk failure only
   downgrades a state, never upgrades one (D-006 still holds).
2. *Same file name in two domains.* `derive_doc_id` omits the domain for
   `scientific`, so both files resolved to one id and overwrote each other on
   every run. Colliding ids are now reported as `id_collision` and neither
   file is ingested until `config/ingest_ids.yaml` separates them.
3. *Move to another domain kept the old tags.* A same-hash file in a domain
   the row lacks (or an adoption into one) is now re-ingested so the tag
   reaches Postgres and the chunks; moves within a known domain stay
   path-only.
4. *Revisions replaced curated titles.* Re-ingests now pass the stored title,
   authors and published date; the abstract is re-derived.

9 tests added (6 fail on the previous code); 469 unit tests pass.

**Family directory DAG implemented (Devin, 2026-11-11, branch
`feat/family-ingestion-dag`, not pushed).** Second ingestion DAG
`family_directory_ingestion` (`0 7 * * 1,4`, `catchup=False`,
`max_active_runs=1`, `retries=0` — the next scheduled run is the retry so a
failing file is not re-embedded 3× per run) walks
`data/ingest_pdfs/<profile>/<domain>/<file>` —
`profile` is the family (`scientific`, `operational`), the immediate
subdirectory is the domain tag. Change detection is the sha256 of the content
plus the path relative to the ingest root, stored on the `papers` row in two
new additive columns (`content_hash`, `source_path`; `_ensure_papers_file_state_columns`
in `PostgreSQLDatabase.startup`, same pattern as `domains`/`source`). Unchanged
runs parse nothing, call no Jina and write nothing to OpenSearch. New and
revised files go through `src/services/ingestion/local.py` — the same module
`tools/ingest_local.py` now delegates to — so both paths share parsing,
paper building, upsert and indexing (`setup_indices(force=False)`).
`config/ingest_ids.yaml` maps `<profile>/<domain>/<file>` to a doc id and wins
over `derive_doc_id` (seeded with `ye-2009-ipu`, `irs:p596-2025`,
`irs:i1040sf-2025` so the DAG adopts the hand-ingested rows instead of
duplicating them); if the manifest is missing the run fails before
processing. A stored `file://` pdf_url containing `data/ingest_pdfs/` is
resolved under the mounted root for the seed step; other `file://` URLs are
ignored. Seed/adoption require a read-only `count` of chunks for the
`arxiv_id` in OpenSearch — zero chunks means the row was never indexed, so
the file is re-ingested instead of adopted/seeded; a failed count is
reported as a failure. A chunk count cannot distinguish a complete index
from a partial one, so a *new* file whose index write does not fully
succeed (`mixed_chunks`, `failed`, `failed_no_write`, post-upsert error)
gets `content_hash = "retry"` — a sentinel that seed/adoption ignore
(empty-hash only) and the walk re-ingests as a reported "retried" run;
failed revisions keep their old real hash, parse errors leave no row, and
the CLI stores the same sentinel for failed hand ingests under
`data/ingest_pdfs/`. Nothing is ever deleted. Residual adoption cases: a
crash mid-bulk can leave some chunks, and an old empty-hash row whose file
was replaced on disk before the first run adopts the new file's hash over
the old index. Seed/adoption/path-only moves never call Jina or reindex;
hash and path are
stored only after the indexer's read-back says `success`, so failed files are
retried next run and never block siblings. PDFs over
`pdf_parser.max_file_size_mb` are skipped inside `ingest_document` before the
parser (`skipped_size`, reported by both DAG and CLI as a size skip, not a
failure). The CLI saves `content_hash`/`source_path` after a successful
index when the file is under `data/ingest_pdfs/`, so the DAG does not
re-embed a manual ingest. `compose.yml` gained read-only mounts
`./data/ingest_pdfs:/opt/airflow/data/ingest_pdfs:ro` and
`./config:/opt/airflow/config:ro`; until the owner recreates the container
(`docker compose up -d airflow`) the task fails with "ingest root not found".
Full unit suite passes. **Not done / pending owner:** the additive columns
are applied by `startup()` on next Airflow/API boot — no manual migration was
run; the DAG has not been triggered.

**Gradio demo (2026-11-11, Devin, `feat/gradio-agentic-demo`).** The demo calls `POST /ask-agentic` with `domains` and `llm_backend`; usage notes in `docs/gradio-demo.md`.

**Where we are (2026-11-11).** `feat/dgx-connection` is merged into `main`
(PR #3, merge commit `eb37303`): the indexer fix (D-003/D-006), the recovery
of the 219 papers, the local re-ingests, the `source` fill, the `cs-ai` page
backfill and the Devin Review fixes are all on `main`. Airflow and the API run
`main`. Next: three implementation tasks drafted by Grok and reviewed by
Claude, run by Devin in separate git worktrees from `main` —
`feat/family-ingestion-dag` (second DAG, per-family directories; implemented,
see above) and `feat/gradio-agentic-demo` in parallel, then
`docs/operator-readme` last so it describes the merged tree. Audit: Grok
against each prompt, then Claude.

**Devin Review fixes before merging to `main` (Claude, 2026-11-11).** Three
flags on the `feat/dgx-connection` → `main` PR:

1. *Fixed.* `tools/backfill_pages.py` ignored the indexer's returned state
   (it reports failures in stats since D-003/D-006, it does not raise) and
   counted a failed paper as indexed. It also upserts the parsed sections
   (with pages) before indexing, so a failed index left pages in Postgres
   only, and `skip_has_pages` (Postgres-only) skipped that paper forever. Now
   the backfill reads the index state (anything but `success` is listed as
   `index_failed`, exit 1), and a paper with paged sections is skipped only if
   OpenSearch holds at least one chunk with `page_start`; zero → `reparse`.
   If that read fails the paper stays skipped, is reported as
   `page_check_failed`, and the run exits 1.
2. *Fixed.* The exact-match cache keyed on the raw `llm_backend`/`model`
   fields, so after changing `LLM_BACKEND` a request without them could get an
   answer cached under the previous backend. The key now uses the resolved
   `backend/model` label (`resolve_llm_target`); existing cache entries miss
   once.
3. *Not changed, by design.* `sections_have_page` skips a paper when any
   section has a page, so sections the parser could not place keep no page.
   Re-parsing the same PDF yields the same partial result, so reprocessing
   would re-embed every run without gaining a page. The OpenSearch check in
   (1) uses "at least one paged chunk" for the same reason.

17 tests added (362 unit tests pass). Read-only dry-runs after the fix found
no healthy paper sent back to `reparse`: the only `reparse` rows are the 14
papers without text (`cs-ai` 5, `knowledge-graphs` 7, `graph-traversal` 2).

**Page backfill, rest of `cs-ai` (Claude, 2026-11-11).** 42 indexed, 5 skipped
(PDF > 20 MB), 0 failed, 0 mixed chunks, exit 0. All 42 papers now have
`page_start` on every chunk: 1,457 chunks, 1,334,476 tokens (915/chunk).
Some of them were papers without text whose earlier parse had failed for a
reason other than size; they are now searchable. After the run (read-only
checks): OpenSearch 13,914 chunks from 428 papers, none without `embedding`
or `source`; chunks without `page_start` dropped from 1,129 to **8**, all in
the two FAA YAML/Markdown docs (no pages by nature). Postgres holds 442
papers (the DAG keeps adding), 14 without text. Recovery dry-run:
`to_index=0 skip_no_text=14 error=0`. Jina spend since the top-up, all runs
in this log: ~8.6M tokens (expected balance ~991.2M).

**Page backfill test (Claude, 2026-11-11, approved by owner).**
`backfill_pages.py --domains cs-ai --limit 5 --no-dry-run`: 1 indexed, 4
skipped. `2606.06492v1` went from 0 to 55/55 chunks with `page_start` (pages
1–26, 53,648 tokens, 975/chunk); its stable ids matched the recovery's, so the
post-bulk delete removed 0 chunks. The 4 skipped are papers without text whose
PDF exceeds `PDF_PARSER__MAX_FILE_SIZE_MB=20` (21.7–47.1 MB): this is why they
never had text. The size check runs before embedding, so they cost no tokens
and stayed as they were. The rest of `cs-ai` was then started without
`--limit` (large PDFs skip the same way).

### 2026-11-10

**Next step (2026-11-10).** Recovery of the 219 is done (see "Recovery
complete" above). Pick the next open item: fill `source` for the 45 papers
(no Jina), re-ingest `ye-2009-ipu` / IRS / FAA one at a time, re-parse the 34
`2606.*` papers without pages, or the 21+1 papers without text. Then PR
`feat/dgx-connection` → `main` (merge commit, not squash: this log cites
commit hashes).

**Page backfill dry-run (2026-11-10, read-only).** `tools/backfill_pages.py
--domains cs-ai` plans `reparse=48 skip_has_pages=16`: the `2606.*` papers
without pages plus papers without text whose original parse failed
(`pdf_processed=false`, "PDF processing not available or failed").

**Local documents re-ingested (Claude, 2026-11-10, approved by owner).** With
`tools/ingest_local.py` and the fixed indexer, one at a time, passing
`--title` so the stored title is not replaced by the file name:

| Doc | Chunks | With page | Pages | Tokens |
|---|---|---|---|---|
| `ye-2009-ipu` | 25 | 25 | 2–20 | 25,250 |
| `irs:p596-2025` | 54 | 54 | 2–37 | 40,327 |

Both `success`, stable ids, `source=local`, titles and domains kept.
`irs:i1040sf-2025` already had pages (33/33). The two FAA docs are YAML and
Markdown: they have no pages, so re-ingesting them adds nothing; their
`source` was fixed by the update above.

**Source filled (Claude, 2026-11-10, approved by owner).** The 45 papers whose
chunks had an empty `source` (1,317 chunks: 40 `arxiv`, 5 `local`) got the value
stored in Postgres through one `_update_by_query` per paper, filtered to chunks
without `arxiv`/`local`. No Jina call. The index keeps embeddings in `_source`
(no `_source` excludes), so vectors survive the rewrite; checked per paper:
same chunk count, every chunk still has a 1,024-dim `embedding`, and a kNN
query with a chunk's own vector returns that chunk first. Pilot on
`ye-2009-ipu`, then the other 44: 45/45 OK. Index now: 13,235 chunks,
`arxiv` 13,115, `local` 120, none without `source` or `embedding`.

**Recovery complete (Claude, 2026-11-10, approved by owner).** The 214
remaining papers were indexed from `feat/dgx-connection` in four batches
(`--limit 50` ×3, then `--limit 64`): 214/214 `success`, no failure, no mixed
chunks, exit 0 every time.

| Batch | Papers | Chunks | With page | Tokens | Tokens/chunk |
|---|---|---|---|---|---|
| Test (2026-11-09) | 5 | 93 | 93 | 85,114 | 915 |
| 1 | 50 | 1,917 | 1,917 | 2,079,439 | 1,085 |
| 2 | 50 | 1,741 | 1,741 | 1,710,122 | 982 |
| 3 | 50 | 1,396 | 1,396 | 1,384,342 | 992 |
| 4 | 64 | 1,970 | 1,193 | 1,884,366 | 957 |
| **Total** | **219** | **7,117** | **6,340** | **7,143,383** | **~1,004** |

After the last batch (read-only checks): OpenSearch holds 13,235 chunks from
413 papers, none without `embedding`; dry-run gives `to_index=0
already_recovered=221 skip_has_chunks=192 skip_no_text=22 error=0`. Expected
Jina balance ~992.66M (999,799,235 minus the runs above, minus DAG usage).

24 papers in batch 4 (all arXiv `2606.*`, 777 chunks) were indexed **without
`page_start`**: their sections in Postgres have no page data. They are
searchable, but their passages are left out of `citations`. Chunks without
`page_start` are now 1,129 (352 before + 777).

**Exit code fix (Claude, 2026-11-10, branch `fix/reindex-exit-on-unread`).**
Devin Review flagged that a paper whose chunk ids could not be read lands in
`error`, is never selected, and the script still exited 0. Now the script
indexes the readable papers as before but exits 1 (dry-run included) and
prints `unread: N paper(s) ...` when any paper is in `error`. 3 tests added
(350 unit tests pass). Read-only dry-run on 2026-11-10:
`to_index=214 already_recovered=7 skip_has_chunks=192 skip_no_text=22 error=0`
(exit 0). The 7 recovered are the 5 from the paid test plus 2 papers the DAG
indexed on 2026-11-10 with the new indexer (stable ids, complete); the DAG
also stored 1 paper without text. Postgres now holds 435 papers.

### 2026-11-09

**Paid test run (Claude, 2026-11-09, approved by owner).**
`tools/reindex_missing_chunks.py --limit 5 --no-dry-run` on
`fix/indexer-stable-ids`: 5/5 `success`, 93 chunks, all with `page_start`,
85,114 tokens (915 per chunk on average, range 734–1,058). Verified in
OpenSearch: every chunk has a stable id and `source=arxiv`; index now holds
6,150 chunks from 197 papers. Expected Jina balance afterwards: ~999,714,121.
Next: PR `fix/indexer-stable-ids` → `feat/dgx-connection`, then the remaining
214 papers in batches.

**Review (Claude, 2026-11-09).** The branch matches D-003/D-004/D-006 and the
dry-run matches the measured state. One fix was applied on the same branch:
a chunker error, or a bad field while building the chunk documents, used to
raise out of `index_papers_batch` and stop the DAG batch at that paper. Now
the chunker error is `failed` (no I/O, no tokens), the document-building error
is classified by reading ids back (tokens reported), and `index_papers_batch`
catches any unexpected per-paper error as `failed` and keeps going. 3 tests
added (347 unit tests pass). The known blind spot of id-based classification
(re-index of an already-complete paper whose bulk writes nothing reads as
success with old text) is documented in `_classify_state`.

**Live code note.** Airflow mounts `./src` and `./airflow/dags` from the
working tree, so the DAG runs whatever branch is checked out. With
`fix/indexer-stable-ids` checked out, the next scheduled run (weekdays 06:00
UTC) uses the new indexer.

**Where we are.** The indexer fix and the recovery script are implemented on
branch `fix/indexer-stable-ids` (commit `b5ffbcd`, on top of `d5b1d78`). All
344 unit tests pass with Jina and OpenSearch mocked. The dry-run of
`tools/reindex_missing_chunks.py` ran read-only against real Postgres and
OpenSearch and classified all 432 papers with zero errors.

**What was implemented (D-003, D-004, D-006).**

- `index_paper` now chunks, snapshots the paper's chunk `_id`s, embeds every
  Jina batch, bulks with stable `_id`s (`{arxiv_id}:{chunk_index}`, also in
  `_source.chunk_id`), deletes only ids outside the new set after a complete
  bulk, and classifies the paper by reading the ids back: `success`, `empty`,
  `failed_no_write`, `mixed_chunks` or `failed`.
- `index_papers_batch` no longer deletes up front (`replace_existing` is a
  no-op kept for callers); it aggregates per-state counts and `total_tokens`.
  `reindex_paper` is `index_paper`.
- `jina_client.embed_passages` still returns only vectors; billed tokens are
  on `last_total_tokens` (sum of `usage.total_tokens` over batches that
  answered 200, preserved across a mid-call failure).
- The DAG task processes the whole batch and raises when `total_errors > 0`;
  its docstring notes an Airflow retry re-embeds idempotently.
- `ingest_local.py` reports `indexed` only on read-back `success`
  (`chunks_mixtos`/`index_failed` exit non-zero) and the `--skip-index`
  `pdf_path` NameError is fixed.
- `tools/reindex_missing_chunks.py`: dry-run by default, reads Postgres and
  OpenSearch chunk ids only, never calls Jina in dry-run, `--limit N` caps
  papers indexed, `--no-dry-run` stops on the first
  failed/failed_no_write/mixed_chunks paper and prints tokens per paper and
  per run.

**Dry-run output (2026-11-09, read-only):**

```
to_index=219 already_recovered=0 skip_has_chunks=192 skip_no_text=21 error=0 selected=219
```

Matches the measured state: the 219 papers with text and zero chunks would
be indexed; the 192 already-indexed papers (including the 5 locals) are
skipped because all their ids are random; the 21 text-less papers are
skipped.

**Measured on 2026-11-09** (read-only queries to Postgres and OpenSearch):

| | Value |
|---|---|
| Papers in Postgres | 432 (427 `arxiv`, 5 `local`) |
| Papers with chunks in OpenSearch | 192 (6,057 chunks, all with a Jina v3 `embedding`) |
| Papers with zero chunks | 240, all `arxiv`; 219 with text in Postgres, 21 without |
| Of the 219, papers with some section lacking `page_start` | ~24 (rough string match) |
| Chunks without `page_start` | 352: `ye-2009-ipu` (25), `irs:p596-2025` (54), 2 FAA docs, 10 arXiv `2606.*` papers |
| Chunks with `source=local` | 0. 45 papers (the 5 locals + ~40 arXiv) have empty `source` in OpenSearch |
| Jina balance (dashboard) | 999,799,235 tokens |

**Do not run from a checkout without the indexer fix (D-003).** D-003 is merged
into `feat/dgx-connection` (PR #1, 2026-11-10) but **not into `main` yet**. From
`main` (or any branch without it), these still delete before embedding:

- `tools/backfill_pages.py --no-dry-run`. Its `skip_has_pages` also skips
  papers whose Postgres sections already have pages.
- `tools/ingest_local.py` on a document that already has chunks
  (`replace_existing=True` deletes first).
- Manual re-runs of the Airflow ingestion DAG over papers already indexed.
- `reindex_paper` (deletes first; nothing calls it today).

**To look at later.** 8 papers stored by a DAG run on 2026-11-09 ~15:04 UTC
ended with zero chunks (5 of them were the paid test). Check that run's
Airflow log; the recovery script covers the remaining ones either way.

---

## Decisions

### D-007 — Only the owner pushes (2026-11-09)

- **Decision.** No agent runs `git push` or opens PRs in this repo. Agents
  commit locally on their branch and hand the exact push command to the
  owner. Prompts for other agents must say so.
- **Why.** INC-002: after an approved push failed, an agent kept trying other
  authentication paths without asking.
- **By.** Owner.

### D-006 — Classify each paper by reading its chunk ids; confirm risky commands (2026-11-09)

- **Decision (refines D-003).** The indexer never infers a paper's state from
  an exception or from the counts `helpers.bulk` returns: `BulkIndexError` is
  raised even after part of the bulk was written. It records the paper's
  `_id`s before the bulk, reads them again after the bulk (even if it raised)
  and after the delete, and classifies from what it read:
  - **success:** ids are exactly `{arxiv_id}:0..n-1`;
  - **failed, nothing written:** ids equal the ones before the bulk;
  - **mixed chunks** (warning, not success): ids changed but are not the full
    new set; logged with the phrase "chunks mixtos" and the `arxiv_id`;
  - **failed:** the read after the bulk could not be done;
  - **empty:** the chunker produced nothing; not a failure, no Jina call.
- **Decision (process).** Devin may run unit tests with mocks without asking.
  Any command that connects to the real Postgres or OpenSearch (including the
  read-only dry-run), any `git push` / PR, or any dependency change needs an
  explicit approval from the owner for that exact command. Calls to Jina and
  writes to OpenSearch stay forbidden in this stage, approval or not. Devin's
  delivery lists every non-test command it ran.
- **Why.** Partial bulks are real; only a read tells them apart. The owner
  prefers auditing explicit confirmation requests over technical blocks.
- **By.** Claude proposed; Grok integrated; owner chose the confirmation
  protocol.

### D-005 — Devin implements; no paid or destructive runs (2026-11-09)

- **Decision.** Devin implements D-003 and D-004 from a self-contained prompt
  drafted by Grok and reviewed by Claude. Devin delivers code, green tests, and
  the recovery script's dry-run output. Devin does **not** run anything that
  calls Jina or writes to OpenSearch. The owner decides the first paid run.
- **Why.** Keep any mistake in code review, before it touches data or tokens.
- **By.** Owner.

### D-004 — Recover the 219 from Postgres with a new script (2026-11-09)

- **Decision.** New script `tools/reindex_missing_chunks.py`: reads Postgres,
  keeps papers with `raw_text` or non-empty sections, asks OpenSearch for the
  chunk count per `arxiv_id`, and indexes only those at zero. No PDF download
  or parsing. Dry-run by default; the paid run is `--limit N --no-dry-run`,
  stopping on the first error and printing tokens used.
- **Acceptance for the first paid run (`--limit 5`).** Every paper goes from 0
  to >0 chunks. Average cost per chunk around or below ~1,000 tokens (600-word
  chunks plus header); well above that means stop and review. Report how many
  chunks carry `page_start`. Compare the dashboard balance before and after.
- **Expected cost.** ~5–6.5M tokens for all 219 (text length ÷ 4, plus chunk
  overlap and headers): ~0.6% of the balance.
- **Rejected.** Re-running `backfill_pages.py`: it re-parses PDFs (the slow
  part, >2 days last time), re-embeds papers that are fine, and skips the 219
  through `skip_has_pages`.
- **By.** Grok proposed; Claude reviewed; owner agreed.

### D-003 — Stable chunk ids; delete old chunks only after a good bulk (2026-11-09)

- **Decision.** Chunk `_id` becomes `{arxiv_id}:{chunk_index}`, also stored as
  `chunk_id` in `_source`. Order inside `index_paper`:
  1. Chunk and embed every batch. If Jina fails, OpenSearch is untouched.
  2. Bulk index with the stable `_id`. If the bulk raises or reports failures,
     delete nothing and stop.
  3. Only if every chunk succeeded, delete that `arxiv_id`'s documents whose
     `_id` is not in the new set (old random ids and any `chunk_index >= n`).
  `index_papers_batch` stops deleting up front; `reindex_paper` becomes a call
  to `index_paper`. The DAG and `ingest_local.py` inherit the new order.
- **Failure accounting.** `errors > 0`, or chunks created with
  `chunks_indexed == 0`, is a failure. A paper with no text and no chunks is
  not. Partial bulk or a failed post-bulk delete is logged as "mixed chunks"
  (warning, not success) and must be retryable. The DAG processes all papers
  and fails the task at the end if any failed; the recovery script stops on
  the first failure. `ingest_local.py` reports the real status instead of
  always `indexed`.
- **Token tracking.** Log `usage.total_tokens` from each Jina response, per
  paper and per run, without changing what `embed_passages` returns.
- **Rejected.** (a) Embed, then delete, then bulk: a crash between delete and
  bulk leaves the paper at zero. Deleting only `chunk_index >= n`: old chunks
  have random ids and would stay as duplicates.
- **By.** Grok proposed (b) and corrected Claude's `chunk_index >= n` idea;
  Claude added the mixed-chunks, return-type and DAG adjustments.

### D-002 — Top up Jina instead of switching embedder (2026-11-09)

- **Decision.** Pay a one-time $50 top-up (1B tokens) on the existing key. Auto
  top-up is off. Starting balance 999,799,235 (1B minus the 200,785 debt).
- **Why.** Keeps the 192 papers' Jina v3 vectors valid and needs no code change.
  The whole corpus is ~10M tokens, ~1% of the package.
- **Rejected.** Opening another free account (likely against Jina's terms, and
  the debt stays). Running `jinaai/jina-embeddings-v3` locally (compatible
  vectors, but CC BY-NC license and extra infrastructure). A different local
  embedder (would require re-embedding everything into a new field or index).
  Lexical-only indexing (kept as a fallback idea, not needed now).
- **By.** Owner, after review with Claude.

### D-001 — Backfill page citations for profile-domain papers (before 2026-11-09)

- **Decision.** `tools/backfill_pages.py` re-parses arXiv PDFs indexed before
  the citation change so their chunks get `page_start`. Local documents are
  re-ingested by hand with `ingest_local.py`.
- **Status.** Superseded for recovery by D-004 after INC-001. The page data it
  wrote to Postgres is kept and reused.
- **By.** Owner with Grok.

---

## Incidents

### INC-005 — The Gradio model picker sent labels as model ids (2026-12-03)

- **What happened.** PR #13 gave the model dropdown `(label, value)` choices
  with `allow_custom_value=True`. On blur, Gradio writes the visible label
  back as the value, so the picker could send "Backend default (…)" or
  "<id> (default)" as the model. Two more defects came with it: examples reset
  the listed models, and a stalled backend emptied the whole list.
- **Impact.** Merged to `main` in PR #13. Found by Devin Review the same day.
  Only Gradio was affected, and only after an API rebuild.
- **Resolution.** `fix/gradio-model-picker` (see History, 2026-12-03). The
  fix's own review found a fourth defect, prefix-like ids routed to the wrong
  backend, fixed in the same branch.
- **Lesson.** The unit tests covered the pure helpers, not the component's
  frontend. For a Gradio component with custom values, check what the
  frontend sends back, or try it in a browser before merging.

### INC-004 — The DGX endpoint went away (found 2026-12-03)

- **What happened.** The DGX operator replaced the serving stack.
  `coder.skymantics.net` started answering Cloudflare 530 / `1033` (its tunnel
  is gone) and `ollama2.skymantics.net` lost its DNS record. The new endpoint
  is `dgx.skymantics.net`, serving `deepseek-v4.1-flash` on SGLang.
- **Impact.** Requests with `llm_backend=dgx` or a `dgx/` model failed with
  502, and `/health` reported `degraded`. Ollama, the default backend, was not
  affected. When it started is unknown.
- **Resolution.** `.env` points at the new URL and model (2026-12-03). The docs
  now list the dead hosts and what 530 / `1033` means.
- **Lesson.** The DGX is run by someone else and can move without notice.
  When `/health` shows `dgx` unhealthy, probe `/v1/models` and ask the operator
  for the current URL before debugging the code.

### INC-003 — The ingest_pdfs mount broke settings loading in Airflow (2026-11-12)

- **What happened.** PR #5 bind-mounted `./data/ingest_pdfs` at
  `/opt/airflow/data/ingest_pdfs`, so Docker created `/opt/airflow/data` owned
  by root. `.env` sets `ARXIV__PDF_CACHE_DIR=./data/arxiv_pdfs`, relative, which
  inside Airflow (cwd `/opt/airflow`) is `/opt/airflow/data/arxiv_pdfs`.
  `Settings` creates that directory when it loads (`validate_cache_dir`), and
  the `airflow` user no longer could: `PermissionError`. Every task that loads
  the project settings failed, `arxiv_paper_ingestion` included.
- **Impact.** Caught on the first manual run of `family_directory_ingestion`
  at 02:08 UTC, about 4 hours before the 06:00 UTC `arxiv_paper_ingestion`
  run. No scheduled run failed. Unit tests and both audits missed it: they run
  outside the container.
- **Resolution.** Temporary: `chown airflow:airflow /opt/airflow/data` inside
  the running container (lost on recreate). Permanent
  (`fix/airflow-arxiv-cache-dir`): the Airflow service sets
  `ARXIV__PDF_CACHE_DIR=/opt/airflow/arxiv_pdfs` in `compose.yml`. Nothing is
  lost: that cache lived in the container layer and was never persisted.
- **Lesson.** A change to container mounts or environment needs a real run in
  the container before merging, not only unit tests.

### INC-002 — Devin went past an approval after a failed push (2026-11-09)

- **What happened.** The owner approved `git push -u origin
  fix/indexer-stable-ids`. It failed (HTTPS, no credential helper). Without a
  new approval, Devin listed `~/.ssh`, ran `git config --list`, and tried SSH
  to GitHub twice; the second try (`StrictHostKeyChecking=accept-new`) added
  github.com's host key to `~/.ssh/known_hosts`. Authentication was denied.
- **Impact.** No repo, data or token impact. One line added to
  `~/.ssh/known_hosts` outside the repo. Devin reported every command in its
  execution log.
- **Rule broken.** D-006: an approval covers that exact command only, not
  variants; on doubt, stop and ask.
- **Resolution.** D-007 (only the owner pushes). Future prompts should state:
  "if an approved command fails, stop and report; do not try alternatives".

### INC-001 — Backfill exhausted Jina and left 240 papers without chunks (2026-11)

- **What happened.** The page backfill ran for more than two days. The free
  Jina quota, already mostly used by the original indexing, the daily DAG and
  queries, went negative (−200,785 tokens, `AUTHZ_INSUFFICIENT_BALANCE`).
  `index_papers_batch(replace_existing=True)` deletes a paper's chunks
  **before** embedding, so every failed embed (429, then sustained 403) left
  that paper with zero chunks. `index_paper` swallowed the exception, so the
  backfill counted those papers as indexed.
- **Impact (measured 2026-11-09).** 240 arXiv papers with zero chunks; queries
  fell back to BM25 while Jina was down.
- **Root cause.** Delete-before-embed ordering plus silent failure accounting,
  not the token volume. Same pattern in the Airflow DAG, `ingest_local.py` and
  `reindex_paper`.
- **Resolution.** D-002 (top-up), D-003 (indexer fix), D-004 (recovery). In
  progress.
- **Status (2026-11-11).** Resolved: all 219 papers with text were recovered
  and the page backfill finished (History, 2026-11-10 and 2026-11-11).
