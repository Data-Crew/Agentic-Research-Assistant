"""Gradio demo for the agentic research endpoint (POST /api/v1/ask-agentic/stream).

The UI demos the agent over the mixed index — scientific profiles (arXiv
``cs-ai``, synthetic populations, knowledge graphs) and operational corpora
(IRS publications, FAA curator protocols) — not a single-domain chatbot.

Pure helpers (``build_ask_payload``, ``format_citations_html``, ...) are kept
free of Gradio and HTTP so they can be unit-tested without a browser or the
API running.
"""

import asyncio
import html
import json
import logging
import re
import time
from contextlib import suppress
from dataclasses import dataclass
from typing import Any, AsyncIterator, Dict, List, Optional, Tuple

import gradio as gr
import httpx
from src.services.llm.backends import split_model_prefix

logger = logging.getLogger(__name__)

API_BASE_URL = "http://localhost:8000/api/v1"
ASK_TIMEOUT = httpx.Timeout(600.0, connect=10.0)
HEALTH_TIMEOUT = httpx.Timeout(5.0, connect=3.0)
MODELS_TIMEOUT = httpx.Timeout(15.0, connect=3.0)

ALL_BACKENDS = ["ollama", "dgx"]

#: Domain tags offered as checkboxes. Doc-level tags (e.g. ``irs:p596-2025``)
#: and any other tag can still be typed into the extra-tags field.
KNOWN_DOMAINS = [
    "cs-ai",
    "synthetic-population",
    "knowledge-graphs",
    "ye-2009-ipu",
    "irs-2025",
    "faa-curator",
]

_TAG_SPLIT_RE = re.compile(r"[,\s]+")


# ---------------------------------------------------------------------------
# Request payload (pure)
# ---------------------------------------------------------------------------


def parse_tag_list(text: Optional[str]) -> List[str]:
    """Split a free-text field into domain tags (comma or whitespace separated)."""
    if not text:
        return []
    return [t for t in (part.strip() for part in _TAG_SPLIT_RE.split(text)) if t]


def merge_domain_tags(selected: Optional[List[str]], extra: Optional[str]) -> List[str]:
    """Union of checkbox selections and extra typed tags, deduplicated in order."""
    tags: List[str] = []
    for tag in list(selected or []) + parse_tag_list(extra):
        tag = (tag or "").strip()
        if tag and tag not in tags:
            tags.append(tag)
    return tags


def build_ask_payload(
    query: str,
    top_k: int,
    use_hybrid: bool,
    llm_backend: Optional[str],
    model: Optional[str],
    domains: Optional[List[str]],
    extra_domains: Optional[str],
    categories: Optional[str],
) -> Dict[str, Any]:
    """Build the JSON body for ``POST /ask-agentic``.

    ``domains`` is the OR filter sent to the API; an empty selection becomes
    ``None`` so the whole index is searched. ``model`` stays ``None`` when the
    user leaves it blank so the backend's configured default applies.

    A model carrying a backend prefix (``dgx/…``, ``dgx:…``, ``ollama/…``,
    ``ollama:…``, or the bare backend name, case-insensitive — detected with
    the same ``split_model_prefix`` the API uses) already picks the backend,
    so ``llm_backend`` is sent as ``None``: sending the selector's value too
    would be a conflicting-backends 422 when they disagree.
    """
    domain_tags = merge_domain_tags(domains, extra_domains)
    model_id = (model or "").strip() or None
    prefix_backend, _ = split_model_prefix(model_id)
    return {
        "query": (query or "").strip(),
        "top_k": int(top_k),
        "use_hybrid": bool(use_hybrid),
        "llm_backend": None if prefix_backend else ((llm_backend or "").strip() or None),
        "model": model_id,
        "domains": domain_tags or None,
        "categories": parse_tag_list(categories) or None,
    }


# ---------------------------------------------------------------------------
# Response rendering (pure)
# ---------------------------------------------------------------------------


def _escape(text: Any) -> str:
    return html.escape(str(text if text is not None else ""), quote=True)


def _is_web_url(url: Any) -> bool:
    return isinstance(url, str) and url.startswith(("http://", "https://"))


def _format_pages(page_start: Any, page_end: Any) -> str:
    """Render a page range as ``p. 3`` or ``pp. 4–6``; empty when unknown."""
    try:
        start = int(page_start)
        end = int(page_end) if page_end is not None else start
    except (TypeError, ValueError):
        return ""
    if start < 1:
        return ""
    if end <= start:
        return f"p. {start}"
    return f"pp. {start}–{end}"


def _format_score(score: Any) -> str:
    try:
        return f"score {float(score):.3f}"
    except (TypeError, ValueError):
        return ""


def _citation_as_dict(citation: Any) -> Dict[str, Any]:
    if isinstance(citation, dict):
        return citation
    if hasattr(citation, "model_dump"):
        return citation.model_dump()
    return {}


