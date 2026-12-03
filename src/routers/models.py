"""List the models each generation backend serves (``GET /api/v1/models``).

Read-only: it asks Ollama (``/api/tags``) and, when configured, the DGX
(``/v1/models``) what they serve right now, so a client such as the Gradio demo
can offer a model picker that follows the endpoints instead of a fixed list.
"""

import asyncio
import logging
from typing import Awaitable, Callable, List

from fastapi import APIRouter

from ..dependencies import LLMRegistryDep, OllamaDep, SettingsDep
from ..schemas.api.models import BackendModels, ModelsResponse
from ..services.llm.backends import LLMBackend

logger = logging.getLogger(__name__)

router = APIRouter()

#: Per-backend budget. The clients' own timeouts are for generation
#: (OLLAMA_TIMEOUT / DGX__TIMEOUT, 300 s by default); a listing that slow would
#: make callers give up on every backend, not only the stalled one.
LIST_TIMEOUT_SECONDS = 5.0


async def _fill(entry: BackendModels, list_ids: Callable[[], Awaitable[List[str]]]) -> None:
    """Put the backend's model ids in ``entry``, or the reason they are missing."""
    try:
        entry.models = await asyncio.wait_for(list_ids(), timeout=LIST_TIMEOUT_SECONDS)
    except asyncio.TimeoutError:
        entry.error = f"{entry.backend} did not list its models within {LIST_TIMEOUT_SECONDS:g} s"
    except Exception as e:
        entry.error = str(e) or type(e).__name__
    if entry.error:
        logger.info("Listing %s models failed: %s", entry.backend, entry.error)


@router.get("/models", response_model=ModelsResponse, tags=["Models"])
async def list_models(settings: SettingsDep, ollama_client: OllamaDep, llm_registry: LLMRegistryDep) -> ModelsResponse:
    """Models per configured backend.

    A backend that cannot be listed still appears, with an empty ``models`` and
    the reason in ``error``: its default model may still work, and the caller
    decides what to show. Backends are listed concurrently, each within
    ``LIST_TIMEOUT_SECONDS``, so one stalled backend cannot hide the others.
    """

    async def ollama_ids() -> List[str]:
        return [m["name"] for m in await ollama_client.list_models() if m.get("name")]

    async def dgx_ids() -> List[str]:
        return await llm_registry.client_for(LLMBackend.DGX).list_models()

    backends = [BackendModels(backend=LLMBackend.OLLAMA.value, default_model=settings.ollama_model or None)]
    listers = [ollama_ids]
    if settings.dgx.configured:
        backends.append(BackendModels(backend=LLMBackend.DGX.value, default_model=settings.dgx.model.strip() or None))
        listers.append(dgx_ids)

    await asyncio.gather(*(_fill(entry, lister) for entry, lister in zip(backends, listers)))
    return ModelsResponse(default_backend=settings.llm_backend, backends=backends)
