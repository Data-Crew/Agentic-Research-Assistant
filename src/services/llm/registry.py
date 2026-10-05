"""Per-request backend resolution.

One registry instance holds the available backends; ``resolve()`` turns a
request's ``model`` / ``llm_backend`` fields into the client that should serve
it. The DGX client is built lazily, so a deployment without DGX variables never
constructs one.
"""

import logging
from dataclasses import dataclass
from typing import Any, Dict, Optional

from src.config import Settings
from src.exceptions import LLMBackendNotConfiguredError
from src.services.llm.backends import LLMBackend, LLMTarget, resolve_llm_target

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ResolvedLLM:
    """A backend choice plus the client that serves it."""

    target: LLMTarget
    client: Any

    @property
    def backend(self) -> LLMBackend:
        return self.target.backend

    @property
    def model(self) -> str:
        return self.target.model


class LLMClientRegistry:
    """Resolves requests to a generation backend client.

    :param ollama_client: Always-available local Ollama client
    :param settings: Application settings
    :param dgx_client: Pre-built DGX client; built on first use when omitted
    """

    def __init__(self, ollama_client: Any, settings: Settings, dgx_client: Optional[Any] = None):
        self._ollama_client = ollama_client
        self._settings = settings
        self._dgx_client = dgx_client

    @property
    def settings(self) -> Settings:
        return self._settings

    @property
    def default_backend(self) -> LLMBackend:
        """Backend used when a request does not ask for one."""
        return LLMBackend(self._settings.llm_backend)

    def available_backends(self) -> Dict[str, bool]:
        """Which backends this deployment can serve, for health output."""
        return {
            LLMBackend.OLLAMA.value: True,
            LLMBackend.DGX.value: self._settings.dgx.configured,
        }

    def client_for(self, backend: LLMBackend) -> Any:
        """Return the client for a backend.

        :param backend: Resolved backend
        :returns: Client implementing :class:`src.services.llm.base.LLMClient`
        :raises LLMBackendNotConfiguredError: If the DGX is not configured
        """
        if backend is LLMBackend.OLLAMA:
            return self._ollama_client

        if self._dgx_client is None:
            if not self._settings.dgx.configured:
                raise LLMBackendNotConfiguredError(
                    "The DGX backend was requested but is not configured. "
                    "Set DGX__API_URL (and DGX__MODEL / DGX__API_KEY) in the environment."
                )
            # Imported here so the dependency is only touched when DGX is in use.
            from src.services.llm.factory import make_dgx_client

            self._dgx_client = make_dgx_client(self._settings)
            logger.info(f"DGX backend initialized at {self._settings.dgx.api_url}")

        return self._dgx_client

    def resolve(
        self,
        model: Optional[str] = None,
        llm_backend: Optional[str] = None,
    ) -> ResolvedLLM:
        """Resolve one request to a backend and client.

        :param model: Requested model id, optionally ``backend/``-prefixed
        :param llm_backend: Explicitly requested backend name
        :returns: :class:`ResolvedLLM` with the target and its client
        :raises UnknownLLMBackendError: If a requested backend name is not known
        :raises LLMBackendConflictError: If prefix and ``llm_backend`` disagree
        :raises LLMBackendNotConfiguredError: If the DGX is requested but unconfigured
        """
        target = resolve_llm_target(
            settings=self._settings,
            model=model,
            llm_backend=llm_backend,
        )
        return ResolvedLLM(target=target, client=self.client_for(target.backend))
