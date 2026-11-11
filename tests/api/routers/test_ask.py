from types import SimpleNamespace

import pytest


async def test_ask_endpoint_basic(client):
    response = await client.post("/api/v1/ask", json={"query": "What is machine learning?", "model": "llama3.2:3b"})

    assert response.status_code in [200, 500, 503]

    if response.status_code == 200:
        data = response.json()

        assert "query" in data
        assert "answer" in data
        assert "sources" in data
        assert "chunks_used" in data
        assert "search_mode" in data

        assert data["query"] == "What is machine learning?"
        assert isinstance(data["sources"], list)
        assert isinstance(data["chunks_used"], int)


async def test_ask_endpoint_with_hybrid_search(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "neural networks", "model": "llama3.2:3b", "use_hybrid": True, "top_k": 5}
    )

    assert response.status_code in [200, 500, 503]

    if response.status_code == 200:
        data = response.json()
        assert data["query"] == "neural networks"


async def test_ask_endpoint_with_categories(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "computer vision", "model": "llama3.2:3b", "categories": ["cs.CV", "cs.AI"], "top_k": 3}
    )

    assert response.status_code in [200, 500, 503]


async def test_ask_endpoint_validation_errors(client):
    response = await client.post("/api/v1/ask", json={"query": "", "model": "llama3.2:3b"})
    assert response.status_code == 422

    response = await client.post("/api/v1/ask", json={"model": "llama3.2:3b"})
    assert response.status_code == 422

    response = await client.post("/api/v1/ask", json={"query": "test", "model": "llama3.2:3b", "top_k": 0})
    assert response.status_code == 422


async def test_stream_endpoint_basic(client):
    response = await client.post("/api/v1/stream", json={"query": "What is deep learning?", "model": "llama3.2:3b"})

    assert response.status_code in [200, 500, 503]

    if response.status_code == 200:
        assert "text/plain" in response.headers.get("content-type", "")


async def test_stream_endpoint_validation_errors(client):
    response = await client.post("/api/v1/stream", json={"query": "", "model": "llama3.2:3b"})
    assert response.status_code == 422


async def test_ask_without_model_uses_the_default_backend(client):
    """`model` is optional: omitting it must still resolve a backend."""
    response = await client.post("/api/v1/ask", json={"query": "What is machine learning?"})

    assert response.status_code in [200, 500, 502, 503]

    if response.status_code == 200:
        data = response.json()
        assert data["llm_backend"] == "ollama"
        assert data["model"] == "llama3.2:1b"


async def test_ask_reports_the_backend_that_answered(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "neural networks", "llm_backend": "ollama"}
    )

    assert response.status_code in [200, 500, 502, 503]

    if response.status_code == 200:
        data = response.json()
        assert data["llm_backend"] == "ollama"


async def test_ask_with_unconfigured_dgx_backend_explains_why(client):
    """Without DGX variables the request is refused with a clear message."""
    response = await client.post(
        "/api/v1/ask", json={"query": "What is machine learning?", "llm_backend": "dgx"}
    )

    assert response.status_code == 422
    detail = response.json()["detail"]
    assert "DGX__API_URL" in detail
    assert "not configured" in detail


async def test_ask_with_dgx_model_prefix_and_unconfigured_dgx(client):
    response = await client.post(
        "/api/v1/ask",
        json={"query": "What is machine learning?", "model": "dgx/Qwen/Qwen3-Coder-Next-FP8"},
    )

    assert response.status_code == 422
    assert "DGX__API_URL" in response.json()["detail"]


async def test_ask_with_conflicting_backend_selection(client):
    response = await client.post(
        "/api/v1/ask",
        json={
            "query": "What is machine learning?",
            "model": "dgx/Qwen/Qwen3-Coder-Next-FP8",
            "llm_backend": "ollama",
        },
    )

    assert response.status_code == 422
    assert "Conflicting backends" in response.json()["detail"]


async def test_ask_with_unknown_backend_is_rejected_by_the_schema(client):
    response = await client.post(
        "/api/v1/ask", json={"query": "What is machine learning?", "llm_backend": "bedrock"}
    )

    assert response.status_code == 422


async def test_stream_with_unconfigured_dgx_backend_explains_why(client):
    response = await client.post(
        "/api/v1/stream", json={"query": "What is machine learning?", "llm_backend": "dgx"}
    )

    assert response.status_code == 422
    assert "DGX__API_URL" in response.json()["detail"]


async def test_model_field_is_still_accepted_in_the_openapi_schema(client):
    """Swagger must keep offering both `model` and `llm_backend`."""
    schema = (await client.get("/openapi.json")).json()
    properties = schema["components"]["schemas"]["AskRequest"]["properties"]

    assert "model" in properties
    assert "llm_backend" in properties
    assert properties["llm_backend"]["anyOf"][0]["enum"] == ["ollama", "dgx"]


