"""GET /api/v1/models: backends and the models each one lists. Services mocked."""

import asyncio
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from src import dependencies
from src.config import DGXSettings, Settings
from src.exceptions import DGXException
from src.main import app


def _settings(dgx_url: str = "") -> Settings:
    return Settings(
        ollama_model="llama3.2:1b",
        llm_backend="ollama",
        dgx=DGXSettings(api_url=dgx_url, api_key="", model="deepseek-v4.1-flash" if dgx_url else ""),
    )


@pytest.fixture
def call():
    def _call(settings, ollama_models=None, ollama_error=None, dgx_client=None):
        ollama = MagicMock()
        ollama.list_models = AsyncMock(return_value=ollama_models or [], side_effect=ollama_error)
        registry = MagicMock()
        registry.client_for.return_value = dgx_client
        app.dependency_overrides.update(
            {
                dependencies.get_settings: lambda: settings,
                dependencies.get_ollama_client: lambda: ollama,
                dependencies.get_llm_registry: lambda: registry,
            }
        )
        try:
            return TestClient(app).get("/api/v1/models")
        finally:
            app.dependency_overrides.clear()

    return _call


def test_ollama_only_lists_ollama(call):
    response = call(_settings(), ollama_models=[{"name": "llama3.2:1b"}, {"name": "llama3.2:3b"}])

    assert response.status_code == 200
    assert response.json() == {
        "default_backend": "ollama",
        "backends": [
            {
                "backend": "ollama",
                "default_model": "llama3.2:1b",
                "models": ["llama3.2:1b", "llama3.2:3b"],
                "error": None,
            }
        ],
    }


def test_dgx_listed_when_configured(call):
    dgx = MagicMock()
    dgx.list_models = AsyncMock(return_value=["deepseek-v4.1-flash", "qwen3.8-flash-next"])

    response = call(_settings("https://dgx.example.net/v1"), ollama_models=[{"name": "llama3.2:1b"}], dgx_client=dgx)

    backends = {b["backend"]: b for b in response.json()["backends"]}
    assert backends["dgx"] == {
        "backend": "dgx",
        "default_model": "deepseek-v4.1-flash",
        "models": ["deepseek-v4.1-flash", "qwen3.8-flash-next"],
        "error": None,
    }


def test_a_failing_backend_still_appears_with_its_error(call):
    dgx = MagicMock()
    dgx.list_models = AsyncMock(side_effect=DGXException("DGX endpoint returned status 530"))

    response = call(_settings("https://dgx.example.net/v1"), ollama_error=RuntimeError("Ollama down"), dgx_client=dgx)

    assert response.status_code == 200
    backends = {b["backend"]: b for b in response.json()["backends"]}
    assert backends["ollama"]["models"] == [] and "Ollama down" in backends["ollama"]["error"]
    assert backends["dgx"]["models"] == [] and "530" in backends["dgx"]["error"]
    assert backends["dgx"]["default_model"] == "deepseek-v4.1-flash"


def test_a_stalled_backend_does_not_hide_the_others(call, monkeypatch):
    monkeypatch.setattr("src.routers.models.LIST_TIMEOUT_SECONDS", 0.05)

    async def stall():
        await asyncio.sleep(5)

    dgx = MagicMock()
    dgx.list_models = stall

    response = call(_settings("https://dgx.example.net/v1"), ollama_models=[{"name": "llama3.2:1b"}], dgx_client=dgx)

    assert response.status_code == 200
    backends = {b["backend"]: b for b in response.json()["backends"]}
    assert backends["ollama"]["models"] == ["llama3.2:1b"]
    assert backends["dgx"]["models"] == []
    assert "did not list its models within" in backends["dgx"]["error"]
