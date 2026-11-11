"""Shared pytest fixtures for unit and API tests."""

from unittest.mock import AsyncMock, Mock

import pytest
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

from src.config import DGXSettings, Settings
from src.services.agents.context import Context
from src.services.llm.registry import LLMClientRegistry


@pytest.fixture
def mock_opensearch_client():
    """OpenSearch client mock with default hybrid-search hits."""
    client = Mock()
    client.search_unified = Mock(
        return_value={
            "hits": [
                {
                    "chunk_text": (
                        "Transformers are neural network architectures "
                        "based on self-attention mechanisms."
                    ),
                    "arxiv_id": "1706.03762",
                    "title": "Attention Is All You Need",
                    "authors": "Vaswani et al.",
                    "score": 0.95,
                    "section_title": "Introduction",
                    "page_start": 1,
                    "page_end": 2,
                    "pdf_url": "https://arxiv.org/pdf/1706.03762.pdf",
                },
                {
                    "chunk_text": "Deep learning uses multiple layers to learn representations.",
                    "arxiv_id": "1234.5678",
                    "title": "Deep Learning Basics",
                    "authors": "Author One",
                    "score": 0.85,
                    "section_title": "Abstract",
                    "page_start": 1,
                    "page_end": 1,
                    "pdf_url": "https://arxiv.org/pdf/1234.5678.pdf",
                },
            ],
            "total": 2,
        }
    )
    return client


@pytest.fixture
def mock_jina_embeddings_client():
    """Jina embeddings client mock."""
    client = Mock()
    client.embed_query = AsyncMock(return_value=[0.1] * 8)
    return client


@pytest.fixture
def mock_llm_client():
    """Generation backend client mock (the LLMClient surface)."""
    client = Mock()
    client.create_llm = Mock(return_value=Mock())
    client.get_langchain_model = Mock(return_value=Mock())
    client.get_structured_model = Mock(return_value=Mock())
    return client



@pytest.fixture
def mock_llm_registry(mock_llm_client):
    """Real registry over a mocked Ollama client.

    The DGX is switched off explicitly rather than relying on the ambient .env,
    so these tests behave the same on a machine that has it configured.
    """
    return LLMClientRegistry(
        ollama_client=mock_llm_client,
        settings=Settings(dgx=DGXSettings(api_url="", api_key="", model="")),
    )


@pytest.fixture
def test_context(mock_opensearch_client, mock_llm_client, mock_jina_embeddings_client):
    """Runtime Context for agent node unit tests."""
    return Context(
        llm_client=mock_llm_client,
        opensearch_client=mock_opensearch_client,
        embeddings_client=mock_jina_embeddings_client,
        langfuse_tracer=None,
        max_retrieval_attempts=2,
    )


@pytest.fixture
def sample_human_message():
    return HumanMessage(content="What is machine learning?")


@pytest.fixture
def sample_ai_message():
    return AIMessage(content="Machine learning is a subset of artificial intelligence.")


@pytest.fixture
def sample_tool_message():
    return ToolMessage(
        content="Transformers are neural network architectures based on self-attention.",
        tool_call_id="retrieve_1",
        name="retrieve_papers",
    )
