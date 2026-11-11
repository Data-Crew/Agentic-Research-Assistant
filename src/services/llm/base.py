"""Shared contract for generation backends.

Every backend exposes the same surface, so routers and LangGraph nodes never
branch on which one they got.
"""

from typing import Any, AsyncIterator, Dict, List, Optional, Protocol, runtime_checkable

import httpx
import ollama
import openai
from src.exceptions import LLMException
from src.services.source_resolver import resolve_pdf_source

#: Failures of the backend itself, as opposed to a model output we cannot parse.
_BACKEND_FAILURES = (LLMException, openai.OpenAIError, ollama.ResponseError, httpx.HTTPError, ConnectionError, TimeoutError)


@runtime_checkable
class LLMClient(Protocol):
    """Surface the app needs from a generation backend.

    Implemented by :class:`src.services.ollama.client.OllamaClient` and
    :class:`src.services.llm.dgx_client.DGXClient`.
    """

    def get_langchain_model(self, model: str, temperature: float = 0.0) -> Any:
        """Return a LangChain chat model bound to this backend."""
        ...

    def get_structured_model(self, model: str, schema: Any, temperature: float = 0.0) -> Any:
        """Return a LangChain chat model that emits ``schema``."""
        ...

    async def health_check(self) -> Dict[str, Any]:
        """Check that the backend is reachable."""
        ...

    async def generate_rag_answer(
        self,
        query: str,
        chunks: List[Dict[str, Any]],
        model: str,
        use_structured_output: bool = False,
    ) -> Dict[str, Any]:
        """Generate a RAG answer from retrieved chunks."""
        ...

    def generate_rag_answer_stream(
        self,
        query: str,
        chunks: List[Dict[str, Any]],
        model: str,
    ) -> AsyncIterator[Dict[str, Any]]:
        """Stream a RAG answer as ``{"response": str, "done": bool}`` chunks."""
        ...


def raise_if_backend_failure(exc: Exception, label: str) -> None:
    """Re-raise a backend failure so a graph node cannot disguise it.

    Nodes fall back to a default when the model returns something unusable. An
    outage is different: a guardrail default reads as "out of scope" and an
    apology reads as an answer, so the caller has to see it as an error.

    :param exc: Exception caught by the node
    :param label: ``backend/model``, for the error message
    :raises LLMException: If ``exc`` is a failure of the backend itself
    """
    if isinstance(exc, _BACKEND_FAILURES):
        raise LLMException(f"Backend {label} failed: {str(exc)[:500]}") from exc


def build_plain_rag_payload(answer_text: str, chunks: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Wrap a plain-text answer in the structured RAG response shape.

    Used by every backend for the non-structured path so ``/ask`` sees the same
    payload regardless of where the answer was generated.

    :param answer_text: Raw answer text from the model
    :param chunks: Retrieved chunks the answer was grounded in
    :returns: Dictionary with answer, sources, confidence and citations
    """
    sources: List[str] = []
    seen: set[str] = set()
    citations: List[str] = []

    for chunk in chunks:
        arxiv_id: Optional[str] = chunk.get("arxiv_id")
        if not arxiv_id:
            continue

        source = resolve_pdf_source(
            arxiv_id,
            pdf_url=chunk.get("pdf_url", ""),
            title=chunk.get("title", ""),
        )
        if source and source not in seen:
            sources.append(source)
            seen.add(source)

        if arxiv_id not in citations:
            citations.append(arxiv_id)

    return {
        "answer": answer_text,
        "sources": sources,
        "confidence": "medium",
        "citations": citations[:5],
    }
