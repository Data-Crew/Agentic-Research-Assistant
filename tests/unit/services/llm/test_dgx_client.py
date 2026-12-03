"""Unit tests for the DGX client's request/response shaping. No network."""

import json

import httpx
import pytest
from pydantic import BaseModel
from src.config import DGXSettings, Settings
from src.exceptions import DGXException
from src.services.llm.dgx_client import DGXClient

from .test_backends import DGX_MODEL, dgx_settings, ollama_only_settings


class DGXProbe(BaseModel):
    """Minimal schema for the structured-output binding test."""

    score: int


@pytest.fixture
def client() -> DGXClient:
    return DGXClient(dgx_settings())


class TestConstruction:
    def test_requires_an_endpoint(self):
        with pytest.raises(DGXException, match="DGX__API_URL"):
            DGXClient(ollama_only_settings())

    def test_normalises_the_base_url(self):
        settings = Settings(dgx=DGXSettings(api_url="https://dgx.example.net/v1///", model=DGX_MODEL))

        assert DGXClient(settings).base_url == "https://dgx.example.net/v1"

    def test_headers_carry_the_bearer_token(self, client):
        assert client.headers["Authorization"] == "Bearer token-placeholder"
        assert client.headers["Content-Type"] == "application/json"

    def test_headers_omit_authorization_for_an_open_endpoint(self):
        settings = Settings(dgx=DGXSettings(api_url="https://dgx.example.net/v1", api_key=""))

        assert "Authorization" not in DGXClient(settings).headers


class TestChatPayload:
    def test_uses_openai_chat_shape(self, client):
        payload = client._chat_payload(
            model=DGX_MODEL, prompt="hello", stream=False, temperature=0.3
        )

        assert payload["model"] == DGX_MODEL
        assert payload["messages"] == [{"role": "user", "content": "hello"}]
        assert payload["temperature"] == 0.3
        assert payload["stream"] is False
        assert payload["max_tokens"] == client.max_tokens

    def test_falls_back_to_the_configured_model(self, client):
        payload = client._chat_payload(model="", prompt="hi", stream=False, temperature=0.0)

        assert payload["model"] == DGX_MODEL

    def test_response_format_is_only_sent_when_asked(self, client):
        plain = client._chat_payload(model="m", prompt="p", stream=False, temperature=0.0)
        structured = client._chat_payload(
            model="m",
            prompt="p",
            stream=False,
            temperature=0.0,
            response_format={"type": "json_schema"},
        )

        assert "response_format" not in plain
        assert structured["response_format"] == {"type": "json_schema"}

    def test_num_ctx_is_omitted_when_unset(self, client):
        payload = client._chat_payload(model="m", prompt="p", stream=False, temperature=0.0)

        assert "options" not in payload

    def test_blank_num_ctx_env_value_is_treated_as_unset(self):
        """`DGX__NUM_CTX=` in a .env must not fail settings validation."""
        settings = Settings(dgx=DGXSettings(api_url="https://dgx.example.net/v1", num_ctx=""))

        assert settings.dgx.num_ctx is None
        assert "options" not in DGXClient(settings)._chat_payload(
            model="m", prompt="p", stream=False, temperature=0.0
        )

    def test_num_ctx_is_sent_as_an_options_block(self):
        """The Ollama-on-DGX stack reads the context window from options.num_ctx."""
        settings = Settings(
            dgx=DGXSettings(api_url="https://dgx.example.net/v1", model="m", num_ctx=8192)
        )
        payload = DGXClient(settings)._chat_payload(
            model="m", prompt="p", stream=False, temperature=0.0
        )

        assert payload["options"] == {"num_ctx": 8192}

    def test_extra_kwargs_pass_through(self, client):
        payload = client._chat_payload(
            model="m", prompt="p", stream=False, temperature=0.0, top_p=0.9
        )

        assert payload["top_p"] == 0.9


class TestUsageMetadata:
    def test_maps_openai_usage_to_langfuse_fields(self, client):
        usage = client._usage_metadata(
            {"usage": {"prompt_tokens": 12, "completion_tokens": 30, "total_tokens": 42}}
        )

        assert usage == {"prompt_tokens": 12, "completion_tokens": 30, "total_tokens": 42}

    def test_computes_total_when_absent(self, client):
        usage = client._usage_metadata({"usage": {"prompt_tokens": 5, "completion_tokens": 7}})

        assert usage["total_tokens"] == 12

    def test_empty_when_the_endpoint_reports_nothing(self, client):
        assert client._usage_metadata({}) == {}


class TestStreamParsing:
    """SSE deltas are normalised to the Ollama chunk shape the routers expect."""

    def test_content_delta(self, client):
        line = 'data: {"choices":[{"delta":{"content":"Hello"},"finish_reason":null}]}'

        assert client._parse_sse_line(line) == {"response": "Hello", "done": False}

    def test_finish_reason_marks_the_last_chunk(self, client):
        line = 'data: {"choices":[{"delta":{},"finish_reason":"stop"}]}'

        assert client._parse_sse_line(line) == {"response": "", "done": True}

    def test_done_sentinel(self, client):
        assert client._parse_sse_line("data: [DONE]") == {"response": "", "done": True}

    @pytest.mark.parametrize("line", ["", "   ", "data: ", ": keep-alive"])
    def test_keepalives_and_blanks_are_skipped(self, client, line):
        assert client._parse_sse_line(line) is None

    def test_unparsable_json_is_skipped(self, client):
        assert client._parse_sse_line("data: {not json") is None

    def test_chunk_without_choices_is_skipped(self, client):
        assert client._parse_sse_line('data: {"choices":[]}') is None

    def test_line_without_the_data_prefix_is_still_parsed(self, client):
        line = '{"choices":[{"delta":{"content":"x"},"finish_reason":null}]}'

        assert client._parse_sse_line(line) == {"response": "x", "done": False}


