"""Unit tests for the Gradio agentic-demo helpers.

Pure functions only: request-body building and citation formatting. No Gradio
launch, no HTTP, no API calls.
"""

from src.gradio_app import build_ask_payload, format_citations_html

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


def test_build_ask_payload_model_prefix_is_passed_through():
    """The client does not resolve dgx//ollama prefixes — the API does."""
    payload = build_ask_payload("q", 3, True, "ollama", "dgx/Qwen/Qwen3-Coder-Next-FP8", None, None, None)
    assert payload["model"] == "dgx/Qwen/Qwen3-Coder-Next-FP8"
    assert payload["llm_backend"] == "ollama"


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
