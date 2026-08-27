"""Unit tests for agentic factory and retrieval filter wiring."""

from unittest.mock import AsyncMock, Mock

import pytest

from src.services.agents.factory import make_agentic_rag_service
from src.services.agents.retrieval import search_papers_as_documents


class TestMakeAgenticRagServiceFactory:
    def test_accepts_model_kwarg_from_settings(self):
        """dependencies.py passes model=settings.ollama_model — must not TypeError."""
        opensearch = Mock()
        ollama = Mock()
        embeddings = Mock()

        service = make_agentic_rag_service(
            opensearch_client=opensearch,
            ollama_client=ollama,
            embeddings_client=embeddings,
            langfuse_tracer=None,
            model="llama3.2:1b",
            top_k=3,
            use_hybrid=True,
        )

        assert service.graph_config.model == "llama3.2:1b"
        assert service.graph_config.top_k == 3
        assert service.graph_config.use_hybrid is True

    def test_model_optional_uses_graph_default(self):
        service = make_agentic_rag_service(
            opensearch_client=Mock(),
            ollama_client=Mock(),
            embeddings_client=Mock(),
        )
        assert service.graph_config.model  # GraphConfig default


class TestSearchPapersDomainsFilter:
    @pytest.mark.asyncio
    async def test_domains_reach_search_unified(self):
        opensearch = Mock()
        opensearch.search_unified.return_value = {
            "hits": [
                {
                    "arxiv_id": "1706.03762",
                    "title": "Attention Is All You Need",
                    "authors": "Vaswani et al.",
                    "chunk_text": "Transformers...",
                    "score": 0.9,
                    "domains": ["knowledge-graphs"],
                }
            ],
            "total": 1,
        }
        embeddings = Mock()
        embeddings.embed_query = AsyncMock(return_value=[0.1, 0.2, 0.3])

        docs = await search_papers_as_documents(
            opensearch_client=opensearch,
            embeddings_client=embeddings,
            query="interactive knowledge graph",
            top_k=3,
            use_hybrid=True,
            categories=["cs.AI"],
            domains=["knowledge-graphs"],
        )

        assert len(docs) == 1
        kwargs = opensearch.search_unified.call_args.kwargs
        assert kwargs["domains"] == ["knowledge-graphs"]
        assert kwargs["categories"] == ["cs.AI"]
        assert kwargs["size"] == 3
        assert kwargs["use_hybrid"] is True
        assert kwargs["query"] == "interactive knowledge graph"

    @pytest.mark.asyncio
    async def test_ask_runtime_context_passes_domains_to_search(self):
        """AgenticRAGService.ask populates Context; tool_retrieve uses search_unified domains."""
        from langchain_core.messages import AIMessage, HumanMessage

        from src.services.agents.agentic_rag import AgenticRAGService
        from src.services.agents.config import GraphConfig
        from src.services.agents.models import GuardrailScoring, SourceItem

        opensearch = Mock()
        opensearch.search_unified.return_value = {
            "hits": [
                {
                    "arxiv_id": "1905.00001",
                    "title": "KG paper",
                    "authors": "A",
                    "chunk_text": "knowledge graph impacts",
                    "score": 1.0,
                    "domains": ["knowledge-graphs"],
                }
            ],
            "total": 1,
        }
        embeddings = Mock()
        embeddings.embed_query = AsyncMock(return_value=[0.1] * 8)
        ollama = Mock()
        # Guardrail + grade + generate need langchain model; stub via graph.ainvoke instead
        service = AgenticRAGService(
            opensearch_client=opensearch,
            ollama_client=ollama,
            embeddings_client=embeddings,
            langfuse_tracer=None,
            graph_config=GraphConfig(model="llama3.2:1b", top_k=3),
        )

        captured_context = {}

        async def fake_ainvoke(state_input, config=None, context=None):
            captured_context["ctx"] = context
            return {
                "messages": [
                    HumanMessage(content="query"),
                    AIMessage(content="answer from KG papers"),
                ],
                "retrieval_attempts": 1,
                "guardrail_result": GuardrailScoring(score=90, reason="ok"),
                "relevant_sources": [
                    SourceItem(
                        arxiv_id="1905.00001",
                        title="KG paper",
                        authors=["A"],
                        url="https://arxiv.org/pdf/1905.00001.pdf",
                        relevance_score=1.0,
                    )
                ],
                "grading_results": [],
                "metadata": {"chunks_retrieved": 1},
                "original_query": "query",
                "rewritten_query": None,
                "routing_decision": "generate_answer",
                "relevant_tool_artefacts": None,
            }

        service.graph.ainvoke = fake_ainvoke

        result = await service.ask(
            query="How to turn a network into a knowledge graph?",
            model="llama3.2:1b",
            top_k=3,
            use_hybrid=True,
            categories=None,
            domains=["knowledge-graphs"],
        )

        ctx = captured_context["ctx"]
        assert ctx.domains == ["knowledge-graphs"]
        assert ctx.top_k == 3
        assert ctx.use_hybrid is True
        assert ctx.model_name == "llama3.2:1b"
        assert result["chunks_used"] == 1
        assert result["sources"] == ["https://arxiv.org/pdf/1905.00001.pdf"]
        assert result.get("trace_id") is None


class TestAskReturnsLangfuseTraceId:
    @pytest.mark.asyncio
    async def test_ask_includes_trace_id_when_langfuse_enabled(self):
        """When Langfuse client is active, ask() must return a non-null trace_id."""
        from contextlib import contextmanager

        from langchain_core.messages import AIMessage, HumanMessage

        from src.services.agents.agentic_rag import AgenticRAGService
        from src.services.agents.config import GraphConfig
        from src.services.agents.models import GuardrailScoring

        fake_span = Mock()
        fake_span.trace_id = "lf-trace-abc123"
        fake_span.update = Mock()
        fake_span.end = Mock()

        @contextmanager
        def fake_start_as_current_span(**kwargs):
            yield fake_span

        langfuse = Mock()
        langfuse.client = Mock()
        langfuse.client.start_as_current_span = fake_start_as_current_span
        langfuse.get_trace_id = Mock(return_value="lf-trace-abc123")
        langfuse.flush = Mock()

        service = AgenticRAGService(
            opensearch_client=Mock(),
            ollama_client=Mock(),
            embeddings_client=Mock(),
            langfuse_tracer=langfuse,
            graph_config=GraphConfig(model="llama3.2:1b"),
        )

        async def fake_ainvoke(state_input, config=None, context=None):
            return {
                "messages": [HumanMessage(content="q"), AIMessage(content="a")],
                "retrieval_attempts": 0,
                "guardrail_result": GuardrailScoring(score=90, reason="ok"),
                "relevant_sources": [],
                "grading_results": [],
                "metadata": {"chunks_retrieved": 0},
                "original_query": "q",
                "rewritten_query": None,
                "routing_decision": "generate_answer",
                "relevant_tool_artefacts": None,
            }

        service.graph.ainvoke = fake_ainvoke

        result = await service.ask(query="What is a knowledge graph?")

        assert result["trace_id"] == "lf-trace-abc123"
        langfuse.get_trace_id.assert_called()
        langfuse.flush.assert_called()