class TestLangChainBinding:
    def test_chat_model_points_at_the_dgx(self, client):
        llm = client.get_langchain_model(model=DGX_MODEL, temperature=0.2)

        assert str(llm.openai_api_base) == "https://dgx.example.net/v1"
        assert llm.model_name == DGX_MODEL
        assert llm.temperature == 0.2

    def test_structured_model_uses_the_configured_method(self, client):
        # json_schema is the default: vLLM supports it without tool-call flags.
        assert client.structured_output_method == "json_schema"
        assert client.get_structured_model(model=DGX_MODEL, schema=DGXProbe) is not None


def sse(delta=None, finish=None, **extra):
    """One SSE line of a chat completion stream."""
    choices = [{"delta": delta or {}, "finish_reason": finish}]
    return "data: " + json.dumps({"choices": choices, **extra})


def stream_of(client, lines):
    """Replace the network with a fixed list of SSE lines."""

    async def fake(payload):
        client.sent = payload
        for line in lines:
            yield line

    client._stream_lines = fake


REASONING_ONLY = [sse({"reasoning": "thinking..."}), sse({"reasoning": "more"}, finish="length"), "data: [DONE]"]


class TestReasoningModels:
    """The proxy drops silent requests, and reasoning can use the whole budget."""

    async def test_generate_streams_and_collects_the_text(self, client):
        stream_of(
            client,
            [
                sse({"reasoning": "thinking..."}),
                sse({"content": "Hello "}),
                sse({"content": "world"}, finish="stop"),
                'data: {"choices": [], "model": "m", "usage": {"prompt_tokens": 1, "completion_tokens": 2}}',
                "data: [DONE]",
            ],
        )

        out = await client.generate(model="m", prompt="p")

        assert client.sent["stream"] is True
        assert out["response"] == "Hello world"
        assert out["usage_metadata"]["total_tokens"] == 3

    async def test_generate_rejects_a_reasoning_only_response(self, client):
        stream_of(client, REASONING_ONLY)

        with pytest.raises(DGXException, match="without writing any text"):
            await client.generate(model="m", prompt="p")

    async def test_stream_rejects_a_reasoning_only_response(self, client):
        stream_of(client, REASONING_ONLY)

        with pytest.raises(DGXException, match="without writing any text"):
            async for _ in client.generate_stream(model="m", prompt="p"):
                pass

    async def test_stream_still_yields_text(self, client):
        stream_of(client, [sse({"reasoning": "r"}), sse({"content": "ok"}), sse({}, finish="stop")])

        chunks = [c async for c in client.generate_stream(model="m", prompt="p")]

        assert "".join(c["response"] for c in chunks) == "ok"
        assert chunks[-1]["done"] is True

    def test_reasoning_effort_reaches_both_paths(self):
        settings = Settings(dgx=DGXSettings(api_url="https://dgx.example.net/v1", model="m", reasoning_effort="low"))
        client = DGXClient(settings)

        payload = client._chat_payload(model="m", prompt="p", stream=True, temperature=0.0)
        llm = client.get_langchain_model(model="m")

        assert payload["reasoning_effort"] == "low"
        assert llm.reasoning_effort == "low"
        assert llm.streaming is True

    def test_blank_reasoning_effort_is_not_sent(self):
        settings = Settings(dgx=DGXSettings(api_url="https://dgx.example.net/v1", model="m", reasoning_effort=""))

        payload = DGXClient(settings)._chat_payload(model="m", prompt="p", stream=True, temperature=0.0)

        assert "reasoning_effort" not in payload


class TestListModels:
    """``GET /v1/models`` through an in-process transport: no network."""

    @staticmethod
    def _serve(monkeypatch, handler):
        real_client = httpx.AsyncClient

        def fake_client(*args, **kwargs):
            kwargs["transport"] = httpx.MockTransport(handler)
            return real_client(*args, **kwargs)

        monkeypatch.setattr("src.services.llm.dgx_client.httpx.AsyncClient", fake_client)

    async def test_returns_the_ids_the_endpoint_lists(self, client, monkeypatch):
        seen = {}

        def handler(request):
            seen["url"] = str(request.url)
            seen["auth"] = request.headers.get("Authorization")
            return httpx.Response(200, json={"data": [{"id": "deepseek-v4.1-flash"}, {"id": "qwen3.8-flash-next"}, {}]})

        self._serve(monkeypatch, handler)

        assert await client.list_models() == ["deepseek-v4.1-flash", "qwen3.8-flash-next"]
        assert seen["url"] == "https://dgx.example.net/v1/models"
        assert seen["auth"] == "Bearer token-placeholder"

    async def test_an_error_status_raises_with_the_status(self, client, monkeypatch):
        self._serve(monkeypatch, lambda request: httpx.Response(530, text="error code: 1033"))

        with pytest.raises(DGXException, match="530"):
            await client.list_models()

    async def test_health_check_reports_the_listed_models(self, client, monkeypatch):
        self._serve(monkeypatch, lambda request: httpx.Response(200, json={"data": [{"id": DGX_MODEL}]}))

        health = await client.health_check()

        assert health["status"] == "healthy"
        assert health["models"] == [DGX_MODEL]
