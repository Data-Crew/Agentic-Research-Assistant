"""Tracing must never replace an error raised by the code it wraps.

These context managers deliberately swallow Langfuse's own failures so a broken
tracer cannot take the API down. They used to swallow the caller's exceptions
too: the `except` around the `yield` caught whatever was thrown in at the yield
point and yielded a second time, which Python reports as "generator didn't stop
after throw()". A clear 502 from a backend arrived as a bare 500.
"""

from unittest.mock import MagicMock, Mock

import pytest
from src.config import LangfuseSettings, Settings
from src.services.langfuse.client import LangfuseTracer
from src.services.langfuse.tracer import RAGTracer


class Boom(Exception):
    """Stand-in for a backend error raised inside a traced block."""


@pytest.fixture
def tracer() -> LangfuseTracer:
    """Tracer with an active, well-behaved Langfuse client."""
    settings = Settings(
        langfuse=LangfuseSettings(enabled=True, public_key="pk-test", secret_key="sk-test")
    )
    t = LangfuseTracer.__new__(LangfuseTracer)
    t.settings = settings.langfuse
    t.client = MagicMock()
    return t


class TestCallerErrorsPropagate:
    def test_trace_rag_request(self, tracer):
        with pytest.raises(Boom):
            with tracer.trace_rag_request(query="q", user_id="u"):
                raise Boom("backend refused")

    def test_start_generation(self, tracer):
        with pytest.raises(Boom):
            with tracer.start_generation(name="gen", model="m", input_data="p"):
                raise Boom("backend refused")

    def test_start_span(self, tracer):
        with pytest.raises(Boom):
            with tracer.start_span(name="span"):
                raise Boom("backend refused")

    def test_through_the_ragtracer_wrapper(self, tracer):
        """The shape /ask actually uses."""
        rag_tracer = RAGTracer(tracer)

        with pytest.raises(Boom):
            with rag_tracer.trace_request("api_user", "q"):
                raise Boom("backend refused")


class TestLangfuseFailuresAreStillSwallowed:
    """A broken tracer must not break the request."""

    def test_span_creation_failure_yields_none(self, tracer):
        tracer.client.start_as_current_span = Mock(side_effect=RuntimeError("langfuse down"))

        with tracer.trace_rag_request(query="q") as span:
            assert span is None

    def test_generation_creation_failure_yields_none(self, tracer):
        tracer.client.start_as_current_generation = Mock(side_effect=RuntimeError("langfuse down"))

        with tracer.start_generation(name="g", model="m", input_data="p") as gen:
            assert gen is None

    def test_disabled_tracer_yields_none(self):
        t = LangfuseTracer.__new__(LangfuseTracer)
        t.settings = Settings().langfuse
        t.client = None

        with t.trace_rag_request(query="q") as span:
            assert span is None


class TestCallbackHandler:
    """Pending #7: the v3 handler rejected the trace_name/user_id/... keywords."""

    def test_builds_a_v3_handler(self, tracer):
        from langfuse.langchain import CallbackHandler

        handler = tracer.get_callback_handler()

        assert isinstance(handler, CallbackHandler)

    def test_disabled_tracer_has_no_handler(self, tracer):
        tracer.client = None

        assert tracer.get_callback_handler() is None