def _format_chunk_entry(chunk: Dict[str, Any]) -> str:
    meta_parts = []
    section = (chunk.get("section") or "").strip()
    if section:
        meta_parts.append(f'<span class="ara-cite-section">{_escape(section)}</span>')
    pages = _format_pages(chunk.get("page_start"), chunk.get("page_end"))
    if pages:
        meta_parts.append(f'<span class="ara-cite-pages">{_escape(pages)}</span>')
    score = _format_score(chunk.get("score"))
    if score:
        meta_parts.append(f'<span class="ara-cite-score">{_escape(score)}</span>')

    meta_html = ""
    if meta_parts:
        meta_html = f'<div class="ara-cite-meta">{" · ".join(meta_parts)}</div>'

    snippet_html = ""
    snippet = (chunk.get("snippet") or "").strip()
    if snippet:
        snippet_html = (
            '<details class="ara-cite-snippet"><summary>Snippet</summary>'
            f'<div class="ara-cite-snippet-body">{_escape(snippet)}</div></details>'
        )

    return f'<li class="ara-cite-chunk">{meta_html}{snippet_html}</li>'


def _format_citation_groups(citations: List[Dict[str, Any]]) -> str:
    """Group citations by document id, preserving first-seen order."""
    groups: List[Dict[str, Any]] = []
    positions: Dict[str, int] = {}
    for raw in citations:
        chunk = _citation_as_dict(raw)
        doc_id = (chunk.get("arxiv_id") or "").strip() or "unknown"
        if doc_id not in positions:
            positions[doc_id] = len(groups)
            groups.append({"id": doc_id, "title": "", "url": "", "chunks": []})
        group = groups[positions[doc_id]]
        group["chunks"].append(chunk)
        if not group["title"] and (chunk.get("title") or "").strip():
            group["title"] = chunk["title"].strip()
        if not group["url"] and _is_web_url(chunk.get("pdf_url")):
            group["url"] = chunk["pdf_url"]

    docs_html = []
    for group in groups:
        title = group["title"] or group["id"]
        if group["url"]:
            title_html = (
                f'<a class="ara-cite-title" href="{_escape(group["url"])}" target="_blank" rel="noopener">{_escape(title)}</a>'
            )
        else:
            # Local documents (file://, empty pdf_url) stay plain text: the
            # citation is the title + id + page, not a broken link.
            title_html = f'<span class="ara-cite-title">{_escape(title)}</span>'
        chunks_html = "".join(_format_chunk_entry(c) for c in group["chunks"])
        docs_html.append(
            '<div class="ara-cite-doc">'
            f'<div class="ara-cite-head">{title_html}<code class="ara-cite-id">{_escape(group["id"])}</code></div>'
            f'<ul class="ara-cite-chunks">{chunks_html}</ul>'
            "</div>"
        )

    return f'<div class="ara-citations">{"".join(docs_html)}</div>'


def _format_sources_fallback(sources: List[Any]) -> str:
    items = []
    for source in sources or []:
        text = str(source)
        if _is_web_url(text):
            items.append(f'<li><a href="{_escape(text)}" target="_blank" rel="noopener">{_escape(text)}</a></li>')
        else:
            items.append(f"<li>{_escape(text)}</li>")
    if not items:
        return '<div class="ara-citations"><p class="ara-sources-note">No citations or sources returned.</p></div>'
    return (
        '<div class="ara-citations">'
        '<p class="ara-sources-note">No per-chunk citations in this response — raw sources:</p>'
        f"<ul>{''.join(items)}</ul>"
        "</div>"
    )


def format_citations_html(citations: Optional[List[Any]], sources: Optional[List[Any]]) -> str:
    """Render citations grouped by document, or fall back to raw ``sources``.

    ``citations`` entries carry ``title``, ``arxiv_id``, ``section``,
    ``page_start``, ``page_end``, ``snippet``, ``pdf_url`` and ``score``.
    Titles link only to ``http(s)`` PDFs; ``file://`` and empty URLs render as
    text. When ``citations`` is empty, ``sources`` strings are listed with the
    same link rule.
    """
    citation_dicts = [c for c in (_citation_as_dict(c) for c in citations or []) if c]
    if citation_dicts:
        return _format_citation_groups(citation_dicts)
    return _format_sources_fallback(sources or [])


def format_answer_markdown(data: Dict[str, Any]) -> str:
    """Render the agentic answer plus run metadata and reasoning steps."""
    parts = [(data.get("answer") or "").strip() or "_No answer returned._"]

    backend = data.get("llm_backend") or "unknown"
    model = data.get("model") or "backend default"
    mode = data.get("search_mode") or "unknown"
    chunks = data.get("chunks_used", 0)
    attempts = data.get("retrieval_attempts", 0)

    run_lines = [
        "**Run**",
        f"- Backend: `{backend}` · Model: `{model}`",
        f"- Search: `{mode}` · Chunks used: {chunks} · Retrieval attempts: {attempts}",
    ]
    rewritten = (data.get("rewritten_query") or "").strip()
    if rewritten:
        run_lines.append(f'- Rewritten query: "{rewritten}"')
    trace_id = (data.get("trace_id") or "").strip()
    if trace_id:
        run_lines.append(f"- Trace: `{trace_id}`")
    parts.append("\n".join(run_lines))

    steps = [str(s).strip() for s in (data.get("reasoning_steps") or []) if str(s).strip()]
    if steps:
        parts.append("**Agent reasoning**\n" + "\n".join(f"{i}. {s}" for i, s in enumerate(steps, 1)))

    return "\n\n".join(parts)


