from typing import List, Literal, Optional

from pydantic import BaseModel, Field
from src.schemas.api.citation import Citation


class AskRequest(BaseModel):
    """Request model for RAG question answering."""

    query: str = Field(..., description="User's question", min_length=1, max_length=1000)
    top_k: int = Field(3, description="Number of top chunks to retrieve", ge=1, le=10)
    use_hybrid: bool = Field(True, description="Use hybrid search (BM25 + vector)")
    model: Optional[str] = Field(
        None,
        description=(
            "Model to use for generation. Plain ids go to the backend chosen by "
            "`llm_backend` (e.g. `llama3.2:1b` on Ollama, "
            "`Qwen/Qwen3-Coder-Next-FP8` on the DGX). A `<backend>/` or "
            "`<backend>:` prefix picks the backend inline and wins over "
            "`llm_backend`, e.g. `dgx/Qwen/Qwen3-Coder-Next-FP8` or "
            "`ollama/llama3.2:1b`. Omit to use the backend's configured default "
            "(OLLAMA_MODEL / DGX__MODEL)."
        ),
    )
    llm_backend: Optional[Literal["ollama", "dgx"]] = Field(
        None,
        description=(
            "Generation backend: `ollama` for the local host (OLLAMA_HOST), "
            "`dgx` for the remote DGX node (DGX__API_URL). Omit to use "
            "LLM_BACKEND, which defaults to `ollama`."
        ),
    )
    categories: Optional[List[str]] = Field(None, description="Filter by arXiv categories")
    domains: Optional[List[str]] = Field(
        None,
        description="Filter by corpus domain tags / playbook ids (e.g. synthetic-population, cs-ai)",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "query": "What are transformers in machine learning?",
                "top_k": 3,
                "use_hybrid": True,
                # null = use the backend's configured default model, so you can
                # switch llm_backend alone without also editing the model id.
                "model": None,
                "llm_backend": "ollama",
                "categories": ["cs.AI", "cs.LG"],
                "domains": ["cs-ai"],
            }
        }


class AskResponse(BaseModel):
    """Response model for RAG question answering."""

    query: str = Field(..., description="Original user question")
    answer: str = Field(..., description="Generated answer from LLM")
    sources: List[str] = Field(..., description="PDF URLs of source papers")
    citations: List[Citation] = Field(
        default_factory=list,
        description=(
            "One entry per chunk used, with document, section, page range, snippet and score. "
            "Chunks indexed before page provenance existed are omitted until their document is re-ingested."
        ),
    )
    chunks_used: int = Field(..., description="Number of chunks used for generation")
    search_mode: str = Field(..., description="Search mode used: bm25 or hybrid")
    llm_backend: Optional[str] = Field(None, description="Backend that generated the answer: ollama or dgx")
    model: Optional[str] = Field(None, description="Model id used for generation")

    class Config:
        json_schema_extra = {
            "example": {
                "query": "What are transformers in machine learning?",
                "answer": "Transformers are a neural network architecture...",
                "sources": ["https://arxiv.org/pdf/1706.03762.pdf", "https://arxiv.org/pdf/1810.04805.pdf"],
                "chunks_used": 3,
                "search_mode": "hybrid",
                "llm_backend": "ollama",
                "model": "llama3.2:1b",
            }
        }


class AgenticAskResponse(AskResponse):
    """Response model for agentic RAG question answering."""

    reasoning_steps: List[str] = Field(..., description="Agent's decision-making steps")
    retrieval_attempts: int = Field(..., description="Number of document retrieval attempts")
    rewritten_query: Optional[str] = Field(
        None, description="Rewritten query used after relevance grading (if any)"
    )
    trace_id: Optional[str] = Field(None, description="Langfuse trace ID for feedback and debugging")

    class Config:
        json_schema_extra = {
            "example": {
                "query": "What are transformers in machine learning?",
                "answer": "Transformers are neural network architectures...",
                "sources": ["https://arxiv.org/pdf/1706.03762.pdf"],
                "chunks_used": 3,
                "search_mode": "hybrid",
                "llm_backend": "ollama",
                "model": "llama3.2:1b",
                "reasoning_steps": [
                    "Decided to retrieve relevant papers",
                    "Retrieved documents from database",
                    "Generated answer from relevant documents",
                ],
                "retrieval_attempts": 1,
                "rewritten_query": None,
                "trace_id": "abc123-def456-ghi789",
            }
        }


class FeedbackRequest(BaseModel):
    """Request model for user feedback on RAG answers."""

    trace_id: str = Field(..., description="Langfuse trace ID from the response")
    score: float = Field(..., description="Feedback score (0-1 or -1 to 1)", ge=-1, le=1)
    comment: Optional[str] = Field(None, description="Optional feedback comment", max_length=1000)

    class Config:
        json_schema_extra = {
            "example": {
                "trace_id": "abc123-def456-ghi789",
                "score": 1.0,
                "comment": "This answer was very helpful and accurate!",
            }
        }


class FeedbackResponse(BaseModel):
    """Response model for feedback submission."""

    success: bool = Field(..., description="Whether feedback was recorded successfully")
    message: str = Field(..., description="Status message")

    class Config:
        json_schema_extra = {
            "example": {
                "success": True,
                "message": "Feedback recorded successfully",
            }
        }
