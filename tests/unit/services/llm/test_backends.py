"""Unit tests for generation-backend selection. No network, no clients."""

import pytest
from src.config import DGXSettings, Settings
from src.exceptions import (
    LLMBackendConflictError,
    LLMBackendNotConfiguredError,
    UnknownLLMBackendError,
)
from src.services.llm.backends import (
    LLMBackend,
    LLMTarget,
    default_model_for,
    parse_backend,
    resolve_llm_target,
    split_model_prefix,
)

DGX_URL = "https://dgx.example.net/v1"
DGX_MODEL = "Qwen/Qwen3-Coder-Next-FP8"


def ollama_only_settings(**overrides) -> Settings:
    """Settings with no DGX configuration — the current deployment."""
    return Settings(
        ollama_model="llama3.2:1b",
        dgx=DGXSettings(api_url="", api_key="", model=""),
        **overrides,
    )


def dgx_settings(api_url: str = DGX_URL, model: str = DGX_MODEL, **overrides) -> Settings:
    """Settings with the DGX backend configured."""
    return Settings(
        ollama_model="llama3.2:1b",
        dgx=DGXSettings(api_url=api_url, api_key="token-placeholder", model=model),
        **overrides,
    )


class TestDefaultsAreUnchanged:
    """Without DGX variables the app must behave exactly as before."""

    def test_no_fields_resolves_to_local_ollama(self):
        target = resolve_llm_target(settings=ollama_only_settings())

        assert target == LLMTarget(backend=LLMBackend.OLLAMA, model="llama3.2:1b")

    def test_plain_model_stays_on_ollama(self):
        target = resolve_llm_target(settings=ollama_only_settings(), model="llama3.2:3b")

        assert target.backend is LLMBackend.OLLAMA
        assert target.model == "llama3.2:3b"

    def test_explicit_ollama_backend_uses_configured_model(self):
        target = resolve_llm_target(settings=ollama_only_settings(), llm_backend="ollama")

        assert target.backend is LLMBackend.OLLAMA
        assert target.model == "llama3.2:1b"

    def test_dgx_is_rejected_when_unconfigured(self):
        with pytest.raises(LLMBackendNotConfiguredError, match="DGX__API_URL"):
            resolve_llm_target(settings=ollama_only_settings(), llm_backend="dgx")

    def test_dgx_prefix_is_rejected_when_unconfigured(self):
        with pytest.raises(LLMBackendNotConfiguredError):
            resolve_llm_target(settings=ollama_only_settings(), model=f"dgx/{DGX_MODEL}")

    def test_dgx_settings_report_unconfigured(self):
        assert ollama_only_settings().dgx.configured is False


class TestDGXSelection:
    """With DGX variables set, requests can reach that backend."""

    def test_backend_field_selects_dgx_with_its_default_model(self):
        target = resolve_llm_target(settings=dgx_settings(), llm_backend="dgx")

        assert target == LLMTarget(backend=LLMBackend.DGX, model=DGX_MODEL)

    def test_backend_field_with_explicit_model(self):
        target = resolve_llm_target(
            settings=dgx_settings(), model="other/model-v2", llm_backend="dgx"
        )

        assert target.backend is LLMBackend.DGX
        assert target.model == "other/model-v2"

    def test_slash_prefix_selects_dgx_and_keeps_slashes_in_model(self):
        target = resolve_llm_target(settings=dgx_settings(), model=f"dgx/{DGX_MODEL}")

        assert target.backend is LLMBackend.DGX
        assert target.model == DGX_MODEL

    def test_colon_prefix_keeps_colons_in_model(self):
        target = resolve_llm_target(
            settings=dgx_settings(model=""), model="dgx:qwen3-coder-next:latest"
        )

        assert target.backend is LLMBackend.DGX
        assert target.model == "qwen3-coder-next:latest"

    def test_bare_backend_name_uses_configured_model(self):
        target = resolve_llm_target(settings=dgx_settings(), model="dgx")

        assert target == LLMTarget(backend=LLMBackend.DGX, model=DGX_MODEL)

    def test_ollama_prefix_overrides_dgx_default_backend(self):
        settings = dgx_settings(llm_backend="dgx")

        target = resolve_llm_target(settings=settings, model="ollama/llama3.2:1b")

        assert target.backend is LLMBackend.OLLAMA
        assert target.model == "llama3.2:1b"

    def test_env_default_backend_routes_to_dgx(self):
        target = resolve_llm_target(settings=dgx_settings(llm_backend="dgx"))

        assert target == LLMTarget(backend=LLMBackend.DGX, model=DGX_MODEL)

    def test_dgx_without_model_and_without_override_is_an_error(self):
        with pytest.raises(LLMBackendNotConfiguredError, match="DGX__MODEL"):
            resolve_llm_target(settings=dgx_settings(model=""), llm_backend="dgx")

    def test_trailing_slash_is_stripped_from_api_url(self):
        settings = dgx_settings(api_url="https://dgx.example.net/v1/")

        assert settings.dgx.api_url == "https://dgx.example.net/v1"


