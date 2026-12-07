"""Unit tests for the Gradio agentic-demo helpers.

Pure functions only: request-body building and citation formatting. No Gradio
launch, no HTTP, no API calls.
"""

import asyncio

import pytest
from src import gradio_app
from src.config import DGXSettings, Settings
from src.gradio_app import (
    build_ask_payload,
    format_citations_html,
    format_progress,
    model_choices,
    on_example_loaded,
    qualify_model_id,
)
from src.services.llm.backends import resolve_llm_target

# ---------------------------------------------------------------------------
# build_ask_payload
# ---------------------------------------------------------------------------


def test_build_ask_payload_sends_domains_and_backend():
    payload = build_ask_payload(
        query="How do IPF and IPU differ?",
        top_k=5,
        use_hybrid=True,
        llm_backend="dgx",
        model="",
        domains=["synthetic-population"],
        extra_domains="irs:p596-2025",
        categories="",
    )
    assert payload == {
        "query": "How do IPF and IPU differ?",
        "top_k": 5,
        "use_hybrid": True,
        "llm_backend": "dgx",
        "model": None,
        "domains": ["synthetic-population", "irs:p596-2025"],
        "categories": None,
    }


def test_build_ask_payload_no_domains_searches_everything():
    payload = build_ask_payload("q", 3, True, "ollama", "  ", [], "  ", None)
    assert payload["domains"] is None
    assert payload["model"] is None
    assert payload["categories"] is None
    assert payload["llm_backend"] == "ollama"


@pytest.mark.parametrize(
    "model",
    [
        "dgx/Qwen/Qwen3-Coder-Next-FP8",
        "dgx:Qwen/Qwen3-Coder-Next-FP8",
        "ollama/llama3.2:1b",
        "ollama:llama3.2:1b",
        "DGX/Qwen/Qwen3-Coder-Next-FP8",
        "dgx",
    ],
)
def test_build_ask_payload_prefixed_model_nulls_llm_backend(model):
    """A backend prefix already picks the backend — sending the selector's
    llm_backend too would be a conflicting-backends 422 when they disagree."""
    payload = build_ask_payload("q", 3, True, "ollama", model, None, None, None)
    assert payload["model"] == model
    assert payload["llm_backend"] is None


def test_build_ask_payload_plain_model_keeps_selector_backend():
    payload = build_ask_payload("q", 3, True, "dgx", "llama3.2:3b", None, None, None)
    assert payload["model"] == "llama3.2:3b"
    assert payload["llm_backend"] == "dgx"


def test_build_ask_payload_dedupes_and_trims_tags():
    payload = build_ask_payload(
        "q",
        3,
        False,
        "ollama",
        "llama3.2:1b",
        ["irs-2025", " irs-2025 "],
        "irs:p596-2025, faa:edct-curator-protocol irs-2025",
        "cs.AI, cs.LG",
    )
    assert payload["domains"] == ["irs-2025", "irs:p596-2025", "faa:edct-curator-protocol"]
    assert payload["categories"] == ["cs.AI", "cs.LG"]
    assert payload["use_hybrid"] is False
    assert payload["model"] == "llama3.2:1b"


# ---------------------------------------------------------------------------
# format_citations_html
# ---------------------------------------------------------------------------


def _citation(**overrides):
    base = {
        "arxiv_id": "1706.03762",
        "title": "Attention Is All You Need",
        "section": "Introduction",
        "page_start": 1,
        "page_end": 2,
        "snippet": "Transformers are neural network architectures.",
        "pdf_url": "https://arxiv.org/pdf/1706.03762.pdf",
        "score": 0.95,
    }
    base.update(overrides)
    return base


def test_citations_arxiv_url_links_title_and_shows_meta():
    html = format_citations_html([_citation()], [])
    assert 'href="https://arxiv.org/pdf/1706.03762.pdf"' in html
    assert "Attention Is All You Need" in html
    assert "1706.03762" in html
    assert "Introduction" in html
    assert "pp. 1–2" in html
    assert "<details" in html  # snippet is collapsed


def test_citations_file_url_renders_title_as_text():
    html = format_citations_html(
        [
            _citation(
                arxiv_id="ye-2009-ipu",
                title="Ye 2009 IPU",
                pdf_url="file:///data/papers/ye-2009-ipu.pdf",
            )
        ],
        [],
    )
    assert "Ye 2009 IPU" in html
    assert "ye-2009-ipu" in html
    assert "<a " not in html
    assert 'href="file://' not in html


def test_citations_title_with_id_and_no_url_is_plain_text():
    """Local docs without pdf_url: citation reads as title + id + page."""
    html = format_citations_html(
        [
            _citation(
                arxiv_id="ye-2009-ipu",
                title="Ye 2009 IPU (ye-2009-ipu)",
                pdf_url="",
                page_start=3,
                page_end=3,
            )
        ],
        ["Ye 2009 IPU (ye-2009-ipu)"],
    )
    assert "Ye 2009 IPU (ye-2009-ipu)" in html
    assert "p. 3" in html
    assert "<a " not in html


