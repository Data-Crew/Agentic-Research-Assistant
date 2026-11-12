import logging
from typing import Dict, List, Optional

from src.services.embeddings.jina_client import JinaEmbeddingsClient
from src.services.opensearch.client import OpenSearchClient

from .text_chunker import TextChunker

logger = logging.getLogger(__name__)

# Per-paper states, classified by reading the chunk _ids back from OpenSearch
# (D-006): never inferred from an exception or from helpers.bulk counters,
# which can raise BulkIndexError after part of the bulk was already written.
STATUS_SUCCESS = "success"
STATUS_EMPTY = "empty"
STATUS_FAILED_NO_WRITE = "failed_no_write"
STATUS_MIXED_CHUNKS = "mixed_chunks"
STATUS_FAILED = "failed"

# States that must make callers (DAG task, recovery script) fail or stop.
FAILING_STATUSES = (STATUS_FAILED_NO_WRITE, STATUS_MIXED_CHUNKS, STATUS_FAILED)


class HybridIndexingService:
    """Service for indexing papers with chunking and embeddings for hybrid search.

    Orchestrates the process of:
    1. Chunking papers into overlapping segments
    2. Generating embeddings for each chunk
    3. Indexing chunks with embeddings into OpenSearch

    Indexing order (D-003): chunk, embed every batch, bulk with stable ids
    ``{arxiv_id}:{chunk_index}``, and only after a complete bulk delete the
    paper's documents whose ids are not in the new set. A Jina or bulk failure
    never deletes first, so it cannot leave a paper at zero chunks.
    """

    def __init__(self, chunker: TextChunker, embeddings_client: JinaEmbeddingsClient, opensearch_client: OpenSearchClient):
        """Initialize hybrid indexing service.

        :param chunker: Text chunking service
        :param embeddings_client: Embeddings generation client
        :param opensearch_client: OpenSearch client
        """
        self.chunker = chunker
        self.embeddings_client = embeddings_client
        self.opensearch_client = opensearch_client

        logger.info("Hybrid indexing service initialized")

    @staticmethod
    def _classify_state(
        ids_before: Optional[set],
        ids_after: Optional[set],
        expected_ids: Optional[set],
        bulk_complete: bool = True,
    ) -> str:
        """Classify a paper's state from the ids read back (D-006).

        :param ids_before: ids read before the bulk (None if that read failed)
        :param ids_after: ids read after the bulk/delete (None if it failed)
        :param expected_ids: the new ``{arxiv_id}:{i}`` set, or None when no
            bulk ran (embedding failure) so success is impossible
        :param bulk_complete: False when the bulk raised or reported failures
        :returns: one of the STATUS_* constants

        Ids cannot tell old content from new: re-indexing a paper that already
        held exactly ``{arxiv_id}:0..n-1`` with the same n reads back the same
        set whether or not the bulk wrote anything. So success needs both the
        expected ids AND a complete bulk. A bulk failure never upgrades a state
        to success (D-006 forbids that); here it only downgrades one, which is
        safe: the worst case is a retry of a paper that was in fact complete.
        """
        if ids_after is None:
            return STATUS_FAILED
        if expected_ids is not None and ids_after == expected_ids:
            if bulk_complete:
                return STATUS_SUCCESS
            # Same id set, but the bulk failed: old and new text may be mixed
            # under those ids. Not success, so the caller retries.
            return STATUS_MIXED_CHUNKS
        if ids_before is not None and ids_after == ids_before:
            return STATUS_FAILED_NO_WRITE
        return STATUS_MIXED_CHUNKS

    @staticmethod
    def _log_state(arxiv_id: str, status: str, chunk_count: int, total_tokens: int = 0) -> None:
        if status == STATUS_SUCCESS:
            per_chunk = total_tokens / chunk_count if chunk_count else 0
            logger.info(f"Indexed paper {arxiv_id}: {chunk_count} chunks, {total_tokens} tokens ({per_chunk:.0f}/chunk)")
        elif status == STATUS_FAILED_NO_WRITE:
            logger.warning(f"Indexing failed without writes for paper {arxiv_id}")
        elif status == STATUS_MIXED_CHUNKS:
            logger.warning(f"chunks mixtos for paper {arxiv_id}: OpenSearch holds a mix of old and new chunk ids")
        elif status == STATUS_FAILED:
            logger.error(f"Indexing failed for paper {arxiv_id}: could not read chunk ids back")

    @staticmethod
    def _paper_stats(
        *,
        status: str,
        chunks_created: int = 0,
        chunks_indexed: int = 0,
        chunks_with_page_start: int = 0,
        embeddings_generated: int = 0,
        total_tokens: int = 0,
        errors: int = 0,
    ) -> Dict[str, object]:
        return {
            "status": status,
            "chunks_created": chunks_created,
            "chunks_indexed": chunks_indexed,
            "chunks_with_page_start": chunks_with_page_start,
            "embeddings_generated": embeddings_generated,
            "total_tokens": total_tokens,
            "errors": errors,
        }

    @staticmethod
    def _tokens_used(embeddings_client) -> int:
        """Tokens billed by the last embed_passages call, including partial ones."""
        return int(getattr(embeddings_client, "last_total_tokens", 0) or 0)

    async def index_paper(self, paper_data: Dict) -> Dict[str, object]:
        """Index a single paper with chunking and embeddings.

        Order: chunk -> snapshot ids -> embed all batches -> bulk with stable
        ids -> delete stale ids only after a complete bulk -> classify by
        reading the ids back. OpenSearch is never written before Jina
        succeeds, and never deleted before the bulk fully lands.

        :param paper_data: Paper data from database
        :returns: Dictionary with indexing statistics and a ``status`` state
        """
        arxiv_id = paper_data.get("arxiv_id")
        paper_id = str(paper_data.get("id", ""))

        if not arxiv_id:
            logger.error("Paper missing arxiv_id")
            return self._paper_stats(status=STATUS_FAILED, errors=1)

        # Step 1: chunk the paper (pure CPU, no I/O). A chunker error happens
        # before any read, embed or write: report it as failed and move on.
        try:
            chunks = self.chunker.chunk_paper(
                title=paper_data.get("title", ""),
                abstract=paper_data.get("abstract", ""),
                full_text=paper_data.get("raw_text") or paper_data.get("full_text") or "",
                arxiv_id=arxiv_id,
                paper_id=paper_id,
                sections=paper_data.get("sections"),
            )
        except Exception as e:
            logger.error(f"Chunking failed for paper {arxiv_id}: {e}")
            return self._paper_stats(status=STATUS_FAILED, errors=1)

        if not chunks:
            logger.warning(f"No chunks created for paper {arxiv_id}")
            return self._paper_stats(status=STATUS_EMPTY)

        chunk_count = len(chunks)
        logger.info(f"Created {chunk_count} chunks for paper {arxiv_id}")

        # Step 2: snapshot current chunk ids before spending Jina tokens. If
        # OpenSearch cannot be read we cannot classify the outcome afterwards,
        # and the bulk would fail anyway: stop before embedding.
        ids_before = self.opensearch_client.get_chunk_ids(arxiv_id)
        if ids_before is None:
            logger.error(f"Cannot read chunk ids for paper {arxiv_id}; skipping before embedding")
            return self._paper_stats(status=STATUS_FAILED, chunks_created=chunk_count, errors=1)

        # Step 3: embed every batch. A Jina failure leaves OpenSearch
        # untouched; tokens billed by the batches that answered are kept.
        try:
            embeddings = await self.embeddings_client.embed_passages(
                texts=[chunk.text for chunk in chunks],
                batch_size=50,  # Process in batches
            )
        except Exception as e:
            total_tokens = self._tokens_used(self.embeddings_client)
            logger.error(f"Embedding failed for paper {arxiv_id}: {e}")
            status = self._classify_state(
                ids_before,
                self.opensearch_client.get_chunk_ids(arxiv_id),
                expected_ids=None,
            )
            self._log_state(arxiv_id, status, chunk_count, total_tokens)
            return self._paper_stats(
                status=status,
                chunks_created=chunk_count,
                total_tokens=total_tokens,
                errors=1,
            )

        total_tokens = self._tokens_used(self.embeddings_client)

        if len(embeddings) != chunk_count:
            logger.error(f"Embedding count mismatch: {len(embeddings)} != {chunk_count}")
            status = self._classify_state(
                ids_before,
                self.opensearch_client.get_chunk_ids(arxiv_id),
                expected_ids=None,
            )
            self._log_state(arxiv_id, status, chunk_count, total_tokens)
            return self._paper_stats(
                status=status,
                chunks_created=chunk_count,
                embeddings_generated=len(embeddings),
                total_tokens=total_tokens,
                errors=1,
            )

        # Step 4: prepare chunks with embeddings and stable document ids.
        # Tokens are already spent here, but nothing was written yet: a bad
        # field (e.g. non-string authors) is classified by reading ids back.
        expected_ids = {f"{arxiv_id}:{i}" for i in range(chunk_count)}
        try:
            chunks_with_embeddings, chunks_with_page_start = self._build_chunk_documents(arxiv_id, paper_data, chunks, embeddings)
        except Exception as e:
            logger.error(f"Preparing chunk documents failed for paper {arxiv_id}: {e}")
            status = self._classify_state(
                ids_before,
                self.opensearch_client.get_chunk_ids(arxiv_id),
                expected_ids=None,
            )
            self._log_state(arxiv_id, status, chunk_count, total_tokens)
            return self._paper_stats(
                status=status,
                chunks_created=chunk_count,
                embeddings_generated=len(embeddings),
                total_tokens=total_tokens,
                errors=1,
            )

        # Step 5: bulk index. helpers.bulk can raise BulkIndexError after part
        # of the batch was written; neither the raise nor its counters are
        # trusted — the ids read back decide the state.
        bulk_complete = False
        try:
            results = self.opensearch_client.bulk_index_chunks(chunks_with_embeddings)
            bulk_complete = results.get("success") == chunk_count and results.get("failed") == 0
            if not bulk_complete:
                logger.warning(
                    f"Bulk for paper {arxiv_id} incomplete "
                    f"({results.get('success')} ok, {results.get('failed')} failed); deleting nothing"
                )
        except Exception as e:
            logger.error(f"Bulk indexing failed for paper {arxiv_id}: {e}")

        # Step 6: delete stale ids only after a complete bulk
        if bulk_complete:
            try:
                self.opensearch_client.delete_chunks_not_in(arxiv_id, keep_ids=expected_ids)
            except Exception as e:
                logger.error(f"Stale-chunk delete failed for paper {arxiv_id}: {e}")

        # Step 7: classify by what OpenSearch actually shows now
        ids_after = self.opensearch_client.get_chunk_ids(arxiv_id)
        status = self._classify_state(ids_before, ids_after, expected_ids=expected_ids, bulk_complete=bulk_complete)
        self._log_state(arxiv_id, status, chunk_count, total_tokens)

        is_success = status == STATUS_SUCCESS
        return self._paper_stats(
            status=status,
            chunks_created=chunk_count,
            chunks_indexed=chunk_count if is_success else 0,
            chunks_with_page_start=chunks_with_page_start,
            embeddings_generated=len(embeddings),
            total_tokens=total_tokens,
            errors=0 if is_success else 1,
        )

    @staticmethod
    def _build_chunk_documents(arxiv_id: str, paper_data: Dict, chunks, embeddings):
        """Build the OpenSearch documents for a paper's chunks.

        :returns: ``(chunks_with_embeddings, chunks_with_page_start)``
        """
        chunks_with_embeddings = []
        chunks_with_page_start = 0

        for chunk, embedding in zip(chunks, embeddings):
            # Prepare chunk data for OpenSearch
            chunk_data = {
                "chunk_id": f"{arxiv_id}:{chunk.metadata.chunk_index}",
                "arxiv_id": chunk.arxiv_id,
                "paper_id": chunk.paper_id,
                "chunk_index": chunk.metadata.chunk_index,
                "chunk_text": chunk.text,
                "chunk_word_count": chunk.metadata.word_count,
                "start_char": chunk.metadata.start_char,
                "end_char": chunk.metadata.end_char,
                "section_title": chunk.metadata.section_title,
                "page_start": chunk.metadata.page_start,
                "page_end": chunk.metadata.page_end,
                "embedding_model": "jina-embeddings-v3",
                # Denormalized paper metadata for efficient search
                "title": paper_data.get("title", ""),
                "authors": ", ".join(paper_data.get("authors", []))
                if isinstance(paper_data.get("authors"), list)
                else paper_data.get("authors", ""),
                "abstract": paper_data.get("abstract", ""),
                "categories": paper_data.get("categories", []),
                "domains": paper_data.get("domains") or [],
                "source": paper_data.get("source") or "",
                "pdf_url": paper_data.get("pdf_url", ""),
                "published_date": paper_data.get("published_date"),
            }
            if chunk_data["page_start"] is not None:
                chunks_with_page_start += 1

            chunks_with_embeddings.append({"chunk_data": chunk_data, "embedding": embedding})

        return chunks_with_embeddings, chunks_with_page_start

    async def index_papers_batch(self, papers: List[Dict], replace_existing: bool = False) -> Dict[str, object]:
        """Index multiple papers in batch.

        ``replace_existing`` is accepted for caller compatibility and ignored:
        nothing is deleted up front anymore. Replacement happens inside
        ``index_paper`` through stable ids plus the post-bulk delete, so a
        failure can no longer leave a paper at zero chunks (INC-001, D-003).

        :param papers: List of paper data
        :param replace_existing: Deprecated no-op kept for backwards compatibility
        :returns: Aggregated statistics, including per-state paper counts,
            ``total_tokens`` and the ordered ``statuses`` list
        """
        total_stats = {
            "papers_processed": 0,
            "total_chunks_created": 0,
            "total_chunks_indexed": 0,
            "total_embeddings_generated": 0,
            "total_errors": 0,
            "total_tokens": 0,
            "papers_success": 0,
            "papers_empty": 0,
            "papers_failed_no_write": 0,
            "papers_mixed_chunks": 0,
            "papers_failed": 0,
            "statuses": [],
        }

        status_keys = {
            STATUS_SUCCESS: "papers_success",
            STATUS_EMPTY: "papers_empty",
            STATUS_FAILED_NO_WRITE: "papers_failed_no_write",
            STATUS_MIXED_CHUNKS: "papers_mixed_chunks",
            STATUS_FAILED: "papers_failed",
        }

        for paper in papers:
            # Index the paper. An unexpected error in one paper must not stop
            # the batch (the DAG processes every paper and fails at the end).
            try:
                stats = await self.index_paper(paper)
            except Exception as e:
                logger.error(f"Unexpected error indexing paper {paper.get('arxiv_id')}: {e}")
                stats = self._paper_stats(status=STATUS_FAILED, errors=1)
            status = stats.get("status", STATUS_FAILED)

            # Update totals
            total_stats["papers_processed"] += 1
            total_stats["total_chunks_created"] += stats.get("chunks_created", 0)
            total_stats["total_chunks_indexed"] += stats.get("chunks_indexed", 0)
            total_stats["total_embeddings_generated"] += stats.get("embeddings_generated", 0)
            total_stats["total_errors"] += stats.get("errors", 0)
            total_stats["total_tokens"] += stats.get("total_tokens", 0)
            total_stats[status_keys.get(status, "papers_failed")] += 1
            total_stats["statuses"].append(status)

        logger.info(
            f"Batch indexing complete: {total_stats['papers_processed']} papers, "
            f"{total_stats['total_chunks_indexed']} chunks indexed, "
            f"{total_stats['total_errors']} errors "
            f"(success={total_stats['papers_success']}, empty={total_stats['papers_empty']}, "
            f"failed_no_write={total_stats['papers_failed_no_write']}, "
            f"mixed={total_stats['papers_mixed_chunks']}, failed={total_stats['papers_failed']})"
        )

        return total_stats

    async def reindex_paper(self, arxiv_id: str, paper_data: Dict) -> Dict[str, object]:
        """Reindex a paper. Now identical to ``index_paper``: the stable ids
        overwrite the same documents and the post-bulk delete drops the stale
        ones, so no upfront delete is needed (D-003).

        :param arxiv_id: ArXiv ID of the paper
        :param paper_data: Updated paper data
        :returns: Indexing statistics
        """
        return await self.index_paper(paper_data)
