"""Tests for AgenticRAGService using LangGraph 2.0 Runtime pattern."""

from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from src.services.agents.agentic_rag import AgenticRAGService
from src.services.agents.config import GraphConfig
from src.services.agents.models import GuardrailScoring


@pytest.fixture
def test_service(mock_opensearch_client, mock_llm_registry, mock_jina_embeddings_client):
    """Create AgenticRAGService with mocked dependencies."""
    config = GraphConfig(
        model="llama3.2:1b",
        temperature=0.0,
        top_k=3,
        use_hybrid=True,
        max_retrieval_attempts=2,
        guardrail_threshold=60,
    )
    return AgenticRAGService(
        opensearch_client=mock_opensearch_client,
        llm_registry=mock_llm_registry,
        embeddings_client=mock_jina_embeddings_client,
        langfuse_tracer=None,
        graph_config=config,
    )


class TestAgenticRAGServiceInitialization:
    """Tests for service initialization."""

    def test_service_initialization(self, test_service):
        """Test that service initializes correctly."""
        assert test_service.opensearch is not None
        assert test_service.llm_registry is not None
        assert test_service.embeddings is not None
        assert test_service.graph is not None
        assert test_service.graph_config is not None

    def test_graph_config_values(self, test_service):
        """Test graph configuration values."""
        assert test_service.graph_config.model == "llama3.2:1b"
        assert test_service.graph_config.top_k == 3
        assert test_service.graph_config.use_hybrid is True
        assert test_service.graph_config.max_retrieval_attempts == 2
        assert test_service.graph_config.guardrail_threshold == 60


class TestAgenticRAGAskMethod:
    """Tests for the ask() method."""

    @pytest.mark.asyncio
    async def test_ask_empty_query_validation(self, test_service):
        """Test that empty query raises ValueError."""
        with pytest.raises(ValueError, match="Query cannot be empty"):
            await test_service.ask(query="")

        with pytest.raises(ValueError, match="Query cannot be empty"):
            await test_service.ask(query="   ")

    @pytest.mark.asyncio
    async def test_ask_with_model_override(self, test_service):
        """Test ask method with model parameter override."""
        mock_final_state = {
            "messages": [
                HumanMessage(content="Test query"),
                AIMessage(content="Test answer"),
            ],
            "retrieval_attempts": 0,
            "guardrail_result": GuardrailScoring(score=85, reason="Relevant"),
            "sources": [],
            "relevant_sources": [],
            "grading_results": [],
            "metadata": {},
            "original_query": "Test query",
            "rewritten_query": None,
            "routing_decision": "generate_answer",
            "relevant_tool_artefacts": None,
        }

        test_service.graph.ainvoke = AsyncMock(return_value=mock_final_state)

        result = await test_service.ask(query="Test query", model="llama3.2:3b")

        assert result is not None
        # Verify graph was called
        test_service.graph.ainvoke.assert_called_once()


class TestAgenticRAGGraphVisualization:
    """Tests for graph visualization methods."""

    def test_get_graph_mermaid(self, test_service):
        """Test Mermaid diagram generation."""
        mermaid = test_service.get_graph_mermaid()

        assert isinstance(mermaid, str)
        assert len(mermaid) > 0
        assert "graph" in mermaid.lower() or "flowchart" in mermaid.lower()


class TestAgenticRAGErrorHandling:
    """Tests for error handling scenarios."""

    @pytest.mark.asyncio
    async def test_ask_with_graph_execution_error(self, test_service):
        """Test error handling when graph execution fails."""
        # Mock graph to raise an exception
        test_service.graph.ainvoke = AsyncMock(side_effect=Exception("Graph execution failed"))

        with pytest.raises(Exception, match="Graph execution failed"):
            await test_service.ask(query="Test query")


# ---------------------------------------------------------------------------
# ask_stream
# ---------------------------------------------------------------------------

FINAL_STATE = {
    "messages": [HumanMessage(content="Test query"), AIMessage(content="Hello world")],
    "retrieval_attempts": 1,
    "guardrail_result": GuardrailScoring(score=85, reason="Relevant"),
    "sources": [],
    "relevant_sources": [],
    "grading_results": [],
    "metadata": {},
    "original_query": "Test query",
    "rewritten_query": None,
    "routing_decision": "generate_answer",
    "relevant_tool_artefacts": None,
}


class FakeStreamingGraph:
    """Stands in for the compiled graph: replays ``astream`` parts."""

    def __init__(self, parts, error=None, block=None):
        self.parts = parts
        self.error = error
        self.block = block
        self.calls = []

    async def astream(self, state_input, config=None, context=None, stream_mode=None):
        self.calls.append(stream_mode)
        for part in self.parts:
            yield part
        if self.block is not None:
            await self.block.wait()
        if self.error is not None:
            raise self.error