def test_citations_groups_two_chunks_of_same_document():
    html = format_citations_html(
        [
            _citation(section="Introduction", page_start=1, page_end=1),
            _citation(section="Methods", page_start=4, page_end=6, score=0.8),
            _citation(arxiv_id="1234.5678", title="Other Paper", pdf_url="https://arxiv.org/pdf/1234.5678.pdf"),
        ],
        [],
    )
    assert html.count('class="ara-cite-doc"') == 2
    assert html.count('class="ara-cite-chunk"') == 3
    assert html.count("Attention Is All You Need") == 1
    assert "Introduction" in html
    assert "Methods" in html
    assert "pp. 4–6" in html
    assert "Other Paper" in html


def test_citations_empty_falls_back_to_sources():
    html = format_citations_html(
        [],
        [
            "https://arxiv.org/pdf/1706.03762.pdf",
            "Ye 2009 IPU (ye-2009-ipu)",
            "file:///data/papers/local.pdf",
        ],
    )
    assert 'href="https://arxiv.org/pdf/1706.03762.pdf"' in html
    assert "Ye 2009 IPU (ye-2009-ipu)" in html
    assert "file:///data/papers/local.pdf" in html
    assert 'href="file://' not in html


def test_citations_empty_sources_shows_empty_note():
    html = format_citations_html([], [])
    assert "No citations or sources" in html


def test_citations_escapes_html_in_every_field():
    html = format_citations_html(
        [
            _citation(
                title='<script>alert(1)</script> & "R&D"',
                section="<b>bold</b>",
                snippet="a < b & c > d",
                pdf_url='https://arxiv.org/pdf/1706.03762"onload="alert(1).pdf',
            )
        ],
        [],
    )
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert "&lt;b&gt;bold&lt;/b&gt;" in html
    assert "a &lt; b &amp; c &gt; d" in html
    assert "&quot;" in html
    # No raw injected tags survive
    assert "<script>" not in html
    assert "<img" not in html
    assert "<b>" not in html


def test_citations_escapes_html_in_sources_fallback():
    html = format_citations_html([], ["<img src=x onerror=alert(1)>", "plain & simple"])
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert "plain &amp; simple" in html
    assert "<img" not in html


def test_citations_snippet_summary_is_fixed_and_text_appears_once():
    html = format_citations_html([_citation(snippet="A short snippet.")], [])
    assert "<summary>Snippet</summary>" in html
    assert html.count("A short snippet.") == 1


# ---------------------------------------------------------------------------
# model_choices
# ---------------------------------------------------------------------------

MODELS_PAYLOAD = {
    "default_backend": "ollama",
    "backends": [
        {"backend": "ollama", "default_model": "llama3.2:1b", "models": ["llama3.2:1b", "llama3.2:3b"], "error": None},
        {
            "backend": "dgx",
            "default_model": "deepseek-v4.1-flash",
            "models": ["qwen3.8-flash-next", "deepseek-v4.1-flash"],
            "error": None,
        },
    ],
}


def test_model_choices_are_plain_ids_with_the_default_selected():
    """Labels must equal values: the dropdown writes its visible text back as
    the value on blur, so a decorated label would be sent as the model id."""
    choices, value, note = model_choices(MODELS_PAYLOAD, "dgx")

    assert choices == ["qwen3.8-flash-next", "deepseek-v4.1-flash"]
    assert all(isinstance(c, str) for c in choices)
    assert value == "deepseek-v4.1-flash"
    assert "Default: `deepseek-v4.1-flash`" in note and "2 model(s)" in note


def test_model_choices_selected_value_is_a_model_the_api_accepts():
    _, value, _ = model_choices(MODELS_PAYLOAD, "ollama")
    payload = build_ask_payload("q", 3, True, "ollama", value, None, None, None)
    assert payload["model"] == "llama3.2:1b"
    assert payload["llm_backend"] == "ollama"


def test_model_choices_without_a_listing_sends_no_model():
    choices, value, note = model_choices(None, "dgx")

    assert choices == []
    assert value == ""
    assert build_ask_payload("q", 3, True, "dgx", value, None, None, None)["model"] is None
    assert "unavailable" in note


def test_model_choices_keeps_the_default_when_listing_failed():
    payload = {"backends": [{"backend": "dgx", "default_model": "deepseek-v4.1-flash", "models": [], "error": "status 530"}]}

    choices, value, note = model_choices(payload, "dgx")

    assert choices == ["deepseek-v4.1-flash"]
    assert value == "deepseek-v4.1-flash"
    assert "status 530" in note


# ---------------------------------------------------------------------------
# on_example_loaded
# ---------------------------------------------------------------------------


