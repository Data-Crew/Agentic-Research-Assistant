from typing import Any, Optional

from src.config import Settings, get_settings
from src.services.llm.dgx_client import DGXClient
from src.services.llm.registry import LLMClientRegistry


def make_dgx_client(settings: Optional[Settings] = None) -> DGXClient:
    """
    Create a DGX client instance.

    Not memoized: Settings carries a dict field and so is unhashable, and the
    registry already holds the one instance the app uses.

    Args:
        settings: Application settings (loaded from the environment if omitted)

    Returns:
        DGXClient: Configured DGX client

    Raises:
        DGXException: If no DGX endpoint is configured
    """
    return DGXClient(settings or get_settings())


def make_llm_registry(ollama_client: Any, settings: Optional[Settings] = None) -> LLMClientRegistry:
    """
    Create the backend registry used to route generation requests.

    The DGX client is created lazily on first use, so deployments without DGX
    variables never build one.

    Args:
        ollama_client: The local Ollama client
        settings: Application settings (loaded from the environment if omitted)

    Returns:
        LLMClientRegistry: Registry resolving requests to a backend client
    """
    return LLMClientRegistry(ollama_client=ollama_client, settings=settings or get_settings())