async def collect(events):
    return [event async for event in events]


class TestAgenticRAGAskStream:
    async def test_steps_answer_tokens_then_result(self, test_service):
        from langchain_core.messages import AIMessageChunk

        test_service.graph = FakeStreamingGraph(
            [
                ("tasks", {"id": "1", "name": "guardrail", "input": {}, "triggers": []}),
                ("messages", (AIMessageChunk(content='{"score": 85'), {"langgraph_node": "guardrail"})),
                ("tasks", {"id": "1", "name": "guardrail", "result": [], "error": None}),
                ("tasks", {"id": "2", "name": "generate_answer", "input": {}, "triggers": []}),
                ("messages", (AIMessageChunk(content="Hello"), {"langgraph_node": "generate_answer"})),
                (
                    "messages",
                    (AIMessageChunk(content=[{"type": "text", "text": " world"}]), {"langgraph_node": "generate_answer"}),
                ),
                # The whole message the node returns: already streamed, not a token
                ("messages", (AIMessage(content="Hello world"), {"langgraph_node": "generate_answer"})),
                ("values", FINAL_STATE),
            ]
        )

        events = await collect(test_service.ask_stream(query="Test query"))

        assert events[:-1] == [
            {"type": "step", "node": "guardrail"},
            {"type": "step", "node": "generate_answer"},
            {"type": "token", "text": "Hello"},
            {"type": "token", "text": " world"},
        ]
        assert events[-1]["type"] == "result"
        assert events[-1]["result"]["answer"] == "Hello world"
        assert events[-1]["result"]["retrieval_attempts"] == 1
        assert test_service.graph.calls == [["tasks", "messages", "values"]]

    async def test_real_graph_streams_the_answer_node_tokens(self, test_service):
        """LangGraph streams a node's ``ainvoke`` call; the other nodes' tokens stay internal."""
        from typing import TypedDict

        from langchain_core.language_models import GenericFakeChatModel
        from langgraph.graph import END, START, StateGraph

        class State(TypedDict):
            messages: list
            retrieval_attempts: int

        async def grade_documents(state):
            await GenericFakeChatModel(messages=iter([AIMessage(content='{"relevant": true}')])).ainvoke("x")
            return {"retrieval_attempts": 1}

        async def generate_answer(state):
            reply = await GenericFakeChatModel(messages=iter([AIMessage(content="IPF rakes margins")])).ainvoke("x")
            return {"messages": state["messages"] + [AIMessage(content=reply.content)]}

        graph = StateGraph(State)
        graph.add_node("grade_documents", grade_documents)
        graph.add_node("generate_answer", generate_answer)
        graph.add_edge(START, "grade_documents")
        graph.add_edge("grade_documents", "generate_answer")
        graph.add_edge("generate_answer", END)
        test_service.graph = graph.compile()

        events = await collect(test_service.ask_stream(query="What is IPF?"))

        tokens = "".join(e["text"] for e in events if e["type"] == "token")
        steps = [e["node"] for e in events if e["type"] == "step"]
        assert tokens == "IPF rakes margins"
        assert steps == ["grade_documents", "generate_answer"]
        assert events[-1]["result"]["answer"] == "IPF rakes margins"

    async def test_empty_query_raises_before_streaming(self, test_service):
        with pytest.raises(ValueError, match="Query cannot be empty"):
            test_service.ask_stream(query="  ")

    async def test_run_failure_is_raised_from_the_iterator(self, test_service):
        test_service.graph = FakeStreamingGraph(
            [("tasks", {"id": "1", "name": "guardrail", "input": {}, "triggers": []})],
            error=RuntimeError("backend went away"),
        )

        events = test_service.ask_stream(query="Test query")
        assert await events.__anext__() == {"type": "step", "node": "guardrail"}
        with pytest.raises(RuntimeError, match="backend went away"):
            await events.__anext__()

    async def test_closing_the_stream_cancels_the_run(self, test_service):
        import asyncio

        block = asyncio.Event()
        test_service.graph = FakeStreamingGraph(
            [("tasks", {"id": "1", "name": "guardrail", "input": {}, "triggers": []})], block=block
        )
        tasks_before = asyncio.all_tasks()

        events = test_service.ask_stream(query="Test query")
        await events.__anext__()
        await events.aclose()

        leftover = [t for t in asyncio.all_tasks() - tasks_before if not t.done()]
        assert leftover == []
        assert not block.is_set()

    async def test_ask_still_uses_ainvoke(self, test_service):
        test_service.graph.ainvoke = AsyncMock(return_value=FINAL_STATE)
        test_service.graph.astream = Mock(side_effect=AssertionError("ask() must not stream"))

        result = await test_service.ask(query="Test query")

        assert result["answer"] == "Hello world"