def test_example_restores_lists_and_keeps_its_model():
    """gr.Examples resets choices to the build-time props; the follow-up
    handler puts the listed models back without touching the example's model."""
    backend_update, model_update, _ = on_example_loaded("ollama", "llama3.2:3b", MODELS_PAYLOAD, ["ollama", "dgx"])

    assert backend_update["choices"] == ["ollama", "dgx"]
    assert "value" not in backend_update
    assert model_update["choices"] == ["llama3.2:1b", "llama3.2:3b"]
    assert model_update["value"] == "llama3.2:3b"


def test_example_cannot_reenable_an_unconfigured_backend():
    backend_update, model_update, _ = on_example_loaded("dgx", "", MODELS_PAYLOAD, ["ollama"])

    assert backend_update == {"__type__": "update", "choices": ["ollama"], "value": "ollama"}
    assert model_update["choices"] == ["llama3.2:1b", "llama3.2:3b"]
    assert model_update["value"] == ""


# ---------------------------------------------------------------------------
# Ids that look like a backend prefix
# ---------------------------------------------------------------------------

ROUTING_SETTINGS = Settings(
    ollama_model="dgx:latest",
    llm_backend="ollama",
    dgx=DGXSettings(api_url="https://dgx.example.net/v1", api_key="", model="ollama/foo"),
)


@pytest.mark.parametrize(
    "model_id, backend, expected",
    [
        ("deepseek-v4.1-flash", "dgx", "deepseek-v4.1-flash"),
        ("llama3.2:1b", "ollama", "llama3.2:1b"),
        ("ollama/foo", "dgx", "dgx/ollama/foo"),
        ("dgx:latest", "ollama", "ollama/dgx:latest"),
        ("dgx", "ollama", "ollama/dgx"),
    ],
)
def test_qualify_model_id(model_id, backend, expected):
    assert qualify_model_id(model_id, backend) == expected


@pytest.mark.parametrize(
    "backend, models, default, expected_model",
    [
        ("dgx", ["ollama/foo", "deepseek-v4.1-flash"], "ollama/foo", "ollama/foo"),
        ("ollama", ["dgx:latest", "llama3.2:1b"], "dgx:latest", "dgx:latest"),
    ],
)
def test_prefixed_looking_ids_reach_their_own_backend(backend, models, default, expected_model):
    """Every listed id, default included, resolves to the backend it was listed under."""
    payload = {"backends": [{"backend": backend, "default_model": default, "models": models, "error": None}]}
    choices, value, _ = model_choices(payload, backend)

    for choice in choices + [value]:
        body = build_ask_payload("q", 3, True, backend, choice, None, None, None)
        target = resolve_llm_target(ROUTING_SETTINGS, model=body["model"], llm_backend=body["llm_backend"])
        assert target.backend.value == backend
    body = build_ask_payload("q", 3, True, backend, value, None, None, None)
    assert resolve_llm_target(ROUTING_SETTINGS, model=body["model"], llm_backend=body["llm_backend"]).model == (expected_model)


# ---------------------------------------------------------------------------
# Progress while /ask-agentic runs
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "elapsed, backend, model, expected",
    [
        (3.4, "dgx", "", ["3 s", "`dgx` · default model"]),
        (125, "dgx", "qwen4-35b-a3b", ["2 min 05 s", "`dgx` · `qwen4-35b-a3b`"]),
        (10, "ollama", "dgx/deepseek-v4.1-flash", ["10 s", "`dgx` · `deepseek-v4.1-flash`"]),
    ],
)
def test_format_progress(elapsed, backend, model, expected):
    text = format_progress(elapsed, backend, model)
    assert text.startswith("⏳ **Working…")
    for part in expected:
        assert part in text


async def test_progress_locks_inputs_until_the_answer(monkeypatch):
    release = asyncio.Event()

    async def fake_ask(*_args):
        await release.wait()
        return "the answer", "<citations>"

    monkeypatch.setattr(gradio_app, "ask_agentic", fake_ask)
    monkeypatch.setattr(gradio_app, "PROGRESS_TICK_SECONDS", 0.01)

    steps = gradio_app.ask_agentic_with_progress("q", 5, True, "dgx", "", None, "", "")
    first = await steps.__anext__()
    assert first[0].startswith("⏳ **Working…")
    assert first[2]["interactive"] is False and first[3]["interactive"] is False

    release.set()
    outputs = [step async for step in steps]
    assert outputs[-1][:2] == ("the answer", "<citations>")
    assert outputs[-1][2]["interactive"] is True and outputs[-1][3]["interactive"] is True


async def test_progress_empty_question_does_not_call_the_api(monkeypatch):
    async def fail(*_args):
        raise AssertionError("must not be called")

    monkeypatch.setattr(gradio_app, "ask_agentic", fail)

    outputs = [step async for step in gradio_app.ask_agentic_with_progress("  ", 5, True, "dgx", "", None, "", "")]
    unlocked = {"__type__": "update", "interactive": True}
    assert outputs == [("Please enter a question.", "", unlocked, unlocked)]
