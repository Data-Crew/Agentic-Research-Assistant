"""OpenSearch chunk writes use stable ids; id listing and stale-delete helpers."""

from unittest.mock import MagicMock, patch

import pytest
from src.services.opensearch.client import OpenSearchClient


def make_client():
    """OpenSearchClient without __init__ (no real connection)."""
    client = OpenSearchClient.__new__(OpenSearchClient)
    client.index_name = "arxiv-papers-chunks"
    client.client = MagicMock()
    return client


def test_bulk_uses_chunk_id_as_document_id():
    client = make_client()
    chunks = [
        {"chunk_data": {"chunk_id": "1706.03762:0", "chunk_text": "a"}, "embedding": [0.1]},
        {"chunk_data": {"chunk_id": "1706.03762:1", "chunk_text": "b"}, "embedding": [0.2]},
    ]

    with patch("opensearchpy.helpers.bulk", return_value=(2, [])) as bulk_mock:
        result = client.bulk_index_chunks(chunks)

    assert result == {"success": 2, "failed": 0}
    actions = bulk_mock.call_args.args[1]
    assert [a["_id"] for a in actions] == ["1706.03762:0", "1706.03762:1"]
    assert all(a["_index"] == "arxiv-papers-chunks" for a in actions)
    # chunk_id stays in _source next to the embedding
    assert actions[0]["_source"]["chunk_id"] == "1706.03762:0"
    assert actions[0]["_source"]["embedding"] == [0.1]
    assert actions[1]["_source"]["chunk_id"] == "1706.03762:1"


def test_bulk_requires_chunk_id():
    client = make_client()
    chunks = [{"chunk_data": {"chunk_text": "a"}, "embedding": [0.1]}]

    with patch("opensearchpy.helpers.bulk") as bulk_mock:
        with pytest.raises(KeyError):
            client.bulk_index_chunks(chunks)
    bulk_mock.assert_not_called()


def test_get_chunk_ids_returns_ids_without_source():
    client = make_client()
    hits = [{"_id": "1706.03762:0"}, {"_id": "1706.03762:1"}, {"_id": "rand-old"}]

    with patch("opensearchpy.helpers.scan", return_value=iter(hits)) as scan_mock:
        ids = client.get_chunk_ids("1706.03762")

    assert ids == {"1706.03762:0", "1706.03762:1", "rand-old"}
    query = scan_mock.call_args.kwargs["query"]
    assert query["_source"] is False
    assert query["query"] == {"term": {"arxiv_id": "1706.03762"}}


def test_get_chunk_ids_returns_none_on_failure():
    client = make_client()

    with patch("opensearchpy.helpers.scan", side_effect=RuntimeError("boom")):
        assert client.get_chunk_ids("1706.03762") is None


def test_get_chunk_ids_empty_index_returns_empty_set():
    client = make_client()

    with patch("opensearchpy.helpers.scan", return_value=iter([])):
        assert client.get_chunk_ids("1706.03762") == set()


def test_delete_chunks_not_in_keeps_only_listed_ids():
    client = make_client()
    client.client.delete_by_query.return_value = {"deleted": 3}

    deleted = client.delete_chunks_not_in("1706.03762", keep_ids={"1706.03762:0", "1706.03762:1"})

    assert deleted == 3
    call = client.client.delete_by_query.call_args
    assert call.kwargs["index"] == "arxiv-papers-chunks"
    body = call.kwargs["body"]
    bool_query = body["query"]["bool"]
    assert bool_query["must"] == [{"term": {"arxiv_id": "1706.03762"}}]
    kept = bool_query["must_not"][0]["ids"]["values"]
    assert set(kept) == {"1706.03762:0", "1706.03762:1"}


def test_delete_chunks_not_in_raises_on_failure():
    client = make_client()
    client.client.delete_by_query.side_effect = RuntimeError("boom")

    with pytest.raises(RuntimeError):
        client.delete_chunks_not_in("1706.03762", keep_ids={"1706.03762:0"})