# --------------------------------------------------------------------------
# Per-chunk citations
# --------------------------------------------------------------------------

CHUNK_HITS = [
    {
        "arxiv_id": "p596",
        "title": "Publication 596",
        "chunk_text": "You must meet the rules to claim the credit.",
        "section_title": "Who Qualifies",
        "page_start": 7,
        "page_end": 8,
        "pdf_url": "https://example.test/p596.pdf",
        "score": 1.5,
    },
    {
        # Second chunk of the SAME document: sources dedupe, citations must not
        "arxiv_id": "p596",
        "title": "Publication 596",
        "chunk_text": "Use the worksheet to figure the amount.",
        "section_title": "Figuring the Credit",
        "page_start": 19,
        "page_end": 19,
        "pdf_url": "https://example.test/p596.pdf",
        "score": 1.1,
    },
]


@pytest.fixture
def citing_client():
    """Client whose search returns chunk hits carrying section and pages."""
    from unittest.mock import AsyncMock, MagicMock, Mock

    from fastapi.testclient import TestClient
    from src import dependencies
    from src.main import app

    opensearch = MagicMock()
    opensearch.search_unified = Mock(return_value={"hits": CHUNK_HITS, "total": len(CHUNK_HITS)})

    embeddings = MagicMock()
    embeddings.embed_query = AsyncMock(return_value=[0.1] * 1024)

    llm = MagicMock()
    llm.generate_rag_answer = AsyncMock(return_value={"answer": "Grounded answer."})

    registry = MagicMock()
    registry.resolve = Mock(
        return_value=SimpleNamespace(
            target=SimpleNamespace(label="ollama/llama3.2:1b"),
            backend=SimpleNamespace(value="ollama"),
            model="llama3.2:1b",
            client=llm,
        )
    )

    tracer = MagicMock()
    tracer.client = None

    app.dependency_overrides.update(
        {
            dependencies.get_opensearch_client: lambda: opensearch,
            dependencies.get_embeddings_service: lambda: embeddings,
            dependencies.get_llm_registry: lambda: registry,
            dependencies.get_langfuse_tracer: lambda: tracer,
            dependencies.get_cache_client: lambda: None,
        }
    )
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_ask_returns_one_citation_per_chunk(citing_client):
    response = citing_client.post("/api/v1/ask", json={"query": "Who qualifies for the credit?"})

    assert response.status_code == 200
    data = response.json()

    # sources stays the document-level URL list: contract unchanged
    assert data["sources"] == ["https://example.test/p596.pdf"]

    # citations are per chunk, so the same document appears twice
    assert len(data["citations"]) == 2
    first, second = data["citations"]

    assert first["arxiv_id"] == "p596"
    assert first["title"] == "Publication 596"
    assert first["section"] == "Who Qualifies"
    assert first["page_start"] == 7
    assert first["page_end"] == 8
    assert first["snippet"].startswith("You must meet the rules")
    assert first["pdf_url"] == "https://example.test/p596.pdf"
    assert first["score"] == pytest.approx(1.5)

    assert second["section"] == "Figuring the Credit"
    assert second["page_start"] == 19
    assert second["page_end"] == 19


def test_ask_citation_fields_are_all_present(citing_client):
    """Every field the citation contract promises."""
    response = citing_client.post("/api/v1/ask", json={"query": "Who qualifies?"})

    expected = {"arxiv_id", "title", "section", "page_start", "page_end", "snippet", "pdf_url", "score"}
    assert set(response.json()["citations"][0]) == expected


def test_ask_passes_section_and_page_to_the_model(citing_client):
    """The context the model sees must name the section and page."""
    citing_client.post("/api/v1/ask", json={"query": "Who qualifies?"})

    registry = citing_client.app.dependency_overrides[
        __import__("src.dependencies", fromlist=["x"]).get_llm_registry
    ]()
    call = registry.resolve.return_value.client.generate_rag_answer.await_args
    chunks = call.kwargs["chunks"]

    assert chunks[0]["section_title"] == "Who Qualifies"
    assert chunks[0]["page_start"] == 7


def test_ask_without_pages_returns_no_citations_but_still_answers(citing_client):
    """Chunks indexed before page provenance: answer yes, citation no."""
    from src import dependencies

    opensearch = citing_client.app.dependency_overrides[dependencies.get_opensearch_client]()
    opensearch.search_unified.return_value = {
        "hits": [{"arxiv_id": "old", "title": "Old", "chunk_text": "text", "pdf_url": "u", "score": 1.0}],
        "total": 1,
    }

    response = citing_client.post("/api/v1/ask", json={"query": "anything?"})

    assert response.status_code == 200
    assert response.json()["answer"] == "Grounded answer."
    assert response.json()["citations"] == []
