from unittest.mock import AsyncMock, Mock

import pytest
from fastapi.testclient import TestClient
from src import dependencies
from src.main import app
from src.services.agents.agentic_rag import AgenticRAGService


@pytest.fixture
def mock_agentic_rag_service():
    """Mock AgenticRAGService for API testing."""
    service = Mock(spec=AgenticRAGService)
    service.ask = AsyncMock(return_value={
        "query": "What is machine learning?",
        "answer": "Machine learning is a subset of AI that enables systems to learn from data.",
        "sources": ["https://arxiv.org/pdf/2301.00001.pdf"],
        "chunks_used": 3,
        "search_mode": "hybrid",
        "reasoning_steps": [
            "Validated query is about AI research",
            "Retrieved 3 relevant papers",
            "Generated answer from sources"
        ],
        "retrieval_attempts": 1,
        "rewritten_query": None,
    })
    return service


@pytest.fixture
def client(mock_agentic_rag_service):
    """FastAPI test client with mocked dependencies."""
    # Override the dependency to return our mock service
    def override_get_agentic_rag_service():
        return mock_agentic_rag_service

    app.dependency_overrides[dependencies.get_agentic_rag_service] = override_get_agentic_rag_service

    yield TestClient(app)

    # Clean up after test
    app.dependency_overrides.clear()


@pytest.fixture
def real_service_client():
    """Client backed by a real service over a real registry (no DGX configured)."""
    from src.config import DGXSettings, Settings
    from src.services.llm.registry import LLMClientRegistry

    registry = LLMClientRegistry(
        ollama_client=Mock(),
        settings=Settings(dgx=DGXSettings(api_url="", api_key="", model="")),
    )
    service = AgenticRAGService(
        opensearch_client=Mock(),
        llm_registry=registry,
        embeddings_client=Mock(),
        langfuse_tracer=None,
    )

    app.dependency_overrides[dependencies.get_agentic_rag_service] = lambda: service
    yield TestClient(app)
    app.dependency_overrides.clear()