# ---------------------------------------------------------------------------
# Model picker (pure)
# ---------------------------------------------------------------------------


def qualify_model_id(model_id: str, backend: Optional[str]) -> str:
    """Return ``model_id`` as a value that the API resolves to ``backend``.

    The API reads a leading ``ollama`` or ``dgx`` followed by ``/``, ``:`` or
    nothing as a backend prefix (``split_model_prefix``). A listed id of that
    shape, such as ``dgx:latest`` on Ollama, would be routed to the other
    backend, so it gets its own backend in front: ``ollama/dgx:latest``. The
    API strips only the first prefix. Other ids are returned unchanged.
    """
    prefix_backend, _ = split_model_prefix(model_id)
    if prefix_backend is None or not backend:
        return model_id
    return f"{backend}/{model_id}"


def model_choices(models: Optional[Dict[str, Any]], backend: Optional[str]) -> Tuple[List[str], str, str]:
    """Dropdown choices, initial value and note for ``backend``.

    Choices are model ids, never ``(label, value)`` pairs: with
    ``allow_custom_value`` the Gradio dropdown writes its visible text back as
    the value when it loses focus, so a label that differs from its value
    would be sent as the model id. The backend default is pre-selected and
    named in the note instead of in a label. Sending it explicitly resolves to
    the same backend and model as sending no ``model``. An id that looks like
    a backend prefix is qualified with ``backend`` (:func:`qualify_model_id`).

    :param models: ``GET /models`` response, or ``None`` when it failed
    :param backend: Selected backend (``ollama`` / ``dgx``)
    :returns: ``(choices, value, note)``; ``value`` is ``""`` (no ``model``
        sent) when the default is unknown
    """
    entry = None
    for item in (models or {}).get("backends") or []:
        if item.get("backend") == backend:
            entry = item
            break
    if entry is None:
        return [], "", "Model list unavailable — type a model id, or leave it empty for the backend default."

    raw_default = (entry.get("default_model") or "").strip()
    default_model = qualify_model_id(raw_default, backend) if raw_default else ""
    choices = [qualify_model_id(m, backend) for m in entry.get("models") or [] if m]
    if default_model and default_model not in choices:
        choices.insert(0, default_model)

    default_note = f"Default: `{raw_default}`." if raw_default else "No default model configured."
    error = (entry.get("error") or "").strip()
    if error:
        return choices, default_model, f"{default_note} Could not list `{backend}` models: {error}"
    return choices, default_model, f"{default_note} {len(entry.get('models') or [])} model(s) on `{backend}`."


# ---------------------------------------------------------------------------
# HTTP helpers (Gradio-facing)
# ---------------------------------------------------------------------------


async def fetch_health() -> Optional[Dict[str, Any]]:
    """GET /health; ``None`` when the API does not answer."""
    try:
        async with httpx.AsyncClient(timeout=HEALTH_TIMEOUT) as client:
            response = await client.get(f"{API_BASE_URL}/health")
            response.raise_for_status()
            return response.json()
    except Exception as e:
        logger.info("Health check failed: %s", e)
        return None


async def fetch_models() -> Optional[Dict[str, Any]]:
    """GET /models; ``None`` when the API does not answer or predates it."""
    try:
        async with httpx.AsyncClient(timeout=MODELS_TIMEOUT) as client:
            response = await client.get(f"{API_BASE_URL}/models")
            response.raise_for_status()
            return response.json()
    except Exception as e:
        logger.info("Model listing failed: %s", e)
        return None


def format_health_markdown(health: Dict[str, Any]) -> str:
    """One-line API status for the header; ``services.dgx`` absent = unconfigured."""
    services = health.get("services") or {}
    labels = {"healthy": "ok", "unhealthy": "down", "degraded": "degraded"}
    parts = []
    for name in ("database", "opensearch", "ollama", "dgx"):
        svc = services.get(name)
        if not svc:
            continue
        status = svc.get("status") or "unknown"
        label = labels.get(status, status)
        message = (svc.get("message") or "").strip()
        suffix = f" — {message}" if message else ""
        parts.append(f"`{name}` {label}{suffix}")
    version = health.get("version") or "?"
    overall = health.get("status") or "?"
    return f"**API** `{API_BASE_URL}` — {overall} (v{version}) · " + " · ".join(parts)


def _error_detail(response: httpx.Response) -> str:
    try:
        payload = response.json()
    except Exception:
        payload = None
    detail = payload.get("detail") if isinstance(payload, dict) else None
    if isinstance(detail, str):
        return detail
    if isinstance(detail, list):
        messages = [str(item.get("msg") or item) for item in detail if isinstance(item, dict) or item]
        if messages:
            return "; ".join(messages)
    text = (response.text or "").strip()
    return text[:500] if text else "no error detail"


