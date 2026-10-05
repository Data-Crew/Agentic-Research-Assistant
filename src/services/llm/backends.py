"""Backend selection for generation requests.

Pure logic: no network, no clients. Turns the request's ``model`` /
``llm_backend`` fields into a concrete ``(backend, model id)`` pair, so the
routers, the Telegram bot and the LangGraph nodes all pick a backend the same
way.
"""

import logging
import re
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from src.config import Settings
from src.exceptions import (
    LLMBackendConflictError,
    LLMBackendNotConfiguredError,
    UnknownLLMBackendError,
)

logger = logging.getLogger(__name__)


class LLMBackend(str, Enum):
    """Generation backends the API can route to."""

    OLLAMA = "ollama"
    DGX = "dgx"


#: ``dgx/Qwen/Qwen3-Coder-Next-FP8`` or ``ollama:llama3.2:1b``.
#:
#: Only the leading token is matched, and only when it is a backend name, so
#: plain model ids keep working: ``llama3.2:1b`` is not read as a prefix
#: (``llama3.2`` is no backend) and neither is ``Qwen/Qwen3-Coder-Next-FP8``.
_PREFIX_RE = re.compile(
    r"^(?P<backend>ollama|dgx)(?:[:/](?P<model>.*))?$",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class LLMTarget:
    """A resolved generation target."""

    backend: LLMBackend
    model: str

    @property
    def label(self) -> str:
        """``backend/model``, for logs, traces and cache keys."""
        return f"{self.backend.value}/{self.model}"


def parse_backend(value: str) -> LLMBackend:
    """Parse a backend name.

    :param value: Backend name, case-insensitive (``ollama`` or ``dgx``)
    :returns: The matching :class:`LLMBackend`
    :raises UnknownLLMBackendError: If the name is not a known backend
    """
    try:
        return LLMBackend(value.strip().lower())
    except ValueError:
        known = ", ".join(b.value for b in LLMBackend)
        raise UnknownLLMBackendError(f"Unknown LLM backend {value!r}. Known backends: {known}")


def split_model_prefix(model: Optional[str]) -> tuple[Optional[LLMBackend], Optional[str]]:
    """Split an optional ``backend/model`` string.

    :param model: Raw model field, which may carry a backend prefix
    :returns: ``(backend, model)``, either of which may be None when absent
    """
    if not model or not model.strip():
        return None, None

    raw = model.strip()
    match = _PREFIX_RE.match(raw)
    if not match:
        return None, raw

    backend = parse_backend(match.group("backend"))
    remainder = (match.group("model") or "").strip()
    return backend, remainder or None


def default_model_for(backend: LLMBackend, settings: Settings) -> str:
    """Return the configured default model id for a backend.

    :param backend: Resolved backend
    :param settings: Application settings
    :returns: Model id to send to that backend
    :raises LLMBackendNotConfiguredError: If the backend has no model configured
    """
    if backend is LLMBackend.OLLAMA:
        return settings.ollama_model

    if not settings.dgx.model.strip():
        raise LLMBackendNotConfiguredError(
            "The DGX backend has no default model. Set DGX__MODEL in the environment "
            "(e.g. DGX__MODEL=Qwen/Qwen3-Coder-Next-FP8) or pass an explicit "
            'model, e.g. {"model": "dgx/Qwen/Qwen3-Coder-Next-FP8"}.'
        )
    return settings.dgx.model.strip()


def resolve_llm_target(
    settings: Settings,
    model: Optional[str] = None,
    llm_backend: Optional[str] = None,
) -> LLMTarget:
    """Resolve the backend and model id for one generation request.

    Precedence, most explicit first:

    1. a backend prefix on ``model`` (``dgx/<model>``, ``ollama/<model>``)
    2. the ``llm_backend`` request field
    3. ``settings.llm_backend`` (``LLM_BACKEND``, default ``ollama``)

    Without any DGX configuration this always resolves to Ollama, which keeps
    the existing deployment behaviour unchanged.

    :param settings: Application settings
    :param model: Requested model id, optionally backend-prefixed
    :param llm_backend: Explicitly requested backend name
    :returns: Resolved :class:`LLMTarget`
    :raises UnknownLLMBackendError: If a requested backend name is not known
    :raises LLMBackendConflictError: If the prefix and ``llm_backend`` disagree
    :raises LLMBackendNotConfiguredError: If the DGX is requested but not configured
    """
    prefix_backend, bare_model = split_model_prefix(model)
    field_backend = parse_backend(llm_backend) if llm_backend else None

    if prefix_backend and field_backend and prefix_backend is not field_backend:
        raise LLMBackendConflictError(
            f"Conflicting backends: model prefix asks for {prefix_backend.value!r} "
            f"but llm_backend is {field_backend.value!r}. Drop one of the two."
        )

    backend = prefix_backend or field_backend or parse_backend(settings.llm_backend)

    if backend is LLMBackend.DGX and not settings.dgx.configured:
        raise LLMBackendNotConfiguredError(
            "The DGX backend was requested but is not configured. Set DGX__API_URL "
            "(and DGX__MODEL / DGX__API_KEY) in the environment, or omit llm_backend "
            "to use the local Ollama host. See docs/development/dgx-backend.md."
        )

    resolved_model = bare_model or default_model_for(backend, settings)
    target = LLMTarget(backend=backend, model=resolved_model)
    logger.debug(f"Resolved LLM target: {target.label} (model={model!r}, llm_backend={llm_backend!r})")
    return target
