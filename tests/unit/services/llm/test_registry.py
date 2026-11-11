"""Unit tests for the backend registry. No network: the DGX is never called."""

from unittest.mock import Mock

import pytest
from src.exceptions import LLMBackendNotConfiguredError
from src.services.llm.backends import LLMBackend
from src.services.llm.dgx_client import DGXClient
from src.services.llm.registry import LLMClientRegistry

from .test_backends import DGX_MODEL, dgx_settings, ollama_only_settings


@pytest.fixture
def ollama_client():
    return Mock(name="ollama_client")


class TestOllamaOnlyDeployment:
    def test_resolve_returns_the_ollama_client(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=ollama_only_settings())

        resolved = registry.resolve()

        assert resolved.backend is LLMBackend.OLLAMA
        assert resolved.model == "llama3.2:1b"
        assert resolved.client is ollama_client

    def test_default_backend_is_ollama(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=ollama_only_settings())

        assert registry.default_backend is LLMBackend.OLLAMA

    def test_available_backends_reports_dgx_off(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=ollama_only_settings())

        assert registry.available_backends() == {"ollama": True, "dgx": False}

    def test_requesting_dgx_raises_before_any_client_is_built(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=ollama_only_settings())

        with pytest.raises(LLMBackendNotConfiguredError):
            registry.resolve(llm_backend="dgx")

    def test_client_for_dgx_raises_when_unconfigured(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=ollama_only_settings())

        with pytest.raises(LLMBackendNotConfiguredError):
            registry.client_for(LLMBackend.DGX)


class TestDGXDeployment:
    def test_resolve_builds_a_dgx_client_lazily(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=dgx_settings())

        resolved = registry.resolve(llm_backend="dgx")

        assert resolved.backend is LLMBackend.DGX
        assert resolved.model == DGX_MODEL
        assert isinstance(resolved.client, DGXClient)

    def test_dgx_client_is_reused_across_requests(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=dgx_settings())

        first = registry.resolve(llm_backend="dgx").client
        second = registry.resolve(model=f"dgx/{DGX_MODEL}").client

        assert first is second

    def test_ollama_requests_still_get_the_ollama_client(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=dgx_settings())

        resolved = registry.resolve(model="ollama/llama3.2:1b")

        assert resolved.client is ollama_client

    def test_available_backends_reports_dgx_on(self, ollama_client):
        registry = LLMClientRegistry(ollama_client=ollama_client, settings=dgx_settings())

        assert registry.available_backends() == {"ollama": True, "dgx": True}

    def test_injected_dgx_client_is_used_as_is(self, ollama_client):
        injected = Mock(name="injected_dgx")
        registry = LLMClientRegistry(
            ollama_client=ollama_client, settings=dgx_settings(), dgx_client=injected
        )

        assert registry.resolve(llm_backend="dgx").client is injected