# Agent steps as named by /ask-agentic/stream ``{"step": ...}`` events.
STEP_LABELS = {
    "guardrail": "Checking that the question is in scope",
    "out_of_scope": "The question looks out of scope",
    "retrieve": "Searching the index",
    "tool_retrieve": "Searching the index",
    "grade_documents": "Grading the retrieved chunks",
    "rewrite_query": "Rewriting the query",
    "generate_answer": "Writing the answer",
}


def _clock(elapsed_seconds: float) -> str:
    minutes, seconds = divmod(int(elapsed_seconds), 60)
    return f"{minutes} min {seconds:02d} s" if minutes else f"{seconds} s"


def format_progress(elapsed_seconds: float, llm_backend: Optional[str], model: Optional[str], step: Optional[str] = None) -> str:
    """Answer-area text before the first words of the answer arrive."""
    prefix_backend, bare_model = split_model_prefix((model or "").strip() or None)
    backend = prefix_backend.value if prefix_backend else ((llm_backend or "").strip() or "default backend")
    target = f"`{backend}` · `{bare_model}`" if bare_model else f"`{backend}` · default model"
    label = STEP_LABELS.get(step or "", step) if step else "Starting the agent"
    return f"⏳ **Working… {_clock(elapsed_seconds)}** — {target}\n\n{label}…"


def format_partial_answer(text: str, elapsed_seconds: float) -> str:
    """The answer written so far, with a running clock under it."""
    return f"{text.rstrip()}\n\n---\n⏳ _Writing… {_clock(elapsed_seconds)}_"


def format_ask_error(message: str, partial_text: str = "") -> str:
    """An error, under whatever part of the answer had already arrived."""
    if partial_text.strip():
        return f"{partial_text.rstrip()}\n\n---\n**{message}**"
    return f"**{message}**"


async def stream_agentic(payload: Dict[str, Any]) -> AsyncIterator[Dict[str, Any]]:
    """POST /ask-agentic/stream and yield its events.

    Yields the API's events (``step``, ``chunk``, ``done``, ``error``) as
    dicts and stops after ``done`` or ``error``. A failed connection or a
    non-200 answer is yielded as an ``error`` event.
    """
    try:
        async with httpx.AsyncClient(timeout=ASK_TIMEOUT) as client:
            async with client.stream("POST", f"{API_BASE_URL}/ask-agentic/stream", json=payload) as response:
                if response.status_code != 200:
                    await response.aread()
                    detail = _error_detail(response)
                    if response.status_code == 404:
                        detail += " — the API may predate /ask-agentic/stream; rebuild it with `make api`"
                    yield {"error": f"API error {response.status_code}: {detail}"}
                    return
                async for line in response.aiter_lines():
                    if not line.startswith("data:"):
                        continue
                    try:
                        event = json.loads(line[len("data:") :])
                    except ValueError:
                        logger.warning("Skipping a malformed stream line: %.200s", line)
                        continue
                    if not isinstance(event, dict):
                        continue
                    yield event
                    if event.get("done") or event.get("error"):
                        return
    except httpx.RequestError as e:
        yield {"error": f"Connection error: {e or type(e).__name__}. Make sure the API server is running at {API_BASE_URL}."}


@dataclass
class AskRun:
    """What the answer area shows, built from the stream's events."""

    step: Optional[str] = None
    text: str = ""
    final: Optional[Dict[str, Any]] = None
    error: Optional[str] = None

    @property
    def finished(self) -> bool:
        return self.final is not None or self.error is not None

    def apply(self, event: Dict[str, Any]) -> None:
        if event.get("error"):
            self.error = str(event["error"])
        elif event.get("done"):
            self.final = event
        elif "chunk" in event:
            self.text += str(event.get("chunk") or "")
        elif event.get("step"):
            self.step = str(event["step"])

    def render(self, elapsed_seconds: float, llm_backend: Optional[str], model: Optional[str]) -> Tuple[str, str]:
        """``(answer markdown, citations HTML)`` for the current state."""
        if self.final is not None:
            # The final answer is authoritative; it can differ from the streamed text.
            return format_answer_markdown(self.final), format_citations_html(
                self.final.get("citations"), self.final.get("sources")
            )
        if self.error is not None:
            return format_ask_error(self.error, self.text), ""
        if self.text:
            return format_partial_answer(self.text, elapsed_seconds), ""
        return format_progress(elapsed_seconds, llm_backend, model, self.step), ""


def _model_picker_update(models: Optional[Dict[str, Any]], backend: str) -> Tuple[Any, str]:
    choices, value, note = model_choices(models, backend)
    return gr.update(choices=choices, value=value), note


