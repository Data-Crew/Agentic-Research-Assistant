"""Shared retrieval helpers for agentic RAG tools and custom graph nodes."""

from __future__ import annotations

import logging
from typing import List, Optional

from langchain_core.documents import Document
from src.schemas.api.citation import Citation, citations_from_documents, read_section
from src.services.arxiv.domains import normalize_domains
from src.services.embeddings.jina_client import JinaEmbeddingsClient
from src.services.opensearch.client import OpenSearchClient
from src.services.source_resolver import resolve_pdf_source

from .models import SourceItem

logger = logging.getLogger(__name__)


async def search_papers_as_documents(
    *,
    opensearch_client: OpenSearchClient,
    embeddings_client: JinaEmbeddingsClient,
    query: str,
    top_k: int = 3,
    use_hybrid: bool = True,
    categories: Optional[List[str]] = None,
    domains: Optional[List[str]] = None,
) -> list[Document]:
    """Run OpenSearch hybrid/BM25 search and convert hits to LangChain Documents.

    Mirrors the filter semantics of /ask → _prepare_chunks_and_sources.
    """
    domain_tags = normalize_domains(domains) or None
    logger.info(
        "Retrieving papers query=%r hybrid=%s top_k=%s categories=%s domains=%s",
        query[:100],
        use_hybrid,
        top_k,
        categories,
        domain_tags,
    )

    query_embedding = None
    if use_hybrid:
        try:
            query_embedding = await embeddings_client.embed_query(query)
        except Exception as e:
            logger.warning("Embedding failed, falling back to BM25: %s", e)
            query_embedding = None

    search_results = opensearch_client.search_unified(
        query=query,
        query_embedding=query_embedding,
        size=top_k,
        from_=0,
        categories=categories,
        domains=domain_tags,
        use_hybrid=use_hybrid and query_embedding is not None,
        min_score=0.0,
    )

    documents: list[Document] = []
    hits = search_results.get("hits", [])
    effective_hybrid = use_hybrid and query_embedding is not None

    for hit in hits:
        arxiv_id = hit.get("arxiv_id", "")
        title = hit.get("title", "")
        pdf_url = hit.get("pdf_url", "")
        source_url = resolve_pdf_source(arxiv_id, pdf_url=pdf_url, title=title)
        doc = Document(
            page_content=hit.get("chunk_text") or hit.get("abstract") or "",
            metadata={
                "arxiv_id": arxiv_id,
                "title": title,
                "abstract": hit.get("abstract", ""),
                "authors": hit.get("authors", ""),
                "score": hit.get("score", 0.0),
                "source": source_url,
                "pdf_url": pdf_url,
                "section": read_section(hit),
                "page_start": hit.get("page_start"),
                "page_end": hit.get("page_end"),
                "chunk_id": hit.get("chunk_id"),
                "search_mode": "hybrid" if effective_hybrid else "bm25",
                "top_k": top_k,
                "domains": hit.get("domains") or domain_tags or [],
            },
        )
        documents.append(doc)

    logger.info("Retrieved %s documents", len(documents))
    return documents


def documents_to_source_items(documents: list[Document]) -> List[SourceItem]:
    """Convert retrieved Documents into SourceItem models for API responses."""
    sources: List[SourceItem] = []
    seen: set[str] = set()
    for doc in documents:
        arxiv_id = doc.metadata.get("arxiv_id") or ""
        if not arxiv_id or arxiv_id in seen:
            continue
        seen.add(arxiv_id)
        authors = doc.metadata.get("authors") or []
        if isinstance(authors, str):
            authors = [a.strip() for a in authors.split(",") if a.strip()]
        title = doc.metadata.get("title") or ""
        pdf_url = doc.metadata.get("pdf_url") or ""
        sources.append(
            SourceItem(
                arxiv_id=arxiv_id,
                title=title,
                authors=authors,
                url=doc.metadata.get("source") or resolve_pdf_source(arxiv_id, pdf_url=pdf_url, title=title),
                relevance_score=float(doc.metadata.get("score") or 0.0),
            )
        )
    return sources


def documents_to_citations(documents: list[Document]) -> List[Citation]:
    """Convert retrieved Documents into one citation per chunk.

    Deliberately separate from :func:`documents_to_source_items`, which
    de-duplicates by ``arxiv_id`` to build the document-level source list.
    Citations must not pass through that dedupe: two passages from the same
    document are two citations.
    """
    return citations_from_documents(documents)


def format_documents_for_context(documents: list[Document]) -> str:
    """Serialize documents into a single context string for grading / generation."""
    if not documents:
        return ""
    parts: list[str] = []
    for i, doc in enumerate(documents, 1):
        title = doc.metadata.get("title") or "Untitled"
        arxiv_id = doc.metadata.get("arxiv_id") or "unknown"

        # Section and page go into the context so the answer can cite them
        section = (doc.metadata.get("section") or "").strip()
        page_start = doc.metadata.get("page_start")
        page_end = doc.metadata.get("page_end") or page_start
        locator = []
        if section:
            locator.append(f"section: {section}")
        if page_start:
            locator.append(f"p. {page_start}" if page_end == page_start else f"pp. {page_start}-{page_end}")
        suffix = f" — {', '.join(locator)}" if locator else ""

        parts.append(f"[{i}] ({arxiv_id}) {title}{suffix}\n{doc.page_content}")
    return "\n\n".join(parts)