class TestAgenticAskEndpoint:
    """Tests for POST /api/v1/ask-agentic endpoint."""

    def test_ask_agentic_success(self, client, mock_agentic_rag_service):
        """Test successful agentic RAG request."""
        response = client.post(
            "/api/v1/ask-agentic",
            json={
                "query": "What is machine learning?",
                "model": "llama3.2:1b",
                "top_k": 3,
                "use_hybrid": True
            }
        )

        assert response.status_code == 200
        data = response.json()

        # Verify response structure
        assert "query" in data
        assert "answer" in data
        assert "sources" in data
        assert "reasoning_steps" in data
        assert "retrieval_attempts" in data
        assert "chunks_used" in data
        assert "search_mode" in data

        # Verify content
        assert data["query"] == "What is machine learning?"
        assert "machine learning" in data["answer"].lower()
        assert len(data["sources"]) > 0
        assert len(data["reasoning_steps"]) > 0
        assert data["retrieval_attempts"] == 1
        assert data["chunks_used"] == 3

        call_kwargs = mock_agentic_rag_service.ask.call_args.kwargs
        assert call_kwargs["query"] == "What is machine learning?"
        assert call_kwargs["model"] == "llama3.2:1b"
        assert call_kwargs["top_k"] == 3
        assert call_kwargs["use_hybrid"] is True

    def test_ask_agentic_minimal_request(self, client, mock_agentic_rag_service):
        """Test agentic RAG with minimal required fields."""
        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": "What is neural network?"}
        )

        assert response.status_code == 200
        data = response.json()
        assert "answer" in data

    def test_ask_agentic_empty_query(self, client, mock_agentic_rag_service):
        """Test agentic RAG with empty query returns 422."""
        mock_agentic_rag_service.ask = AsyncMock(side_effect=ValueError("Query cannot be empty"))

        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": ""}
        )

        assert response.status_code == 422

    def test_ask_agentic_missing_query(self, client):
        """Test agentic RAG without query field returns 422."""
        response = client.post(
            "/api/v1/ask-agentic",
            json={"model": "llama3.2:1b"}
        )

        assert response.status_code == 422

    def test_ask_agentic_service_error(self, client, mock_agentic_rag_service):
        """Test agentic RAG when service raises exception."""
        mock_agentic_rag_service.ask = AsyncMock(side_effect=Exception("Service error"))

        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": "Test query"}
        )

        assert response.status_code == 500
        data = response.json()
        assert "detail" in data

    def test_ask_agentic_with_sources(self, client, mock_agentic_rag_service):
        """Test that sources are properly returned in response."""
        mock_agentic_rag_service.ask = AsyncMock(return_value={
            "query": "What is transformer architecture?",
            "answer": "Transformers use self-attention mechanisms.",
            "sources": ["https://arxiv.org/pdf/1706.03762.pdf"],
            "chunks_used": 1,
            "search_mode": "hybrid",
            "reasoning_steps": ["Retrieved papers", "Generated answer"],
            "retrieval_attempts": 1,
            "rewritten_query": None,
        })

        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": "What is transformer architecture?"}
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["sources"]) == 1
        assert "1706.03762" in data["sources"][0]

    def test_ask_agentic_reasoning_steps(self, client, mock_agentic_rag_service):
        """Test that reasoning steps are included in response."""
        mock_agentic_rag_service.ask = AsyncMock(return_value={
            "query": "What is deep learning?",
            "answer": "Deep learning is...",
            "sources": [],
            "chunks_used": 0,
            "search_mode": "hybrid",
            "reasoning_steps": [
                "Query validation passed",
                "Retrieved 3 papers",
                "Graded documents as relevant",
                "Generated final answer"
            ],
            "retrieval_attempts": 1,
            "rewritten_query": None,
        })

        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": "What is deep learning?"}
        )

        assert response.status_code == 200
        data = response.json()
        assert len(data["reasoning_steps"]) == 4
        assert "Query validation passed" in data["reasoning_steps"]

    def test_ask_agentic_with_rewritten_query(self, client, mock_agentic_rag_service):
        """Test response when query was rewritten."""
        mock_agentic_rag_service.ask = AsyncMock(return_value={
            "query": "ML stuff",
            "answer": "Machine learning...",
            "sources": [],
            "chunks_used": 0,
            "search_mode": "hybrid",
            "reasoning_steps": ["Query rewritten", "Retrieved papers"],
            "retrieval_attempts": 2,
            "rewritten_query": "What are the key concepts in machine learning?",
        })

        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": "ML stuff"}
        )

        assert response.status_code == 200
        data = response.json()
        assert data["rewritten_query"] == "What are the key concepts in machine learning?"
        assert data["retrieval_attempts"] == 2

    def test_ask_agentic_custom_model(self, client, mock_agentic_rag_service):
        """Test agentic RAG with custom model parameter."""
        response = client.post(
            "/api/v1/ask-agentic",
            json={
                "query": "What is AI?",
                "model": "llama3.2:3b"
            }
        )

        assert response.status_code == 200
        # Verify the service was called with the custom model
        mock_agentic_rag_service.ask.assert_called_once()
        call_kwargs = mock_agentic_rag_service.ask.call_args.kwargs
        assert call_kwargs["model"] == "llama3.2:3b"

    def test_ask_agentic_passes_domains_and_categories(self, client, mock_agentic_rag_service):
        """AskRequest domains/categories must reach AgenticRAGService.ask()."""
        response = client.post(
            "/api/v1/ask-agentic",
            json={
                "query": "What is a knowledge graph?",
                "domains": ["knowledge-graphs"],
                "categories": ["cs.AI"],
                "top_k": 2,
                "use_hybrid": False,
            },
        )

        assert response.status_code == 200
        call_kwargs = mock_agentic_rag_service.ask.call_args.kwargs
        assert call_kwargs["domains"] == ["knowledge-graphs"]
        assert call_kwargs["categories"] == ["cs.AI"]
        assert call_kwargs["top_k"] == 2
        assert call_kwargs["use_hybrid"] is False

    def test_ask_agentic_search_mode_hybrid(self, client, mock_agentic_rag_service):
        """Test that search_mode is set correctly for hybrid search."""
        response = client.post(
            "/api/v1/ask-agentic",
            json={
                "query": "What is AI?",
                "use_hybrid": True
            }
        )

        assert response.status_code == 200
        data = response.json()
        assert data["search_mode"] == "hybrid"

    def test_ask_agentic_search_mode_bm25(self, client, mock_agentic_rag_service):
        """Test that search_mode is set correctly for BM25 search."""
        mock_agentic_rag_service.ask = AsyncMock(return_value={
            "query": "What is AI?",
            "answer": "AI is...",
            "sources": [],
            "chunks_used": 0,
            "search_mode": "bm25",
            "reasoning_steps": [],
            "retrieval_attempts": 0,
            "rewritten_query": None,
        })
        response = client.post(
            "/api/v1/ask-agentic",
            json={
                "query": "What is AI?",
                "use_hybrid": False
            }
        )

        assert response.status_code == 200
        data = response.json()
        assert data["search_mode"] == "bm25"

    def test_ask_agentic_returns_trace_id_when_present(self, client, mock_agentic_rag_service):
        """Router must surface trace_id from the service result (Langfuse feedback handle)."""
        mock_agentic_rag_service.ask = AsyncMock(return_value={
            "query": "What is AI?",
            "answer": "AI is...",
            "sources": [],
            "chunks_used": 0,
            "search_mode": "hybrid",
            "reasoning_steps": ["Validated query scope (score: 85/100)"],
            "retrieval_attempts": 1,
            "rewritten_query": None,
            "trace_id": "lf-trace-from-service",
        })

        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": "What is AI?"},
        )

        assert response.status_code == 200
        assert response.json()["trace_id"] == "lf-trace-from-service"


