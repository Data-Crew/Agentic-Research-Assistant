from typing import Optional

from src.services.embeddings.jina_client import JinaEmbeddingsClient
from src.services.langfuse.client import LangfuseTracer
from src.services.llm.registry import LLMClientRegistry
from src.services.opensearch.client import OpenSearchClient

from .agentic_rag import AgenticRAGService
from .config import GraphConfig


def make_agentic_rag_service(
    opensearch_client: OpenSearchClient,
    llm_registry: LLMClientRegistry,
    embeddings_client: JinaEmbeddingsClient,
    langfuse_tracer: Optional[LangfuseTracer] = None,
    model: Optional[str] = None,
    top_k: int = 3,
    use_hybrid: bool = True,
) -> AgenticRAGService:
    """
    Create AgenticRAGService with dependency injection.

    Args:
        opensearch_client: Client for document search
        llm_registry: Registry resolving each request to a generation backend
        embeddings_client: Client for embeddings
        langfuse_tracer: Optional Langfuse tracer for observability
        model: Optional default model id (falls back to the backend's own default)
        top_k: Number of documents to retrieve (default: 3)
        use_hybrid: Use hybrid search (default: True)

    Returns:
        Configured AgenticRAGService instance
    """
    graph_kwargs = {
        "top_k": top_k,
        "use_hybrid": use_hybrid,
    }
    if model:
        graph_kwargs["model"] = model

    graph_config = GraphConfig(**graph_kwargs)

    return AgenticRAGService(
        opensearch_client=opensearch_client,
        llm_registry=llm_registry,
        embeddings_client=embeddings_client,
        langfuse_tracer=langfuse_tracer,
        graph_config=graph_config,
    )
