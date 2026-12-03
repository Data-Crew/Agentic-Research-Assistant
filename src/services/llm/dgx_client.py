import json
import logging
from typing import Any, Dict, List, Optional

import httpx
from src.config import Settings
from src.exceptions import DGXConnectionError, DGXException, DGXTimeoutError
from src.services.llm.base import build_plain_rag_payload

# Prompt building is backend-agnostic; it lives under services/ollama for
# historical reasons and is shared verbatim so both backends see one prompt.
from src.services.ollama.prompts import RAGPromptBuilder, ResponseParser

logger = logging.getLogger(__name__)


class DGXClient:
    """Client for the DGX inference node over its OpenAI-compatible API.

    Mirrors :class:`src.services.ollama.client.OllamaClient` so the routers and
    the LangGraph nodes are backend-agnostic. The endpoint is a ``/v1`` base URL
    with an optional bearer token, which covers both the vLLM stack and the
    legacy Ollama-on-DGX stack -- only the model id differs.
    """

    NO_TEXT_ERROR = (
        "The model finished without writing any text. A reasoning model can spend "
        "all of DGX__MAX_TOKENS on reasoning: raise it or lower DGX__REASONING_EFFORT."
    )

    def __init__(self, settings: Settings):
        """Initialize the DGX client from settings.

        :param settings: Application settings carrying the ``dgx`` section
        :raises DGXException: If no endpoint is configured
        """
        dgx = settings.dgx
        if not dgx.configured:
            raise DGXException("DGX endpoint is not configured; set DGX__API_URL.")

        self.base_url = dgx.api_url.rstrip("/")
        self.api_key = dgx.api_key.strip()
        self.default_model = dgx.model.strip()
        self.max_tokens = dgx.max_tokens
        self.reasoning_effort = dgx.reasoning_effort
        self.num_ctx = dgx.num_ctx
        self.structured_output_method = dgx.structured_output_method
        self.timeout = httpx.Timeout(float(dgx.timeout))
        self.prompt_builder = RAGPromptBuilder()
        self.response_parser = ResponseParser()

    @property
    def headers(self) -> Dict[str, str]:
        """Request headers, with the bearer token when one is configured."""
        headers = {"Content-Type": "application/json"}
        if self.api_key:
            headers["Authorization"] = f"Bearer {self.api_key}"
        return headers

    def get_langchain_model(self, model: str, temperature: float = 0.0):
        """Return a LangChain ChatOpenAI bound to the DGX endpoint.

        Used by the agentic RAG nodes (guardrail, grade, rewrite, generate).

        :param model: Model id served by the DGX
        :param temperature: Sampling temperature
        :returns: Configured ``ChatOpenAI`` instance
        """
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            model=model or self.default_model,
            temperature=temperature,
            base_url=self.base_url,
            # ChatOpenAI requires a non-empty key even for open endpoints.
            api_key=self.api_key or "not-needed",
            timeout=self.timeout.read,
            max_tokens=self.max_tokens,
            max_retries=0,
            reasoning_effort=self.reasoning_effort,
            # See _stream_lines: the proxy drops a request that stays silent.
            streaming=True,
        )

    def get_structured_model(self, model: str, schema: Any, temperature: float = 0.0):
        """Return a LangChain model that emits ``schema``.

        vLLM implements ``json_schema`` through guided decoding, so this needs
        none of the tool-calling server flags that ``function_calling`` would.

        :param model: Model id served by the DGX
        :param schema: Pydantic model describing the expected output
        :param temperature: Sampling temperature
        :returns: Structured-output runnable
        """
        llm = self.get_langchain_model(model=model, temperature=temperature)
        return llm.with_structured_output(schema, method=self.structured_output_method)

    async def health_check(self) -> Dict[str, Any]:
        """Check that the DGX endpoint is reachable and serving models.

        :returns: Dictionary with health status information
        :raises DGXConnectionError: If the endpoint cannot be reached
        :raises DGXTimeoutError: If the endpoint times out
        :raises DGXException: If the endpoint answers with an error
        """
        models = await self.list_models(error_prefix="DGX health check failed")
        return {
            "status": "healthy",
            "message": f"DGX endpoint is serving {len(models)} model(s)",
            "endpoint": self.base_url,
            "models": models,
            "default_model": self.default_model,
        }

    async def list_models(self, error_prefix: str = "Listing DGX models failed") -> List[str]:
        """Return the model ids the endpoint serves (``GET /v1/models``).

        :param error_prefix: Start of the message for unexpected errors
        :returns: Model ids, in the order the endpoint lists them
        :raises DGXConnectionError: If the endpoint cannot be reached
        :raises DGXTimeoutError: If the endpoint times out
        :raises DGXException: If the endpoint answers with an error
        """
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                response = await client.get(f"{self.base_url}/models", headers=self.headers)

                if response.status_code != 200:
                    raise DGXException(
                        f"DGX endpoint {self.base_url} returned status {response.status_code}: "
                        f"{response.text[:200]}"
                    )

                return [entry["id"] for entry in response.json().get("data", []) if entry.get("id")]

        except httpx.ConnectError as e:
            raise DGXConnectionError(f"Cannot connect to DGX endpoint {self.base_url}: {e}")
        except httpx.TimeoutException as e:
            raise DGXTimeoutError(f"DGX endpoint {self.base_url} timed out: {e}")
        except DGXException:
            raise
        except Exception as e:
            raise DGXException(f"{error_prefix}: {e}")

    def _chat_payload(
        self,
        model: str,
        prompt: str,
        stream: bool,
        temperature: float,
        response_format: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Dict[str, Any]:
        """Build an OpenAI-compatible chat/completions body."""
        payload: Dict[str, Any] = {
            "model": model or self.default_model,
            "messages": [{"role": "user", "content": prompt}],
            "stream": stream,
            "temperature": temperature,
            "max_tokens": kwargs.pop("max_tokens", self.max_tokens),
        }
        if response_format:
            payload["response_format"] = response_format
        if self.reasoning_effort:
            payload["reasoning_effort"] = self.reasoning_effort
        if self.num_ctx:
            # Ollama-on-DGX reads the context window from here; vLLM ignores it.
            payload["options"] = {"num_ctx": self.num_ctx}
        payload.update(kwargs)
        return payload

    @staticmethod
    def _usage_metadata(result: Dict[str, Any]) -> Dict[str, Any]:
        """Convert an OpenAI-style ``usage`` block to the Langfuse shape."""
        usage = result.get("usage") or {}
        metadata: Dict[str, Any] = {}

        if "prompt_tokens" in usage:
            metadata["prompt_tokens"] = usage.get("prompt_tokens", 0)
        if "completion_tokens" in usage:
            metadata["completion_tokens"] = usage.get("completion_tokens", 0)
        if metadata:
            metadata["total_tokens"] = usage.get(
                "total_tokens",
                metadata.get("prompt_tokens", 0) + metadata.get("completion_tokens", 0),
            )

        return metadata

    async def generate(
        self,
        model: str,
        prompt: str,
        stream: bool = False,
        temperature: float = 0.7,
        response_format: Optional[Dict[str, Any]] = None,
        **kwargs,
    ) -> Optional[Dict[str, Any]]:
        """Generate text from the DGX.

        The return value is normalised to the Ollama shape (``response`` plus
        ``usage_metadata``) so callers do not branch on the backend.

        :param model: Model id served by the DGX
        :param prompt: Input prompt
        :param stream: Unused; kept for signature parity with Ollama
        :param temperature: Sampling temperature
        :param response_format: Optional OpenAI ``response_format`` block
        :returns: Dictionary with ``response``, ``done`` and ``usage_metadata``
        :raises DGXConnectionError: If the endpoint cannot be reached
        :raises DGXTimeoutError: If the endpoint times out
        :raises DGXException: If generation fails
        """
        payload = self._chat_payload(
            model=model,
            prompt=prompt,
            stream=True,
            temperature=temperature,
            response_format=response_format,
            stream_options={"include_usage": True},
            **kwargs,
        )

        logger.info(f"Sending request to DGX: model={payload['model']}, endpoint={self.base_url}")
        text = ""
        result: Dict[str, Any] = {}
        async for line in self._stream_lines(payload):
            chunk = self._parse_sse_line(line)
            if chunk:
                text += chunk["response"]
            event = self._sse_event(line)
            if isinstance(event, dict) and event.get("usage"):
                result = event

        if not text.strip():
            raise DGXException(self.NO_TEXT_ERROR)

        usage_metadata = self._usage_metadata(result)
        logger.debug(f"Usage metadata: {usage_metadata}")

        return {
            "response": text,
            "model": result.get("model", payload["model"]),
            "done": True,
            "usage_metadata": usage_metadata,
        }

    async def generate_stream(self, model: str, prompt: str, temperature: float = 0.7, **kwargs):
        """Stream text from the DGX, normalised to the Ollama chunk shape.

        :param model: Model id served by the DGX
        :param prompt: Input prompt
        :param temperature: Sampling temperature
        :yields: ``{"response": str, "done": bool}`` chunks
        :raises DGXConnectionError: If the endpoint cannot be reached
        :raises DGXTimeoutError: If the endpoint times out
        :raises DGXException: If streaming fails or the model writes no text
        """
        payload = self._chat_payload(
            model=model,
            prompt=prompt,
            stream=True,
            temperature=temperature,
            **kwargs,
        )

        logger.info(f"Starting DGX streaming generation: model={payload['model']}")
        has_text = False
        async for line in self._stream_lines(payload):
            chunk = self._parse_sse_line(line)
            if chunk is None:
                continue
            has_text = has_text or bool(chunk["response"].strip())
            if chunk["done"]:
                if not has_text:
                    raise DGXException(self.NO_TEXT_ERROR)
                yield chunk
                return
            yield chunk

        if not has_text:
            raise DGXException(self.NO_TEXT_ERROR)
        # Endpoint closed without an explicit [DONE] sentinel.
        yield {"response": "", "done": True}

    async def _stream_lines(self, payload: Dict[str, Any]):
        """POST a streaming chat completion and yield its raw SSE lines.

        Every call streams, even when the caller wants one complete answer: the
        DGX sits behind a proxy that drops a request with no bytes for 120s, and
        a reasoning model can think for longer than that before it writes.

        :param payload: chat/completions body with ``stream`` enabled
        :yields: Lines of the response body
        :raises DGXConnectionError: If the endpoint cannot be reached
        :raises DGXTimeoutError: If the endpoint times out
        :raises DGXException: If the endpoint answers with an error
        """
        try:
            async with httpx.AsyncClient(timeout=self.timeout) as client:
                async with client.stream(
                    "POST",
                    f"{self.base_url}/chat/completions",
                    json=payload,
                    headers=self.headers,
                ) as response:
                    if response.status_code != 200:
                        body = (await response.aread()).decode(errors="replace")
                        raise DGXException(
                            f"DGX generation failed with status {response.status_code}: {body[:500]}"
                        )

                    async for line in response.aiter_lines():
                        yield line

        except httpx.ConnectError as e:
            raise DGXConnectionError(f"Cannot connect to DGX endpoint {self.base_url}: {e}")
        except httpx.TimeoutException as e:
            raise DGXTimeoutError(f"DGX endpoint {self.base_url} timed out: {e}")
        except DGXException:
            raise
        except Exception as e:
            raise DGXException(f"Error in DGX streaming generation: {e}")

    @staticmethod
    def _sse_event(line: str) -> Any:
        """Decode one SSE line: a dict, ``"[DONE]"``, or None if there is no event."""
        if not line or not line.strip():
            return None

        data = line[len("data:"):].strip() if line.startswith("data:") else line.strip()
        if not data or data == "[DONE]":
            return data or None

        try:
            return json.loads(data)
        except json.JSONDecodeError:
            logger.warning(f"Failed to parse DGX streaming chunk: {line[:200]}")
            return None

    @staticmethod
    def _parse_sse_line(line: str) -> Optional[Dict[str, Any]]:
        """Turn one SSE line into an Ollama-shaped chunk.

        :param line: Raw line from the streaming response
        :returns: Chunk dict, or None for keep-alives and unparsable lines
        """
        parsed = DGXClient._sse_event(line)
        if parsed is None:
            return None
        if parsed == "[DONE]":
            return {"response": "", "done": True}

        choices = parsed.get("choices") or []
        if not choices:
            return None

        choice = choices[0]
        text = (choice.get("delta") or {}).get("content") or ""
        finished = choice.get("finish_reason") is not None

        return {"response": text, "done": finished}

    async def generate_rag_answer(
        self,
        query: str,
        chunks: List[Dict[str, Any]],
        model: str = "",
        use_structured_output: bool = False,
    ) -> Dict[str, Any]:
        """Generate a RAG answer from retrieved chunks.

        :param query: User's question
        :param chunks: Retrieved document chunks with metadata
        :param model: Model id served by the DGX
        :param use_structured_output: Ask the endpoint for schema-bound JSON
        :returns: Dictionary with answer, sources, confidence and citations
        :raises DGXException: If generation fails
        """
        try:
            response_format = None
            if use_structured_output:
                prompt_data = self.prompt_builder.create_structured_prompt(query, chunks)
                prompt = prompt_data["prompt"]
                response_format = {
                    "type": "json_schema",
                    "json_schema": {"name": "rag_response", "schema": prompt_data["format"]},
                }
            else:
                prompt = self.prompt_builder.create_rag_prompt(query, chunks)

            response = await self.generate(
                model=model,
                prompt=prompt,
                temperature=0.7,
                top_p=0.9,
                response_format=response_format,
            )

            if not response or "response" not in response:
                raise DGXException("No response generated from DGX")

            answer_text = response["response"]
            logger.debug(f"Raw DGX response: {answer_text[:500]}")

            if use_structured_output:
                return self.response_parser.parse_structured_response(answer_text)

            return build_plain_rag_payload(answer_text, chunks)

        except DGXException:
            raise
        except Exception as e:
            logger.error(f"Error generating DGX RAG answer: {e}")
            raise DGXException(f"Failed to generate RAG answer on DGX: {e}")

    async def generate_rag_answer_stream(
        self,
        query: str,
        chunks: List[Dict[str, Any]],
        model: str = "",
    ):
        """Stream a RAG answer from retrieved chunks.

        :param query: User's question
        :param chunks: Retrieved document chunks with metadata
        :param model: Model id served by the DGX
        :yields: ``{"response": str, "done": bool}`` chunks
        :raises DGXException: If streaming fails
        """
        try:
            prompt = self.prompt_builder.create_rag_prompt(query, chunks)

            async for chunk in self.generate_stream(
                model=model,
                prompt=prompt,
                temperature=0.7,
                top_p=0.9,
            ):
                yield chunk

        except DGXException:
            raise
        except Exception as e:
            logger.error(f"Error generating streaming DGX RAG answer: {e}")
            raise DGXException(f"Failed to generate streaming RAG answer on DGX: {e}")