class TestAgenticBackendSelection:
    """The graph must honour the request's backend, not a fixed Ollama."""

    def test_llm_backend_field_is_forwarded_to_the_service(self, client, mock_agentic_rag_service):
        response = client.post(
            "/api/v1/ask-agentic",
            json={"query": "What are transformers?", "llm_backend": "ollama"},
        )

        assert response.status_code == 200
        assert mock_agentic_rag_service.ask.await_args.kwargs["llm_backend"] == "ollama"

    def test_model_prefix_is_forwarded_untouched(self, client, mock_agentic_rag_service):
        """Resolution belongs to the service, so the router passes the raw field."""
        client.post(
            "/api/v1/ask-agentic",
            json={"query": "What are transformers?", "model": "dgx/Qwen/Qwen3-Coder-Next-FP8"},
        )

        assert mock_agentic_rag_service.ask.await_args.kwargs["model"] == "dgx/Qwen/Qwen3-Coder-Next-FP8"

    def test_unconfigured_dgx_is_refused_with_a_clear_message(self, real_service_client):
        response = real_service_client.post(
            "/api/v1/ask-agentic", json={"query": "What are transformers?", "llm_backend": "dgx"}
        )

        assert response.status_code == 422
        detail = response.json()["detail"]
        assert "DGX__API_URL" in detail
        assert "not configured" in detail


class TestAgenticCitations:
    """Citations come back per chunk, bypassing the per-document dedupe."""

    def test_citations_are_returned_per_chunk(self, client, mock_agentic_rag_service):
        from src.schemas.api.citation import Citation

        mock_agentic_rag_service.ask = AsyncMock(
            return_value={
                "query": "Who qualifies?",
                "answer": "Grounded answer.",
                "sources": ["https://example.test/p596.pdf"],
                "citations": [
                    Citation(
                        arxiv_id="p596",
                        title="Publication 596",
                        section="Who Qualifies",
                        page_start=7,
                        page_end=8,
                        snippet="You must meet the rules.",
                        pdf_url="https://example.test/p596.pdf",
                        score=1.5,
                    ),
                    Citation(
                        arxiv_id="p596",
                        title="Publication 596",
                        section="Figuring the Credit",
                        page_start=19,
                        page_end=19,
                        snippet="Use the worksheet.",
                        pdf_url="https://example.test/p596.pdf",
                        score=1.1,
                    ),
                ],
                "chunks_used": 2,
                "search_mode": "hybrid",
                "reasoning_steps": [],
                "retrieval_attempts": 1,
                "rewritten_query": None,
            }
        )

        response = client.post("/api/v1/ask-agentic", json={"query": "Who qualifies?"})

        assert response.status_code == 200
        data = response.json()

        # one source, two citations from the same document
        assert len(data["sources"]) == 1
        assert len(data["citations"]) == 2
        assert [c["section"] for c in data["citations"]] == ["Who Qualifies", "Figuring the Credit"]
        assert [c["page_start"] for c in data["citations"]] == [7, 19]

    def test_citations_default_to_empty(self, client, mock_agentic_rag_service):
        """A run with no page provenance still answers."""
        response = client.post("/api/v1/ask-agentic", json={"query": "What is machine learning?"})

        assert response.status_code == 200
        assert response.json()["citations"] == []