async def on_load(backend: str) -> Tuple[Any, str, str, Any, str, Optional[Dict[str, Any]], List[str]]:
    """Health check and model listing on page load.

    Returns the backend control, the DGX note, the status line, the model
    picker, its note, the ``GET /models`` payload and the backend choices.
    The last two are kept in state, so switching backends needs no new
    request and :func:`on_example_loaded` can restore both lists.

    DGX is only removed from the backend choices when health succeeds and
    ``services.dgx`` is absent (the API only reports it when ``DGX__*`` is
    configured). If the API does not answer we cannot tell, so both backends
    stay selectable and the ask call will surface the real error.
    """
    health = await fetch_health()
    models = await fetch_models()
    if health is None:
        picker, picker_note = _model_picker_update(models, backend)
        return (
            gr.update(),
            "",
            "**API unreachable** — `" + API_BASE_URL + "` did not answer. "
            "Start the API (`uv run uvicorn src.main:app`) and reload this page.",
            picker,
            picker_note,
            models,
            ALL_BACKENDS,
        )

    status_md = format_health_markdown(health)
    services = health.get("services") or {}
    dgx = services.get("dgx")
    if dgx is None:
        picker, picker_note = _model_picker_update(models, "ollama")
        return (
            gr.update(choices=["ollama"], value="ollama"),
            "DGX backend is not configured on the API — the `DGX__*` variables "
            "(`DGX__API_URL`, `DGX__API_KEY`, `DGX__MODEL`) are not set. See "
            "`docs/development/dgx-backend.md`.",
            status_md,
            picker,
            picker_note,
            models,
            ["ollama"],
        )

    dgx_status = dgx.get("status") or "unknown"
    dgx_message = (dgx.get("message") or "").strip()
    note = f"DGX backend configured — health: {dgx_status}." + (f" {dgx_message}" if dgx_message else "")
    picker, picker_note = _model_picker_update(models, backend)
    return (gr.update(choices=ALL_BACKENDS), note, status_md, picker, picker_note, models, ALL_BACKENDS)


def on_backend_change(backend: str, models: Optional[Dict[str, Any]]) -> Tuple[Any, str]:
    """Show the selected backend's models and reset to its default."""
    return _model_picker_update(models, backend)


def on_example_loaded(
    backend: str, model: str, models: Optional[Dict[str, Any]], backends: Optional[List[str]]
) -> Tuple[Any, Any, str]:
    """Restore the lists an example click reset, keeping the example's values.

    ``gr.Examples`` sends each input its value together with the properties
    it had when the page was built, so the backend control gets both backends
    back and the model picker loses the models listed on load.
    """
    choices, _, note = model_choices(models, backend)
    backend_choices = backends or ALL_BACKENDS
    if backend not in backend_choices:
        backend = backend_choices[0]
        choices, _, note = model_choices(models, backend)
        return gr.update(choices=backend_choices, value=backend), gr.update(choices=choices, value=""), note
    return gr.update(choices=backend_choices), gr.update(choices=choices, value=model), note


PROGRESS_TICK_SECONDS = 1.0
# Fastest redraw while the answer streams; tokens arrive far faster than this.
RENDER_INTERVAL_SECONDS = 0.25
STREAM_CUT_SHORT = "The API closed the stream before the answer was complete."


async def ask_agentic_streaming(
    query: str,
    top_k: int,
    use_hybrid: bool,
    llm_backend: str,
    model: str,
    domains: Optional[List[str]],
    extra_domains: str,
    categories: str,
) -> AsyncIterator[Tuple[str, str, Any, Any]]:
    """Ask through /ask-agentic/stream and show the answer as it is written.

    Yields ``(answer markdown, citations HTML, Ask button update, question
    update)``. Until the first words arrive, the answer area shows a running
    timer and the agent's current step; then the answer so far, redrawn at
    most every :data:`RENDER_INTERVAL_SECONDS`; at the end the final answer
    with its citations. The button and the question stay locked while it
    runs, so Enter cannot start a second run. Leaving the page closes the
    stream, which stops the run on the API.
    """
    if not (query or "").strip():
        yield "Please enter a question.", "", gr.update(interactive=True), gr.update(interactive=True)
        return

    payload = build_ask_payload(query, top_k, use_hybrid, llm_backend, model, domains, extra_domains, categories)
    started = time.monotonic()
    run = AskRun()
    events = stream_agentic(payload)
    pending: "asyncio.Future[Dict[str, Any]]" = asyncio.ensure_future(anext(events))
    locked = gr.update(interactive=False)

    def view() -> Tuple[str, str]:
        return run.render(time.monotonic() - started, llm_backend, model)

    try:
        yield (*view(), locked, locked)
        last_render = time.monotonic()
        dirty = False
        while True:
            await asyncio.wait({pending}, timeout=RENDER_INTERVAL_SECONDS if dirty else PROGRESS_TICK_SECONDS)
            if pending.done():
                try:
                    run.apply(pending.result())
                except StopAsyncIteration:
                    if not run.finished:
                        run.error = STREAM_CUT_SHORT
                if run.finished:
                    break
                pending = asyncio.ensure_future(anext(events))
                dirty = True
                if time.monotonic() - last_render < RENDER_INTERVAL_SECONDS:
                    continue
            yield (*view(), locked, locked)
            last_render = time.monotonic()
            dirty = False
        yield (*view(), gr.update(interactive=True), gr.update(interactive=True))
    except Exception as e:
        logger.exception("Agentic ask failed")
        message = format_ask_error(f"Unexpected error: {e}", run.text)
        yield message, "", gr.update(interactive=True), gr.update(interactive=True)
    finally:
        if not pending.done():
            pending.cancel()
            with suppress(BaseException):
                await pending
        await events.aclose()


