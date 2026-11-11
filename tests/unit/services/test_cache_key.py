"""The exact-match cache key follows the LLM target the request resolves to.

Keying on the raw ``llm_backend`` / ``model`` fields let an answer cached under
one ``LLM_BACKEND`` default be served after the default changed.
"""

from unittest.mock import MagicMock

from src.config import DGXSettings, RedisSettings, Settings
from src.schemas.api.ask import AskRequest
from src.services.cache.client import CacheClient

DGX = DGXSettings(api_url="https://dgx.example.net/v1", api_key="token-placeholder", model="Qwen/Qwen3-Coder-Next-FP8")


def _settings(llm_backend: str = "ollama") -> Settings:
    return Settings(ollama_model="llama3.2:1b", dgx=DGX, llm_backend=llm_backend)


def _client(app_settings=None) -> CacheClient:
    return CacheClient(MagicMock(), RedisSettings(), app_settings=app_settings)


def test_default_backend_change_changes_the_key():
    request = AskRequest(query="What is IPU?")

    on_ollama = _client(_settings("ollama"))._generate_cache_key(request)
    on_dgx = _client(_settings("dgx"))._generate_cache_key(request)

    assert on_ollama != on_dgx


def test_explicit_and_implicit_request_for_the_same_target_share_a_key():
    """No llm_backend under an ollama default == llm_backend=ollama + default model."""
    client = _client(_settings("ollama"))

    implicit = client._generate_cache_key(AskRequest(query="What is IPU?"))
    explicit = client._generate_cache_key(AskRequest(query="What is IPU?", llm_backend="ollama"))

    assert implicit == explicit


def test_different_models_on_the_same_backend_get_different_keys():
    client = _client(_settings("ollama"))

    small = client._generate_cache_key(AskRequest(query="q", model="llama3.2:1b"))
    large = client._generate_cache_key(AskRequest(query="q", model="llama3.2:3b"))

    assert small != large


def test_unresolvable_request_still_gets_a_deterministic_key():
    """A conflicting prefix fails later in the router; the key must not raise."""
    client = _client(_settings("ollama"))
    request = AskRequest(query="q", model="dgx/some-model", llm_backend="ollama")

    assert client._generate_cache_key(request) == client._generate_cache_key(request)


def test_without_app_settings_the_key_falls_back_to_raw_fields():
    client = _client(None)

    assert client._generate_cache_key(AskRequest(query="q")) == client._generate_cache_key(AskRequest(query="q"))
    assert client._generate_cache_key(AskRequest(query="q", llm_backend="dgx")) != client._generate_cache_key(
        AskRequest(query="q", llm_backend="ollama")
    )
