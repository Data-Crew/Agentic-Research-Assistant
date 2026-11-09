"""Indexing copies the document origin onto each chunk."""

from unittest.mock import AsyncMock, MagicMock

import pytest
from src.schemas.indexing.models import ChunkMetadata, TextChunk
from src.services.indexing.hybrid_indexer import HybridIndexingService


@pytest.mark.asyncio
async def test_index_paper_writes_source_on_the_chunk():
    chunk = TextChunk(
        text="a passage",
        metadata=ChunkMetadata(
            chunk_index=0,
            start_char=0,
            end_char=9,
            word_count=2,
            overlap_with_previous=0,
            overlap_with_next=0,
            section_title="Intro",
            page_start=1,
            page_end=1,
        ),
        arxiv_id="1706.03762",
        paper_id="1",
    )
    chunker = MagicMock()
    chunker.chunk_paper.return_value = [chunk]
    embeddings = MagicMock()
    embeddings.last_total_tokens = 10
    embeddings.embed_passages = AsyncMock(return_value=[[0.1, 0.2]])
    opensearch = MagicMock()
    opensearch.get_chunk_ids = MagicMock(side_effect=[set(), {"1706.03762:0"}])
    opensearch.bulk_index_chunks.return_value = {"success": 1, "failed": 0}
    opensearch.delete_chunks_not_in.return_value = 0

    service = HybridIndexingService(chunker, embeddings, opensearch)
    stats = await service.index_paper(
        {
            "id": "1",
            "arxiv_id": "1706.03762",
            "title": "Attention",
            "authors": ["Vaswani"],
            "abstract": "abs",
            "categories": ["cs.AI"],
            "domains": ["cs-ai"],
            "source": "arxiv",
            "pdf_url": "https://arxiv.org/pdf/1706.03762.pdf",
            "raw_text": "a passage",
        }
    )

    assert stats["status"] == "success"
    chunk_data = opensearch.bulk_index_chunks.call_args.args[0][0]["chunk_data"]
    assert chunk_data["source"] == "arxiv"
    assert chunk_data["pdf_url"] == "https://arxiv.org/pdf/1706.03762.pdf"
    assert chunk_data["chunk_id"] == "1706.03762:0"
