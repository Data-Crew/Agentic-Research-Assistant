"""Indexer states are classified by reading chunk ids back, never by exceptions
or helpers.bulk counters (D-003, D-006)."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from src.schemas.indexing.models import ChunkMetadata, TextChunk
from src.services.indexing.hybrid_indexer import (
    STATUS_EMPTY,
    STATUS_FAILED,
    STATUS_FAILED_NO_WRITE,
    STATUS_MIXED_CHUNKS,
    STATUS_SUCCESS,
    HybridIndexingService,
)

ARXIV_ID = "1706.03762"


def make_chunks(n, arxiv_id=ARXIV_ID, page_start=None):
    return [
        TextChunk(
            text=f"chunk {i} text",
            metadata=ChunkMetadata(
                chunk_index=i,
                start_char=0,
                end_char=10,
                word_count=3,
                overlap_with_previous=0,
                overlap_with_next=0,
                section_title="Intro",
                page_start=page_start,
                page_end=page_start,
            ),
            arxiv_id=arxiv_id,
            paper_id="1",
        )
        for i in range(n)
    ]


def expected_ids(n, arxiv_id=ARXIV_ID):
    return {f"{arxiv_id}:{i}" for i in range(n)}


def make_paper(arxiv_id=ARXIV_ID):
    return {
        "id": "1",
        "arxiv_id": arxiv_id,
        "title": "Attention",
        "authors": ["Vaswani"],
        "abstract": "abs",
        "categories": ["cs.AI"],
        "domains": ["cs-ai"],
        "source": "arxiv",
        "pdf_url": "https://arxiv.org/pdf/1706.03762.pdf",
        "raw_text": "some text",
        "sections": None,
    }


def make_service(n_chunks=5, *, embed=None, id_reads=(), bulk=None, delete=None):
    """Service with mocked chunker, Jina client and OpenSearch client.

    :param embed: None -> n vectors; Exception instance -> embed_passages raises
    :param id_reads: sequence consumed by get_chunk_ids (set or None)
    :param bulk: dict result or Exception instance for bulk_index_chunks
    :param delete: None -> returns 0; Exception instance -> delete raises
    """
    chunker = MagicMock()
    chunker.chunk_paper.return_value = make_chunks(n_chunks)

    embeddings = MagicMock()
    embeddings.last_total_tokens = 4321
    if isinstance(embed, Exception):
        embeddings.embed_passages = AsyncMock(side_effect=embed)
    else:
        embeddings.embed_passages = AsyncMock(return_value=[[0.1, 0.2]] * n_chunks)

    opensearch = MagicMock()
    opensearch.get_chunk_ids = MagicMock(side_effect=list(id_reads))
    if isinstance(bulk, Exception):
        opensearch.bulk_index_chunks = MagicMock(side_effect=bulk)
    else:
        opensearch.bulk_index_chunks = MagicMock(return_value=bulk or {"success": n_chunks, "failed": 0})
    if isinstance(delete, Exception):
        opensearch.delete_chunks_not_in = MagicMock(side_effect=delete)
    else:
        opensearch.delete_chunks_not_in = MagicMock(return_value=delete or 0)

    return HybridIndexingService(chunker, embeddings, opensearch), opensearch, embeddings


@pytest.mark.asyncio
async def test_jina_failure_leaves_opensearch_untouched():
    """Jina fails: no bulk, no delete; the read-back shows the same ids."""
    old_ids = {"random-old-1", "random-old-2"}
    service, os_mock, _ = make_service(
        5,
        embed=RuntimeError("403 AUTHZ_INSUFFICIENT_BALANCE"),
        id_reads=[old_ids, old_ids],
    )

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_FAILED_NO_WRITE
    assert stats["errors"] == 1
    assert stats["chunks_indexed"] == 0
    assert stats["total_tokens"] == 4321
    os_mock.bulk_index_chunks.assert_not_called()
    os_mock.delete_chunks_not_in.assert_not_called()
    assert os_mock.get_chunk_ids.call_count == 2


@pytest.mark.asyncio
async def test_bulk_raising_before_write_is_failed_no_write():
    """Bulk raises without writing: delete is never called, ids unchanged."""
    service, os_mock, _ = make_service(
        5,
        id_reads=[set(), set()],
        bulk=RuntimeError("bulk exploded"),
    )

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_FAILED_NO_WRITE
    assert stats["errors"] == 1
    assert stats["chunks_indexed"] == 0
    os_mock.delete_chunks_not_in.assert_not_called()


@pytest.mark.asyncio
async def test_partial_bulk_is_mixed_chunks_not_success():
    """Bulk raises after writing 2 of 5: no delete, read shows the partial set."""
    before = {"random-old-1"}
    after = {"random-old-1", f"{ARXIV_ID}:0", f"{ARXIV_ID}:1"}
    service, os_mock, _ = make_service(
        5,
        id_reads=[before, after],
        bulk=RuntimeError("BulkIndexError after 2/5"),
    )

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_MIXED_CHUNKS
    assert stats["errors"] == 1
    assert stats["chunks_indexed"] == 0
    os_mock.delete_chunks_not_in.assert_not_called()


@pytest.mark.asyncio
async def test_incomplete_bulk_report_is_mixed_chunks():
    """helpers.bulk returns failures: still no delete; read decides."""
    before = set()
    after = {f"{ARXIV_ID}:0"}
    service, os_mock, _ = make_service(
        5,
        id_reads=[before, after],
        bulk={"success": 1, "failed": 4},
    )

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_MIXED_CHUNKS
    assert stats["errors"] == 1
    os_mock.delete_chunks_not_in.assert_not_called()


@pytest.mark.asyncio
async def test_reindex_same_ids_with_failed_bulk_is_not_success():
    """Revision with the same chunk count: the ids read back equal the expected
    set even if the bulk wrote nothing. A raised bulk must not be success, or a
    failed revision would be sealed with the old text (Devin Review, PR #5)."""
    same = expected_ids(5)
    service, os_mock, _ = make_service(5, id_reads=[same, same], bulk=RuntimeError("bulk down"))

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_MIXED_CHUNKS
    assert stats["errors"] == 1
    assert stats["chunks_indexed"] == 0
    os_mock.delete_chunks_not_in.assert_not_called()


@pytest.mark.asyncio
async def test_reindex_same_ids_with_reported_bulk_failures_is_not_success():
    same = expected_ids(5)
    service, os_mock, _ = make_service(5, id_reads=[same, same], bulk={"success": 2, "failed": 3})

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_MIXED_CHUNKS
    os_mock.delete_chunks_not_in.assert_not_called()


@pytest.mark.asyncio
async def test_reindex_same_ids_with_complete_bulk_is_success():
    same = expected_ids(5)
    service, _, _ = make_service(5, id_reads=[same, same], bulk={"success": 5, "failed": 0})

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_SUCCESS


@pytest.mark.asyncio
async def test_success_deletes_only_ids_outside_the_new_set():
    """Complete bulk: delete keeps exactly the new ids, old randoms go away."""
    before = {"rand-old-1", f"{ARXIV_ID}:7"}  # random id + stale stable id
    final = expected_ids(3)
    service, os_mock, _ = make_service(
        3,
        id_reads=[before, final],
        bulk={"success": 3, "failed": 0},
    )

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_SUCCESS
    assert stats["errors"] == 0
    assert stats["chunks_indexed"] == 3
    assert stats["chunks_created"] == 3
    assert stats["embeddings_generated"] == 3

    os_mock.delete_chunks_not_in.assert_called_once()
    _, kwargs = os_mock.delete_chunks_not_in.call_args
    assert kwargs["keep_ids"] == final

    bulk_arg = os_mock.bulk_index_chunks.call_args.args[0]
    assert [c["chunk_data"]["chunk_id"] for c in bulk_arg] == [f"{ARXIV_ID}:{i}" for i in range(3)]


@pytest.mark.asyncio
async def test_failed_post_bulk_delete_is_mixed_chunks():
    """Bulk complete but delete fails: old and new ids coexist -> mixed."""
    final = expected_ids(3) | {"rand-old-1"}
    service, os_mock, _ = make_service(
        3,
        id_reads=[set(), final],
        bulk={"success": 3, "failed": 0},
        delete=RuntimeError("delete_by_query failed"),
    )

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_MIXED_CHUNKS
    assert stats["errors"] == 1
    assert stats["chunks_indexed"] == 0
    os_mock.delete_chunks_not_in.assert_called_once()


@pytest.mark.asyncio
async def test_failed_readback_is_failed_not_success():
    """The post-bulk id read fails: status is failed even if bulk looked fine."""
    service, os_mock, _ = make_service(
        3,
        id_reads=[set(), None],
        bulk={"success": 3, "failed": 0},
    )

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_FAILED
    assert stats["errors"] == 1
    assert stats["chunks_indexed"] == 0


@pytest.mark.asyncio
async def test_failed_pre_bulk_read_skips_embedding():
    """Cannot read ids before bulk: abort before spending Jina tokens."""
    service, os_mock, embeddings = make_service(5, id_reads=[None])

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_FAILED
    assert stats["errors"] == 1
    embeddings.embed_passages.assert_not_called()
    os_mock.bulk_index_chunks.assert_not_called()


@pytest.mark.asyncio
async def test_empty_paper_is_not_a_failure_and_skips_io():
    """Chunker produces nothing: empty state, no Jina, no OpenSearch."""
    service, os_mock, embeddings = make_service(0, id_reads=[])

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_EMPTY
    assert stats["errors"] == 0
    embeddings.embed_passages.assert_not_called()
    os_mock.get_chunk_ids.assert_not_called()
    os_mock.bulk_index_chunks.assert_not_called()


@pytest.mark.asyncio
async def test_batch_aggregates_states_tokens_and_never_deletes_up_front():
    service, os_mock, _ = make_service(0)
    service.index_paper = AsyncMock(
        side_effect=[
            {
                "status": "success",
                "chunks_created": 3,
                "chunks_indexed": 3,
                "embeddings_generated": 3,
                "chunks_with_page_start": 2,
                "total_tokens": 100,
                "errors": 0,
            },
            {
                "status": "failed_no_write",
                "chunks_created": 5,
                "chunks_indexed": 0,
                "embeddings_generated": 0,
                "chunks_with_page_start": 0,
                "total_tokens": 50,
                "errors": 1,
            },
            {
                "status": "empty",
                "chunks_created": 0,
                "chunks_indexed": 0,
                "embeddings_generated": 0,
                "chunks_with_page_start": 0,
                "total_tokens": 0,
                "errors": 0,
            },
        ]
    )

    stats = await service.index_papers_batch([make_paper("a"), make_paper("b"), make_paper("c")], replace_existing=True)

    assert stats["papers_processed"] == 3
    assert stats["total_errors"] == 1
    assert stats["total_tokens"] == 150
    assert stats["total_chunks_indexed"] == 3
    assert stats["papers_success"] == 1
    assert stats["papers_failed_no_write"] == 1
    assert stats["papers_empty"] == 1
    assert stats["statuses"] == ["success", "failed_no_write", "empty"]
    os_mock.delete_paper_chunks.assert_not_called()


@pytest.mark.asyncio
async def test_chunker_error_is_failed_without_any_io():
    """A chunker exception is reported, not raised: no read, embed or write."""
    service, os_mock, embeddings = make_service(5)
    service.chunker.chunk_paper.side_effect = ValueError("malformed sections")

    stats = await service.index_paper(make_paper())

    assert stats["status"] == STATUS_FAILED
    assert stats["errors"] == 1
    assert stats["total_tokens"] == 0
    embeddings.embed_passages.assert_not_called()
    os_mock.get_chunk_ids.assert_not_called()
    os_mock.bulk_index_chunks.assert_not_called()
    os_mock.delete_chunks_not_in.assert_not_called()


@pytest.mark.asyncio
async def test_bad_field_after_embedding_is_failed_no_write_with_tokens():
    """Building the documents fails after Jina answered: nothing is written,
    the state is read back, and the billed tokens are still reported."""
    old_ids = {"random-old-1"}
    service, os_mock, _ = make_service(3, id_reads=[old_ids, old_ids])
    paper = make_paper()
    paper["authors"] = ["Vaswani", 42]  # ", ".join raises TypeError

    stats = await service.index_paper(paper)

    assert stats["status"] == STATUS_FAILED_NO_WRITE
    assert stats["errors"] == 1
    assert stats["total_tokens"] == 4321
    os_mock.bulk_index_chunks.assert_not_called()
    os_mock.delete_chunks_not_in.assert_not_called()


@pytest.mark.asyncio
async def test_batch_continues_after_a_paper_raises():
    """One paper raising must not stop the rest of the batch."""
    service, _, _ = make_service(0)
    ok = {
        "status": "success",
        "chunks_created": 2,
        "chunks_indexed": 2,
        "embeddings_generated": 2,
        "chunks_with_page_start": 2,
        "total_tokens": 10,
        "errors": 0,
    }
    service.index_paper = AsyncMock(side_effect=[RuntimeError("boom"), ok])

    stats = await service.index_papers_batch([make_paper("a"), make_paper("b")])

    assert stats["papers_processed"] == 2
    assert stats["statuses"] == [STATUS_FAILED, STATUS_SUCCESS]
    assert stats["papers_failed"] == 1
    assert stats["total_errors"] == 1
    assert stats["total_chunks_indexed"] == 2


@pytest.mark.asyncio
async def test_reindex_paper_is_index_paper():
    service, _, _ = make_service(0)
    service.index_paper = AsyncMock(return_value={"status": "success"})

    out = await service.reindex_paper("x", make_paper())

    service.index_paper.assert_awaited_once()
    assert out["status"] == "success"
