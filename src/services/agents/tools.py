import logging

from langchain_core.tools import tool

from src.services.embeddings.jina_client import JinaEmbeddingsClient
from src.services.opensearch.client import OpenSearchClient

from .retrieval import search_papers_as_documents

logger = logging.getLogger(__name__)


def create_retriever_tool(
    opensearch_client: OpenSearchClient,
    embeddings_client: JinaEmbeddingsClient,
    top_k: int = 3,
    use_hybrid: bool = True,
):
    """Create a retriever tool that wraps OpenSearch service.

    Defaults are compile-time fallbacks. The agentic graph prefers
    ``ainvoke_tool_retrieve_step``, which reads per-request Runtime Context
    (top_k, use_hybrid, categories, domains).

    :param opensearch_client: Existing OpenSearch service
    :param embeddings_client: Existing Jina embeddings service
    :param top_k: Number of chunks to retrieve
    :param use_hybrid: Use hybrid search (BM25 + vector)
    :returns: LangChain tool for retrieving papers
    """

    @tool
    async def retrieve_papers(query: str):
        """Search and return relevant arXiv research papers.

        Use this tool when the user asks about research topics that may be
        covered by indexed papers (ML, KG, synthetic populations, etc.).

        :param query: The search query describing what papers to find
        :returns: List of relevant paper excerpts with metadata
        """
        return await search_papers_as_documents(
            opensearch_client=opensearch_client,
            embeddings_client=embeddings_client,
            query=query,
            top_k=top_k,
            use_hybrid=use_hybrid,
            categories=None,
            domains=None,
        )

    return retrieve_papers