class TestInvalidSelections:
    def test_unknown_backend_name(self):
        with pytest.raises(UnknownLLMBackendError, match="ollama, dgx"):
            resolve_llm_target(settings=dgx_settings(), llm_backend="vllm")

    def test_unknown_backend_in_prefix_is_treated_as_a_model_id(self):
        # "openai/gpt" has no known backend prefix, so it is just a model id.
        target = resolve_llm_target(settings=ollama_only_settings(), model="openai/gpt")

        assert target.backend is LLMBackend.OLLAMA
        assert target.model == "openai/gpt"

    def test_prefix_conflicting_with_backend_field(self):
        with pytest.raises(LLMBackendConflictError, match="Conflicting backends"):
            resolve_llm_target(
                settings=dgx_settings(), model=f"dgx/{DGX_MODEL}", llm_backend="ollama"
            )

    def test_matching_prefix_and_backend_field_is_fine(self):
        target = resolve_llm_target(
            settings=dgx_settings(), model=f"dgx/{DGX_MODEL}", llm_backend="dgx"
        )

        assert target.backend is LLMBackend.DGX


class TestPrefixParsing:
    @pytest.mark.parametrize(
        "raw,expected_backend,expected_model",
        [
            # Plain ollama ids keep their colon-separated tag
            ("llama3.2:1b", None, "llama3.2:1b"),
            ("llama3.2", None, "llama3.2"),
            # Hugging Face style ids keep their slashes
            ("Qwen/Qwen3-Coder-Next-FP8", None, "Qwen/Qwen3-Coder-Next-FP8"),
            # A backend name only counts as a prefix at a separator boundary
            ("dgxmodel", None, "dgxmodel"),
            ("ollamafied:1b", None, "ollamafied:1b"),
            # Real prefixes
            ("dgx/Qwen/Qwen3-Coder-Next-FP8", LLMBackend.DGX, "Qwen/Qwen3-Coder-Next-FP8"),
            ("dgx:qwen3-coder-next:latest", LLMBackend.DGX, "qwen3-coder-next:latest"),
            ("ollama/llama3.2:1b", LLMBackend.OLLAMA, "llama3.2:1b"),
            ("DGX/Model", LLMBackend.DGX, "Model"),
            ("dgx", LLMBackend.DGX, None),
            ("ollama", LLMBackend.OLLAMA, None),
            # Prefix with nothing after the separator falls back to the default
            ("dgx/", LLMBackend.DGX, None),
            # Blank input
            ("", None, None),
            ("   ", None, None),
            (None, None, None),
        ],
    )
    def test_split_model_prefix(self, raw, expected_backend, expected_model):
        assert split_model_prefix(raw) == (expected_backend, expected_model)


class TestHelpers:
    def test_parse_backend_is_case_insensitive(self):
        assert parse_backend("DGX") is LLMBackend.DGX
        assert parse_backend(" ollama ") is LLMBackend.OLLAMA

    def test_parse_backend_rejects_unknown(self):
        with pytest.raises(UnknownLLMBackendError):
            parse_backend("bedrock")

    def test_default_model_for_each_backend(self):
        settings = dgx_settings()

        assert default_model_for(LLMBackend.OLLAMA, settings) == "llama3.2:1b"
        assert default_model_for(LLMBackend.DGX, settings) == DGX_MODEL

    def test_target_label(self):
        target = LLMTarget(backend=LLMBackend.DGX, model=DGX_MODEL)

        assert target.label == f"dgx/{DGX_MODEL}"