# ---------------------------------------------------------------------------
# Interface
# ---------------------------------------------------------------------------

CUSTOM_CSS = """
:root {
  --font: ui-sans-serif, system-ui, -apple-system, "Segoe UI", Roboto, sans-serif !important;
  --body-background-fill: #0d1117 !important;
  --background-fill-primary: #0d1117 !important;
  --background-fill-secondary: #010409 !important;
  --body-text-color: #e6edf3 !important;
  --body-text-color-subdued: #8b949e !important;
  --block-background-fill: #161b22 !important;
  --block-border-color: #30363d !important;
  --border-color-primary: #30363d !important;
  --border-color-accent: #30363d !important;
  --border-color-accent-subdued: #30363d !important;
  --panel-background-fill: #010409 !important;
  --panel-border-color: #30363d !important;
  --block-label-background-fill: #21262d !important;
  --block-label-text-color: #8b949e !important;
  --block-label-border-color: #30363d !important;
  --block-title-text-color: #e6edf3 !important;
  --input-background-fill: #0d1117 !important;
  --input-background-fill-focus: #0d1117 !important;
  --input-background-fill-hover: #161b22 !important;
  --input-border-color: #30363d !important;
  --input-border-color-focus: #58a6ff !important;
  --input-border-color-hover: #8b949e !important;
  --input-placeholder-color: #6e7681 !important;
  --input-shadow: none !important;
  --input-shadow-focus: none !important;
  --code-background-fill: #1f242c !important;
  --link-text-color: #58a6ff !important;
  --link-text-color-hover: #79c0ff !important;
  --link-text-color-active: #58a6ff !important;
  --link-text-color-visited: #bc8cff !important;
  --button-primary-background-fill: #1f6feb !important;
  --button-primary-background-fill-hover: #388bfd !important;
  --button-primary-border-color: #1f6feb !important;
  --button-primary-border-color-hover: #388bfd !important;
  --button-primary-text-color: #ffffff !important;
  --button-primary-text-color-hover: #ffffff !important;
  --button-primary-shadow: none !important;
  --button-primary-shadow-hover: none !important;
  --button-primary-shadow-active: none !important;
  --button-secondary-background-fill: #21262d !important;
  --button-secondary-background-fill-hover: #30363d !important;
  --button-secondary-border-color: #30363d !important;
  --button-secondary-border-color-hover: #8b949e !important;
  --button-secondary-text-color: #e6edf3 !important;
  --button-secondary-text-color-hover: #e6edf3 !important;
  --button-secondary-shadow: none !important;
  --button-secondary-shadow-hover: none !important;
  --button-secondary-shadow-active: none !important;
  --button-cancel-background-fill: #21262d !important;
  --button-cancel-background-fill-hover: #30363d !important;
  --button-cancel-border-color: #30363d !important;
  --button-cancel-border-color-hover: #8b949e !important;
  --button-cancel-text-color: #e6edf3 !important;
  --button-cancel-text-color-hover: #e6edf3 !important;
  --checkbox-background-color: #0d1117 !important;
  --checkbox-background-color-selected: #1f6feb !important;
  --checkbox-border-color: #6e7681 !important;
  --checkbox-border-color-hover: #8b949e !important;
  --checkbox-border-color-focus: #58a6ff !important;
  --checkbox-border-color-selected: #1f6feb !important;
  --checkbox-label-background-fill: #21262d !important;
  --checkbox-label-background-fill-hover: #30363d !important;
  --checkbox-label-background-fill-selected: #1f6feb !important;
  --checkbox-label-border-color: #30363d !important;
  --checkbox-label-text-color: #e6edf3 !important;
  --checkbox-label-text-color-selected: #ffffff !important;
  --slider-color: #1f6feb !important;
  --table-odd-background-fill: #0d1117 !important;
  --table-even-background-fill: #161b22 !important;
  --table-border-color: #30363d !important;
  --table-text-color: #e6edf3 !important;
  --table-row-focus: #1f6feb33 !important;
  --stat-background-fill: #21262d !important;
  --error-background-fill: #2d1416 !important;
  --error-border-color: #f85149 !important;
  --error-text-color: #ff7b72 !important;
  --error-icon-color: #f85149 !important;
  --color-accent: #1f6feb !important;
  --color-accent-soft: #1f6feb26 !important;
  --shadow-drop: 0 1px 3px rgba(0, 0, 0, 0.5) !important;
  --shadow-drop-lg: 0 4px 12px rgba(0, 0, 0, 0.5) !important;
  --shadow-inset: rgba(255, 255, 255, 0.04) 0px 2px 4px 0px inset !important;
  --shadow-spread: 1px !important;
}

.ara-status {
  color: var(--body-text-color-subdued);
  font-size: var(--text-sm);
  margin: -0.5em 0 0.5em;
}

.ara-dgx-note {
  color: var(--body-text-color-subdued);
  font-size: var(--text-sm);
  margin: 0;
}

.ara-citations {
  color: var(--body-text-color);
  font-size: var(--text-md);
}

.ara-cite-doc {
  border: 1px solid var(--block-border-color);
  border-radius: var(--radius-md);
  background: var(--background-fill-secondary);
  padding: 10px 14px;
  margin-bottom: 10px;
}

.ara-cite-head {
  display: flex;
  align-items: baseline;
  gap: 8px;
  flex-wrap: wrap;
}

.ara-cite-title {
  font-weight: 600;
  color: var(--body-text-color);
  text-decoration: none;
}

a.ara-cite-title:hover {
  color: var(--link-text-color-hover);
  text-decoration: underline;
}

.ara-cite-id {
  font-family: var(--font-mono);
  font-size: 0.85em;
  color: var(--body-text-color-subdued);
  background: var(--code-background-fill);
  padding: 1px 6px;
  border-radius: var(--radius-xs);
}

.ara-cite-chunks {
  list-style: none;
  margin: 8px 0 0;
  padding: 0;
}

.ara-cite-chunk {
  padding: 6px 0;
  border-top: 1px dashed var(--block-border-color);
}

.ara-cite-chunk:first-child {
  border-top: none;
  padding-top: 2px;
}

.ara-cite-meta {
  font-size: var(--text-sm);
  color: var(--body-text-color-subdued);
  display: flex;
  gap: 10px;
  flex-wrap: wrap;
}

.ara-cite-section {
  color: var(--body-text-color);
}

.ara-cite-pages,
.ara-cite-score {
  font-family: var(--font-mono);
  font-size: 0.9em;
}

.ara-cite-snippet {
  margin-top: 4px;
}

.ara-cite-snippet summary {
  cursor: pointer;
  color: var(--body-text-color-subdued);
  font-size: var(--text-sm);
}

.ara-cite-snippet summary:hover {
  color: var(--body-text-color);
}

.ara-cite-snippet-body {
  margin-top: 6px;
  padding: 8px 10px;
  background: var(--body-background-fill);
  border-left: 2px solid var(--block-border-color);
  border-radius: 0 var(--radius-xs) var(--radius-xs) 0;
  font-size: var(--text-sm);
  color: var(--body-text-color);
  white-space: pre-wrap;
}

.ara-sources-note {
  color: var(--body-text-color-subdued);
  font-size: var(--text-sm);
}

.ara-citations ul {
  margin: 6px 0 0;
  padding-left: 20px;
}

.ara-citations a {
  color: var(--link-text-color);
}
"""


