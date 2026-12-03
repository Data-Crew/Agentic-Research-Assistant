"""List the models each generation backend serves (``GET /api/v1/models``).

Read-only: it asks Ollama (``/api/tags``) and, when configured, the DGX
(``/v1/models``) what they serve right now, so a client such as the Gradio demo
can offer a model picker that follows the endpoints instead of a fixed list.
"""

import logging

from fastapi import APIRouter

from ..dependencies import LLMRegistryDep, OllamaDep, SettingsDep
from ..schemas.api.models import BackendModels, ModelsResponse
from ..services.llm.backends import LLMBackend

logger = logging.getLogger(__name__)

router = APIRouter()


@router.get("/models", response_model=ModelsResponse, tags=["Models"])
async def list_models(settings: SettingsDep, ollama_client: OllamaDep, llm_registry: LLMRegistryDep) -> ModelsResponse:
    """Models per configured backend.

    A backend that cannot be listed still appears, with an empty ``models`` and
    the reason in ``error``: its default model may still work, and the caller
    decides what to show.
    """
    backends = []

    ollama = BackendModels(backend=LLMBackend.OLLAMA.value, default_model=settings.ollama_model or None)
    try:
        ollama.models = [m["name"] for m in await ollama_client.list_models() if m.get("name")]
    except Exception as e:
        logger.info("Listing Ollama models failed: %s", e)
        ollama.error = str(e)
    backends.append(ollama)

    if settings.dgx.configured:
        dgx = BackendModels(backend=LLMBackend.DGX.value, default_model=settings.dgx.model.strip() or None)
        try:
            dgx.models = await llm_registry.client_for(LLMBackend.DGX).list_models()
        except Exception as e:
            logger.info("Listing DGX models failed: %s", e)
            dgx.error = str(e)
        backends.append(dgx)

    return ModelsResponse(default_backend=settings.llm_backend, backends=backends)
