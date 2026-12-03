from typing import List, Optional

from pydantic import BaseModel, Field


class BackendModels(BaseModel):
    """Models one generation backend can serve."""

    backend: str = Field(..., description="Backend name, as sent in `llm_backend`", examples=["dgx"])
    default_model: Optional[str] = Field(
        None,
        description="Model used when a request names none (OLLAMA_MODEL / DGX__MODEL)",
        examples=["deepseek-v4.1-flash"],
    )
    models: List[str] = Field(
        default_factory=list,
        description="Model ids the backend reports right now; empty when it could not be listed",
        examples=[["deepseek-v4.1-flash", "qwen3.8-flash-next"]],
    )
    error: Optional[str] = Field(None, description="Why the list is empty, when listing failed")


class ModelsResponse(BaseModel):
    """Generation backends this deployment can serve, with their models."""

    default_backend: str = Field(..., description="Backend used when a request names none", examples=["ollama"])
    backends: List[BackendModels] = Field(
        ..., description="One entry per configured backend; `dgx` only appears when `DGX__API_URL` is set"
    )