def create_gradio_interface():
    """Create and configure the Gradio interface."""

    ask_inputs = []

    with gr.Blocks(
        title="ARA — Semantic Evidence Desk",
        theme=gr.themes.Soft(),
        css=CUSTOM_CSS,
    ) as interface:
        gr.Markdown(
            """
            # ARA — Semantic Evidence Desk

            Agentic question answering over the mixed index: **scientific** profiles
            (arXiv `cs-ai`, synthetic populations, knowledge graphs) and
            **operational** corpora (IRS publications, FAA curator protocols).
            The agent decides whether to retrieve, grades the chunks, may rewrite
            the query, and answers with per-chunk citations.
            """
        )

        api_status = gr.Markdown("Checking API…", elem_classes=["ara-status"])

        with gr.Row():
            query_input = gr.Textbox(
                label="Question",
                placeholder="e.g. How do IPF and IPU differ, and when should I use each to synthesize a local population?",
                lines=2,
                max_lines=6,
                scale=3,
            )
            ask_btn = gr.Button("Ask", variant="primary", size="lg", scale=1)

        with gr.Row():
            domains_cb = gr.CheckboxGroup(
                choices=KNOWN_DOMAINS,
                label="Corpus domains",
                info="OR filter — select several, or leave all unchecked to search the whole index. "
                "Doc-level tags like `irs:p596-2025` go in the extra-tags field.",
                scale=2,
            )
            with gr.Column(scale=1):
                extra_tags = gr.Textbox(
                    label="Extra domain tags",
                    placeholder="irs:p596-2025, faa:edct-curator-protocol",
                    info="Comma or space separated; merged with the checkboxes.",
                )
                backend_radio = gr.Radio(
                    choices=["ollama", "dgx"],
                    value="ollama",
                    label="LLM backend",
                    info="Sends `llm_backend`. DGX appears only when the API has `DGX__*` configured.",
                )
                dgx_note = gr.Markdown("", elem_classes=["ara-dgx-note"])
                model_input = gr.Dropdown(
                    choices=[],
                    value="",
                    allow_custom_value=True,
                    filterable=True,
                    label="Model",
                    info="Models the selected backend serves, listed by the API on page load "
                    "(`GET /api/v1/models`); the default is pre-selected. Empty = backend default. "
                    "You can also type an id; a `dgx/`, `dgx:`, `ollama/` or `ollama:` prefix "
                    "picks the backend inline and overrides the backend control.",
                )
                model_note = gr.Markdown("", elem_classes=["ara-dgx-note"])

        with gr.Accordion("Search & generation options", open=False):
            with gr.Row():
                top_k = gr.Slider(
                    minimum=1,
                    maximum=10,
                    value=5,
                    step=1,
                    label="Chunks to retrieve (top_k)",
                    info="More chunks = more context for the agent, slower answers",
                )
                use_hybrid = gr.Checkbox(
                    value=True,
                    label="Hybrid search",
                    info="BM25 + vector embeddings; uncheck for keyword-only",
                )
            with gr.Row():
                categories_tb = gr.Textbox(
                    label="arXiv categories (advanced)",
                    info="Optional extra filter on top of domains; rarely needed, empty by default.",
                )

        gr.Markdown("### Answer")
        answer_md = gr.Markdown(value="Ask a question to get started.")

        gr.Markdown("### Citations")
        citations_html = gr.HTML(value="", label="Citations")

        ask_inputs = [
            query_input,
            top_k,
            use_hybrid,
            backend_radio,
            model_input,
            domains_cb,
            extra_tags,
            categories_tb,
        ]

        examples = gr.Examples(
            examples=[
                [
                    "How do IPF and IPU differ, and when should I use each to reconstruct a demographic "
                    "profile versus synthesize a local population?",
                    5,
                    True,
                    "ollama",
                    "",
                    ["synthetic-population"],
                    "",
                    "",
                ],
                [
                    "Explain step-by-step how IPU works according to this paper",
                    5,
                    True,
                    "ollama",
                    "",
                    ["ye-2009-ipu"],
                    "",
                    "",
                ],
                [
                    "What are the 2025 EIC AGI limits for married filing jointly by number of qualifying children?",
                    5,
                    True,
                    "ollama",
                    "",
                    ["irs-2025"],
                    "",
                    "",
                ],
                [
                    "Following the EDCT curator protocol example indexed in the corpus, write a complete "
                    "dyad curation protocol (one YAML file + one markdown digest) for Schedule F (Form 1040) "
                    "covering all of the following concept classes: GrossFarmIncome, FarmExpenses, "
                    "CashAccounting, MaterialParticipation, AccrualMethod. For each concept class include "
                    "at least one 'concept' instance and one 'rule' instance where applicable, with a brief "
                    "note, an anchor text fragment from the retrieved document, and an instance_type. "
                    "Include practical use cases showing when the concept applies. Ground every instance "
                    "in the retrieved Schedule F and EDCT documents.",
                    10,
                    True,
                    "ollama",
                    "llama3.2:3b",
                    ["faa-curator"],
                    "irs:i1040sf-2025",
                    "",
                ],
                [
                    "What is iterative proportional fitting?",
                    5,
                    True,
                    "ollama",
                    "",
                    [],
                    "",
                    "",
                ],
            ],
            inputs=ask_inputs,
            example_labels=[
                "synthetic-population — IPF vs IPU",
                "ye-2009-ipu — single document",
                "irs-2025 — EIC AGI limits",
                "faa-curator — EDCT curator protocol",
                "whole index — no domain filter",
            ],
        )

        # Our own timer, step and streamed answer replace Gradio's overlay,
        # which only showed a small "processing" counter that was easy to miss.
        ask_btn.click(
            fn=ask_agentic_streaming,
            inputs=ask_inputs,
            outputs=[answer_md, citations_html, ask_btn, query_input],
            show_progress="hidden",
        )
        query_input.submit(
            fn=ask_agentic_streaming,
            inputs=ask_inputs,
            outputs=[answer_md, citations_html, ask_btn, query_input],
            show_progress="hidden",
        )

        models_state = gr.State(None)
        backends_state = gr.State(ALL_BACKENDS)

        interface.load(
            fn=on_load,
            inputs=[backend_radio],
            outputs=[backend_radio, dgx_note, api_status, model_input, model_note, models_state, backends_state],
            show_progress="hidden",
        )
        examples.load_input_event.then(
            fn=on_example_loaded,
            inputs=[backend_radio, model_input, models_state, backends_state],
            outputs=[backend_radio, model_input, model_note],
            show_progress="hidden",
            queue=False,
        )
        # .input, not .change: an example that sets both the backend and a
        # model must not have its model reset by the backend change.
        backend_radio.input(
            fn=on_backend_change,
            inputs=[backend_radio, models_state],
            outputs=[model_input, model_note],
            show_progress="hidden",
        )

        gr.Markdown(
            """
            ---

            The API must be running at `http://localhost:8000`
            (`uv run uvicorn src.main:app`). Generation runs on Ollama by default;
            the DGX backend is offered only when the API reports `services.dgx`
            in `/api/v1/health` (i.e. `DGX__*` is configured). See
            `docs/gradio-demo.md` for usage notes.
            """
        )

    return interface


def main():
    """Main entry point for the Gradio app."""
    print("Starting ARA Gradio Interface (agentic demo)...")
    print(f"API base URL: {API_BASE_URL}")

    interface = create_gradio_interface()
    interface.launch(
        server_name="127.0.0.1",
        server_port=7861,
        share=False,
        show_error=True,
        quiet=False,
    )


if __name__ == "__main__":
    main()
