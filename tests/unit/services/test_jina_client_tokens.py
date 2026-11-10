"""embed_passages returns only vectors; billed tokens live on last_total_tokens."""

from unittest.mock import AsyncMock, MagicMock

import httpx
import pytest
from src.services.embeddings.jina_client import JinaEmbeddingsClient


def make_client():
    return JinaEmbeddingsClient(api_key="test-key")


def ok_response(total_tokens: int, n_embeddings: int):
    response = MagicMock()
    response.raise_for_status = MagicMock()
    response.json.return_value = {
        "model": "jina-embeddings-v3",
        "object": "list",
        "usage": {"total_tokens": total_tokens, "prompt_tokens": total_tokens},
        "data": [{"embedding": [0.1] * 4, "index": i} for i in range(n_embeddings)],
    }
    return response


@pytest.mark.asyncio
async def test_embed_passages_returns_vectors_and_sums_tokens():
    client = make_client()
    try:
        client.client.post = AsyncMock(side_effect=[ok_response(100, 2), ok_response(50, 1)])

        vectors = await client.embed_passages(["a", "b", "c"], batch_size=2)

        assert vectors == [[0.1] * 4] * 3
        assert client.last_total_tokens == 150
        assert client.client.post.await_count == 2
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_embed_passages_keeps_tokens_of_answered_batches_on_error():
    """Second batch fails: tokens from the first (200) batch are preserved."""
    client = make_client()
    try:
        bad_response = MagicMock()
        bad_response.raise_for_status.side_effect = httpx.ConnectError("boom")
        client.client.post = AsyncMock(side_effect=[ok_response(100, 1), bad_response])

        with pytest.raises(httpx.HTTPError):
            await client.embed_passages(["a", "b"], batch_size=1)

        assert client.last_total_tokens == 100
    finally:
        await client.close()


@pytest.mark.asyncio
async def test_embed_passages_resets_tokens_each_call():
    client = make_client()
    try:
        client.client.post = AsyncMock(return_value=ok_response(10, 1))

        await client.embed_passages(["a"], batch_size=1)
        assert client.last_total_tokens == 10

        client.client.post = AsyncMock(return_value=ok_response(7, 1))
        await client.embed_passages(["b"], batch_size=1)
        assert client.last_total_tokens == 7
    finally:
        await client.close()