def _sse_events(response):
    import json

    return [json.loads(line[len("data: ") :]) for line in response.text.splitlines() if line.startswith("data: ")]


def _events(items, error=None):
    async def gen():
        for item in items:
            yield item
        if error is not None:
            raise error

    return gen()


class TestAgenticAskStreamEndpoint:
    """Tests for POST /api/v1/ask-agentic/stream."""

    def test_streams_steps_chunks_then_the_full_response(self, client, mock_agentic_rag_service):
        result = dict(mock_agentic_rag_service.ask.return_value, llm_backend="dgx", model="deepseek-v4.1-flash")
        mock_agentic_rag_service.ask_stream = Mock(
            return_value=_events(
                [
                    {"type": "step", "node": "guardrail"},
                    {"type": "step", "node": "generate_answer"},
                    {"type": "token", "text": "Machine learning "},
                    {"type": "token", "text": "is a subset of AI."},
                    {"type": "result", "result": result},
                ]
            )
        )

        response = client.post("/api/v1/ask-agentic/stream", json={"query": "What is ML?", "llm_backend": "dgx"})

        assert response.status_code == 200
        assert response.headers["content-type"].startswith("text/event-stream")
        events = _sse_events(response)
        assert events[:4] == [
            {"step": "guardrail"},
            {"step": "generate_answer"},
            {"chunk": "Machine learning "},
            {"chunk": "is a subset of AI."},
        ]
        final = events[-1]
        assert final["done"] is True
        assert final["answer"] == result["answer"]
        assert final["model"] == "deepseek-v4.1-flash"
        assert final["retrieval_attempts"] == 1
        assert final["citations"] == []
        kwargs = mock_agentic_rag_service.ask_stream.call_args.kwargs
        assert kwargs["query"] == "What is ML?" and kwargs["llm_backend"] == "dgx"

    def test_openapi_documents_the_stream_as_event_stream(self, client):
        responses = client.get("/openapi.json").json()["paths"]["/api/v1/ask-agentic/stream"]["post"]["responses"]

        assert list(responses["200"]["content"]) == ["text/event-stream"]

    def test_backend_failure_mid_stream_becomes_an_error_event(self, client, mock_agentic_rag_service):
        from src.exceptions import LLMException

        mock_agentic_rag_service.ask_stream = Mock(
            return_value=_events([{"type": "token", "text": "Partial"}], error=LLMException("DGX timed out"))
        )

        response = client.post("/api/v1/ask-agentic/stream", json={"query": "What is ML?"})

        assert response.status_code == 200
        assert _sse_events(response) == [{"chunk": "Partial"}, {"error": "LLM backend error: DGX timed out"}]

    def test_unexpected_failure_mid_stream_becomes_an_error_event(self, client, mock_agentic_rag_service):
        mock_agentic_rag_service.ask_stream = Mock(return_value=_events([], error=RuntimeError("boom")))

        response = client.post("/api/v1/ask-agentic/stream", json={"query": "What is ML?"})

        assert _sse_events(response) == [{"error": "Error processing question: boom"}]

    def test_unconfigured_backend_is_a_422_before_streaming(self, real_service_client):
        response = real_service_client.post(
            "/api/v1/ask-agentic/stream", json={"query": "What are transformers?", "llm_backend": "dgx"}
        )

        assert response.status_code == 422
        assert "not configured" in response.json()["detail"]

    def test_blank_query_is_a_422_before_streaming(self, real_service_client):
        response = real_service_client.post("/api/v1/ask-agentic/stream", json={"query": "   "})

        assert response.status_code == 422
        assert "Query cannot be empty" in response.json()["detail"]
