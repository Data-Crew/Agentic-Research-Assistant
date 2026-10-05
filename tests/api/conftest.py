from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from asgi_lifespan import LifespanManager
from httpx import ASGITransport, AsyncClient
from src.config import DGXSettings, Settings
from src.main import app
from src.services.llm.registry import LLMClientRegistry


def _dgx_off_registry(ollama_client, settings=None):
    """Registry with the DGX switched off, whatever the developer's .env says.

    Keeps API tests deterministic and offline: a request asking for the DGX is
    refused by the selector instead of reaching a real endpoint.
    """
    return LLMClientRegistry(
        ollama_client=ollama_client,
        settings=Settings(dgx=DGXSettings(api_url="", api_key="", model="")),
    )


@pytest.fixture(scope="session")
def anyio_backend() -> str:
    """Async backend for testing."""
    return "asyncio"


@pytest.fixture
async def client():
    """HTTP client for API testing with mocked services."""
    mock_cache = MagicMock()
    mock_cache.find_cached_response = AsyncMock(return_value=None)
    mock_cache.store_response = AsyncMock(return_value=None)

    mock_ollama_instance = MagicMock()
    mock_ollama_instance.generate_rag_answer = AsyncMock(
        return_value={"answer": "Mocked RAG answer for testing."}
    )

    async def _fake_rag_stream(**_kwargs):
        yield {"response": "Mocked ", "done": False}
        yield {"response": "stream.", "done": True}

    mock_ollama_instance.generate_rag_answer_stream = _fake_rag_stream

    with (
        patch("src.db.interfaces.postgresql.PostgreSQLDatabase.startup") as mock_startup,
        patch("src.db.interfaces.postgresql.PostgreSQLDatabase.get_session") as mock_get_session,
        patch("src.services.opensearch.factory.make_opensearch_client") as mock_os,
        patch("src.services.arxiv.factory.make_arxiv_client") as mock_arxiv,
        patch("src.services.pdf_parser.factory.make_pdf_parser_service") as mock_pdf,
        patch("src.main.make_ollama_client", return_value=mock_ollama_instance),
        patch("src.main.make_llm_registry", side_effect=_dgx_off_registry),
        patch("src.main.make_cache_client", return_value=mock_cache),
        patch("src.main.make_telegram_service", return_value=None),
        patch("src.repositories.paper.PaperRepository.get_by_arxiv_id") as mock_get_by_id,
    ):
        # Mock startup to do nothing
        mock_startup.return_value = None

        # Mock get_session to return a mock session
        mock_session = MagicMock()
        mock_get_session.return_value.__enter__.return_value = mock_session
        mock_get_session.return_value.__exit__.return_value = None

        # Mock repository methods to return None (not found) by default
        mock_get_by_id.return_value = None

        # Set up other mock return values
        mock_os.return_value = AsyncMock()
        mock_arxiv.return_value = AsyncMock()
        mock_pdf.return_value = AsyncMock()

        async with LifespanManager(app) as manager:
            async with AsyncClient(transport=ASGITransport(app=manager.app), base_url="http://test") as client:
                yield client
