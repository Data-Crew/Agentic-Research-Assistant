"""Unified OpenSearch client supporting both simple BM25 and hybrid search."""

import logging
from typing import Any, Dict, List, Optional, Set

from opensearchpy import OpenSearch
from src.config import Settings

from .index_config_hybrid import ARXIV_PAPERS_CHUNKS_MAPPING, HYBRID_RRF_PIPELINE
from .query_builder import QueryBuilder

logger = logging.getLogger(__name__)


class OpenSearchClient:
    """OpenSearch client supporting BM25 and hybrid search with native RRF."""

    def __init__(self, host: str, settings: Settings):
        self.host = host
        self.settings = settings
        self.index_name = f"{settings.opensearch.index_name}-{settings.opensearch.chunk_index_suffix}"

        self.client = OpenSearch(
            hosts=[host],
            use_ssl=False,
            verify_certs=False,
            ssl_show_warn=False,
        )

        logger.info(f"OpenSearch client initialized with host: {host}")

    def health_check(self) -> bool:
        """Check if OpenSearch cluster is healthy."""
        try:
            health = self.client.cluster.health()
            return health["status"] in ["green", "yellow"]
        except Exception as e:
            logger.error(f"Health check failed: {e}")
            return False

    def get_index_stats(self) -> Dict[str, Any]:
        """Get statistics for the hybrid index."""
        try:
            if not self.client.indices.exists(index=self.index_name):
                return {"index_name": self.index_name, "exists": False, "document_count": 0}

            stats_response = self.client.indices.stats(index=self.index_name)
            index_stats = stats_response["indices"][self.index_name]["total"]

            return {
                "index_name": self.index_name,
                "exists": True,
                "document_count": index_stats["docs"]["count"],
                "deleted_count": index_stats["docs"]["deleted"],
                "size_in_bytes": index_stats["store"]["size_in_bytes"],
            }

        except Exception as e:
            logger.error(f"Error getting index stats: {e}")
            return {"index_name": self.index_name, "exists": False, "document_count": 0, "error": str(e)}

    def setup_indices(self, force: bool = False) -> Dict[str, bool]:
        """Setup the hybrid search index and RRF pipeline."""
        results = {}
        results["hybrid_index"] = self._create_hybrid_index(force)
        results["domains_mapping"] = self._ensure_domains_mapping()
        results["pdf_url_mapping"] = self._ensure_pdf_url_mapping()
        results["page_mapping"] = self._ensure_page_mapping()
        results["source_mapping"] = self._ensure_source_mapping()
        results["rrf_pipeline"] = self._create_rrf_pipeline(force)
        return results

    def _create_hybrid_index(self, force: bool = False) -> bool:
        """Create hybrid index for all search types (BM25, vector, hybrid).

        :param force: If True, recreate index even if it exists
        :returns: True if created, False if already exists
        """
        try:
            if force and self.client.indices.exists(index=self.index_name):
                self.client.indices.delete(index=self.index_name)
                logger.info(f"Deleted existing hybrid index: {self.index_name}")

            if not self.client.indices.exists(index=self.index_name):
                self.client.indices.create(index=self.index_name, body=ARXIV_PAPERS_CHUNKS_MAPPING)
                logger.info(f"Created hybrid index: {self.index_name}")
                return True

            logger.info(f"Hybrid index already exists: {self.index_name}")
            return False

        except Exception as e:
            # Handle race condition when multiple workers start simultaneously:
            # all check exists() -> False, all try to create, only one succeeds.
            if "resource_already_exists_exception" in str(e):
                logger.info(f"Hybrid index already exists (created by another worker): {self.index_name}")
                return False
            logger.error(f"Error creating hybrid index: {e}")
            raise

    def _ensure_domains_mapping(self) -> bool:
        """Add domains keyword field to an existing hybrid index (idempotent)."""
        try:
            if not self.client.indices.exists(index=self.index_name):
                return False
            mapping = self.client.indices.get_mapping(index=self.index_name)
            properties = mapping.get(self.index_name, {}).get("mappings", {}).get("properties", {})
            if "domains" in properties:
                return False
            self.client.indices.put_mapping(
                index=self.index_name,
                body={"properties": {"domains": {"type": "keyword"}}},
            )
            logger.info("Added domains keyword mapping to %s", self.index_name)
            return True
        except Exception as e:
            logger.error(f"Error ensuring domains mapping: {e}")
            raise

    def _ensure_pdf_url_mapping(self) -> bool:
        """Add pdf_url keyword field to an existing hybrid index (idempotent)."""
        try:
            if not self.client.indices.exists(index=self.index_name):
                return False
            mapping = self.client.indices.get_mapping(index=self.index_name)
            properties = mapping.get(self.index_name, {}).get("mappings", {}).get("properties", {})
            if "pdf_url" in properties:
                return False
            self.client.indices.put_mapping(
                index=self.index_name,
                body={"properties": {"pdf_url": {"type": "keyword"}}},
            )
            logger.info("Added pdf_url keyword mapping to %s", self.index_name)
            return True
        except Exception as e:
            logger.error(f"Error ensuring pdf_url mapping: {e}")
            raise

    def _ensure_page_mapping(self) -> bool:
        """Add page_start / page_end integer fields to an existing index (idempotent).

        The chunk mapping is strict, so these must exist before the indexer can
        write a page range. Chunks indexed earlier keep no page: the document
        has to be re-ingested for that.

        :returns: True if the mapping was added, False if already present
        """
        try:
            if not self.client.indices.exists(index=self.index_name):
                return False
            mapping = self.client.indices.get_mapping(index=self.index_name)
            properties = mapping.get(self.index_name, {}).get("mappings", {}).get("properties", {})
            missing = {name: {"type": "integer"} for name in ("page_start", "page_end") if name not in properties}
            if not missing:
                return False
            self.client.indices.put_mapping(index=self.index_name, body={"properties": missing})
            logger.info("Added %s mapping to %s", ", ".join(sorted(missing)), self.index_name)
            return True
        except Exception as e:
            logger.error(f"Error ensuring page mapping: {e}")
            raise

    def _ensure_source_mapping(self) -> bool:
        """Add the source keyword field to an existing index (idempotent)."""
        try:
            if not self.client.indices.exists(index=self.index_name):
                return False
            mapping = self.client.indices.get_mapping(index=self.index_name)
            properties = mapping.get(self.index_name, {}).get("mappings", {}).get("properties", {})
            if "source" in properties:
                return False
            self.client.indices.put_mapping(
                index=self.index_name,
                body={"properties": {"source": {"type": "keyword"}}},
            )
            logger.info("Added source keyword mapping to %s", self.index_name)
            return True
        except Exception as e:
            logger.error(f"Error ensuring source mapping: {e}")
            raise

    def _create_rrf_pipeline(self, force: bool = False) -> bool:
        """Create RRF search pipeline for native hybrid search.

        :param force: If True, recreate pipeline even if it exists
        :returns: True if created, False if already exists
        """
        try:
            pipeline_id = HYBRID_RRF_PIPELINE["id"]

            if force:
                try:
                    self.client.ingest.get_pipeline(id=pipeline_id)
                    self.client.ingest.delete_pipeline(id=pipeline_id)
                    logger.info(f"Deleted existing RRF pipeline: {pipeline_id}")
                except Exception:
                    pass

            try:
                self.client.ingest.get_pipeline(id=pipeline_id)
                logger.info(f"RRF pipeline already exists: {pipeline_id}")
                return False
            except Exception:
                pass
            pipeline_body = {
                "description": HYBRID_RRF_PIPELINE["description"],
                "phase_results_processors": HYBRID_RRF_PIPELINE["phase_results_processors"],
            }

            self.client.transport.perform_request("PUT", f"/_search/pipeline/{pipeline_id}", body=pipeline_body)

            logger.info(f"Created RRF search pipeline: {pipeline_id}")
            return True

        except Exception as e:
            logger.error(f"Error creating RRF pipeline: {e}")
            raise

    def search_papers(
        self, query: str, size: int = 10, from_: int = 0, categories: Optional[List[str]] = None, latest: bool = True
    ) -> Dict[str, Any]:
        """BM25 search for papers."""
        return self._search_bm25_only(query=query, size=size, from_=from_, categories=categories, domains=None, latest=latest)

    def search_chunks_vector(
        self,
        query_embedding: List[float],
        size: int = 10,
        categories: Optional[List[str]] = None,
        domains: Optional[List[str]] = None,
    ) -> Dict[str, Any]:
        """Pure vector search on chunks.

        :param query_embedding: Query embedding vector
        :param size: Number of results
        :param categories: Optional category filter
        :param domains: Optional corpus domain filter
        :returns: Search results
        """
        try:
            # Build filter
            filter_clause = []
            if categories:
                filter_clause.append({"terms": {"categories": categories}})
            if domains:
                filter_clause.append({"terms": {"domains": domains}})

            search_body = {
                "size": size,
                "query": {"knn": {"embedding": {"vector": query_embedding, "k": size}}},
                "_source": {"excludes": ["embedding"]},
            }

            if filter_clause:
                search_body["query"] = {"bool": {"must": [search_body["query"]], "filter": filter_clause}}

            response = self.client.search(index=self.index_name, body=search_body)

            results = {"total": response["hits"]["total"]["value"], "hits": []}

            for hit in response["hits"]["hits"]:
                chunk = hit["_source"]
                chunk["score"] = hit["_score"]
                chunk["chunk_id"] = hit["_id"]
                results["hits"].append(chunk)

            return results

        except Exception as e:
            logger.error(f"Vector search error: {e}")
            return {"total": 0, "hits": []}

    def search_unified(
        self,
        query: str,
        query_embedding: Optional[List[float]] = None,
        size: int = 10,
        from_: int = 0,
        categories: Optional[List[str]] = None,
        domains: Optional[List[str]] = None,
        latest: bool = False,
        use_hybrid: bool = True,
        min_score: float = 0.0,
    ) -> Dict[str, Any]:
        """Unified search method supporting BM25, vector, and hybrid modes.

        :param query: Text query for search
        :param query_embedding: Optional embedding for vector/hybrid search
        :param size: Number of results to return
        :param from_: Offset for pagination
        :param categories: Optional category filter
        :param domains: Optional corpus domain filter (playbook ids)
        :param latest: Sort by date instead of relevance
        :param use_hybrid: If True and embedding provided, use hybrid search
        :param min_score: Minimum score threshold
        :returns: Search results
        """
        try:
            # If no embedding provided or hybrid disabled, use BM25 only
            if not query_embedding or not use_hybrid:
                return self._search_bm25_only(
                    query=query,
                    size=size,
                    from_=from_,
                    categories=categories,
                    domains=domains,
                    latest=latest,
                )

            # Use native OpenSearch hybrid search with RRF pipeline
            return self._search_hybrid_native(
                query=query,
                query_embedding=query_embedding,
                size=size,
                categories=categories,
                domains=domains,
                min_score=min_score,
            )

        except Exception as e:
            logger.error(f"Unified search error: {e}")
            return {"total": 0, "hits": []}

    def _search_bm25_only(
        self,
        query: str,
        size: int,
        from_: int,
        categories: Optional[List[str]],
        domains: Optional[List[str]],
        latest: bool,
    ) -> Dict[str, Any]:
        """Pure BM25 search implementation."""
        builder = QueryBuilder(
            query=query,
            size=size,
            from_=from_,
            categories=categories,
            domains=domains,
            latest_papers=latest,
            search_chunks=True,  # Enable chunk search mode
        )
        search_body = builder.build()

        response = self.client.search(index=self.index_name, body=search_body)

        results = {"total": response["hits"]["total"]["value"], "hits": []}

        for hit in response["hits"]["hits"]:
            chunk = hit["_source"]
            chunk["score"] = hit["_score"]
            chunk["chunk_id"] = hit["_id"]

            if "highlight" in hit:
                chunk["highlights"] = hit["highlight"]

            results["hits"].append(chunk)

        logger.info(f"BM25 search for '{query[:50]}...' returned {results['total']} results")
        return results

    def _search_hybrid_native(
        self,
        query: str,
        query_embedding: List[float],
        size: int,
        categories: Optional[List[str]],
        domains: Optional[List[str]],
        min_score: float,
    ) -> Dict[str, Any]:
        """Native OpenSearch hybrid search with RRF pipeline."""
        builder = QueryBuilder(
            query=query,
            size=size * 2,
            from_=0,
            categories=categories,
            domains=domains,
            latest_papers=False,
            search_chunks=True,
        )
        bm25_search_body = builder.build()

        bm25_query = bm25_search_body["query"]
        filters = builder._build_filters()

        knn_query: Dict[str, Any] = {"knn": {"embedding": {"vector": query_embedding, "k": size * 2}}}
        if filters:
            # Apply the same filters to kNN so hybrid RRF cannot leak other domains
            knn_query = {"bool": {"must": [knn_query], "filter": filters}}

        hybrid_query = {"hybrid": {"queries": [bm25_query, knn_query]}}

        search_body = {
            "size": size,
            "query": hybrid_query,
            "_source": bm25_search_body["_source"],
            "highlight": bm25_search_body["highlight"],
        }

        # Execute search with RRF pipeline
        response = self.client.search(
            index=self.index_name, body=search_body, params={"search_pipeline": HYBRID_RRF_PIPELINE["id"]}
        )

        results = {"total": response["hits"]["total"]["value"], "hits": []}

        for hit in response["hits"]["hits"]:
            if hit["_score"] < min_score:
                continue

            chunk = hit["_source"]
            chunk["score"] = hit["_score"]
            chunk["chunk_id"] = hit["_id"]

            if "highlight" in hit:
                chunk["highlights"] = hit["highlight"]

            results["hits"].append(chunk)

        results["total"] = len(results["hits"])
        logger.info(f"Native hybrid search for '{query[:50]}...' returned {results['total']} results")
        return results

    def search_chunks_hybrid(
        self,
        query: str,
        query_embedding: List[float],
        size: int = 10,
        categories: Optional[List[str]] = None,
        domains: Optional[List[str]] = None,
        min_score: float = 0.0,
    ) -> Dict[str, Any]:
        """Hybrid search combining BM25 and vector similarity using native RRF."""
        return self._search_hybrid_native(
            query=query,
            query_embedding=query_embedding,
            size=size,
            categories=categories,
            domains=domains,
            min_score=min_score,
        )

    def index_chunk(self, chunk_data: Dict[str, Any], embedding: List[float]) -> bool:
        """Index a single chunk with its embedding.

        :param chunk_data: Chunk data dictionary
        :param embedding: Embedding vector
        :returns: True if successful
        """
        try:
            chunk_data["embedding"] = embedding

            response = self.client.index(index=self.index_name, body=chunk_data, refresh=True)

            return response["result"] in ["created", "updated"]

        except Exception as e:
            logger.error(f"Error indexing chunk: {e}")
            return False

    def bulk_index_chunks(self, chunks: List[Dict[str, Any]]) -> Dict[str, int]:
        """Bulk index multiple chunks with embeddings.

        Each chunk's ``chunk_data["chunk_id"]`` becomes the document ``_id``
        (stable ``{arxiv_id}:{chunk_index}`` ids, D-003) and stays in ``_source``.

        :param chunks: List of dicts with 'chunk_data' and 'embedding'
        :returns: Statistics
        """
        from opensearchpy import helpers

        try:
            actions = []
            for chunk in chunks:
                chunk_data = chunk["chunk_data"].copy()
                chunk_data["embedding"] = chunk["embedding"]

                action = {"_index": self.index_name, "_id": chunk_data["chunk_id"], "_source": chunk_data}
                actions.append(action)

            success, failed = helpers.bulk(self.client, actions, refresh=True)

            logger.info(f"Bulk indexed {success} chunks, {len(failed)} failed")
            return {"success": success, "failed": len(failed)}

        except Exception as e:
            logger.error(f"Bulk chunk indexing error: {e}")
            raise

    def get_chunk_ids(self, arxiv_id: str) -> Optional[Set[str]]:
        """List the current ``_id`` values of a paper's chunk documents.

        Reads only ids (``_source`` is disabled, so no embedding is fetched).
        Returns ``None`` when the query fails so callers can tell "read failed"
        apart from "no chunks" (D-006: state is read, not inferred).

        :param arxiv_id: ArXiv ID of the paper
        :returns: Set of document ids, or None on error
        """
        from opensearchpy import helpers

        try:
            ids = set()
            for hit in helpers.scan(
                self.client,
                index=self.index_name,
                query={"query": {"term": {"arxiv_id": arxiv_id}}, "_source": False},
            ):
                ids.add(hit["_id"])
            return ids
        except Exception as e:
            logger.error(f"Error listing chunk ids for paper {arxiv_id}: {e}")
            return None

    def count_chunks_by_arxiv_id(self, arxiv_id: str) -> Optional[int]:
        """Read-only count of a paper's chunks in the index.

        Returns ``None`` when the query fails so callers can tell "read
        failed" apart from "no chunks" (same contract as ``get_chunk_ids``).
        Used by the family directory ingestion to verify a row is actually
        indexed before adopting or seeding its content hash.

        :param arxiv_id: ArXiv ID of the paper
        :returns: Number of chunk documents, or None on error
        """
        try:
            response = self.client.count(
                index=self.index_name,
                body={"query": {"term": {"arxiv_id": arxiv_id}}},
            )
            return int(response.get("count", 0))
        except Exception as e:
            logger.error(f"Error counting chunks for paper {arxiv_id}: {e}")
            return None

    def delete_chunks_not_in(self, arxiv_id: str, keep_ids) -> int:
        """Delete a paper's chunks whose ``_id`` is not in ``keep_ids``.

        Removes old random-id documents and stale ``chunk_index >= n`` ids
        after a complete bulk write. Unlike ``delete_paper_chunks`` this never
        touches the ids being kept.

        :param arxiv_id: ArXiv ID of the paper
        :param keep_ids: Iterable of ``_id`` values to preserve
        :returns: Number of documents deleted
        :raises: Re-raises OpenSearch errors so the caller can classify by read
        """
        try:
            response = self.client.delete_by_query(
                index=self.index_name,
                body={
                    "query": {
                        "bool": {
                            "must": [{"term": {"arxiv_id": arxiv_id}}],
                            "must_not": [{"ids": {"values": list(keep_ids)}}],
                        }
                    }
                },
                refresh=True,
            )

            deleted = response.get("deleted", 0)
            logger.info(f"Deleted {deleted} stale chunks for paper {arxiv_id}")
            return deleted
        except Exception as e:
            logger.error(f"Error deleting stale chunks for paper {arxiv_id}: {e}")
            raise

    def delete_paper_chunks(self, arxiv_id: str) -> bool:
        """Delete all chunks for a specific paper.

        :param arxiv_id: ArXiv ID of the paper
        :returns: True if deletion was successful
        """
        try:
            response = self.client.delete_by_query(
                index=self.index_name, body={"query": {"term": {"arxiv_id": arxiv_id}}}, refresh=True
            )

            deleted = response.get("deleted", 0)
            logger.info(f"Deleted {deleted} chunks for paper {arxiv_id}")
            return deleted > 0

        except Exception as e:
            logger.error(f"Error deleting chunks: {e}")
            return False

    def get_chunks_by_paper(self, arxiv_id: str) -> List[Dict[str, Any]]:
        """Get all chunks for a specific paper.

        :param arxiv_id: ArXiv ID of the paper
        :returns: List of chunks sorted by chunk_index
        """
        try:
            search_body = {
                "query": {"term": {"arxiv_id": arxiv_id}},
                "size": 1000,
                "sort": [{"chunk_index": "asc"}],
                "_source": {"excludes": ["embedding"]},
            }

            response = self.client.search(index=self.index_name, body=search_body)

            chunks = []
            for hit in response["hits"]["hits"]:
                chunk = hit["_source"]
                chunk["chunk_id"] = hit["_id"]
                chunks.append(chunk)

            return chunks

        except Exception as e:
            logger.error(f"Error getting chunks: {e}")
            return []
