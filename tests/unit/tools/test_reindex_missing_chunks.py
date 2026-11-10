"""Selector and dry-run safety for tools/reindex_missing_chunks.py."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
_spec = importlib.util.spec_from_file_location(
    "reindex_missing_chunks",
    REPO_ROOT / "tools" / "reindex_missing_chunks.py",
)
reindex = importlib.util.module_from_spec(_spec)
sys.modules["reindex_missing_chunks"] = reindex
_spec.loader.exec_module(reindex)


def _paper(arxiv_id="1706.03762", raw_text="some text", sections=None):
    return {
        "id": "1",
        "arxiv_id": arxiv_id,
        "title": "Attention",
        "authors": ["Vaswani"],
        "abstract": "abs",
        "categories": ["cs.AI"],
        "domains": ["cs-ai"],
        "source": "arxiv",
        "published_date": None,
        "pdf_url": "https://arxiv.org/pdf/1706.03762.pdf",
        "raw_text": raw_text,
        "sections": sections,
    }


def _chunker(n):
    chunker = MagicMock()
    chunker.chunk_paper.return_value = [object()] * n
    return chunker


def _stored_paper(arxiv_id, raw_text="some text", sections=None):
    return SimpleNamespace(
        id="p1",
        arxiv_id=arxiv_id,
        title="Attention",
        authors=["Vaswani"],
        abstract="abs",
        categories=["cs.AI"],
        domains=["cs-ai"],
        source="arxiv",
        published_date=None,
        pdf_url="https://arxiv.org/pdf/1706.03762.pdf",
        raw_text=raw_text,
        sections=sections,
    )


def _wire_run(monkeypatch, papers, chunk_ids_map, indexing_stats=None):
    """Patch the script's IO: Postgres rows, OpenSearch id reads, indexing."""
    database = MagicMock()
    database.get_session.return_value.__enter__.return_value = MagicMock()
    repo = MagicMock()
    repo.get_all.return_value = papers

    os_client = MagicMock()
    os_client.get_chunk_ids.side_effect = lambda arxiv_id: chunk_ids_map.get(arxiv_id)

    indexing = MagicMock()
    indexing.index_paper = AsyncMock(side_effect=indexing_stats or [])
    indexing.opensearch_client.setup_indices = MagicMock()

    monkeypatch.setattr(reindex, "make_database", lambda: database)
    monkeypatch.setattr(reindex, "PaperRepository", lambda session: repo)
    monkeypatch.setattr(reindex, "make_opensearch_client_fresh", lambda: os_client)
    monkeypatch.setattr(reindex, "_make_chunker", lambda: _chunker(0))
    monkeypatch.setattr(reindex, "make_hybrid_indexing_service", lambda: indexing)
    return os_client, indexing


# --- stable id detection -------------------------------------------------


def test_is_stable_chunk_id():
    assert reindex.is_stable_chunk_id("1706.03762", "1706.03762:0")
    assert reindex.is_stable_chunk_id("1706.03762", "1706.03762:12")
    assert reindex.is_stable_chunk_id("irs:p596-2025", "irs:p596-2025:3")
    assert not reindex.is_stable_chunk_id("1706.03762", "random-auto-id")
    assert not reindex.is_stable_chunk_id("1706.03762", "1706.03762:")
    assert not reindex.is_stable_chunk_id("1706.03762", "1706.03762:x")
    assert not reindex.is_stable_chunk_id("1706.03762", "other-id:1")


def test_paper_has_text():
    assert not reindex.paper_has_text(_paper(raw_text="   ", sections=[]))
    assert not reindex.paper_has_text(_paper(raw_text=None, sections=None))
    assert reindex.paper_has_text(_paper(raw_text="text"))
    assert reindex.paper_has_text(_paper(raw_text=None, sections=[{"title": "s", "content": "c"}]))


# --- selector buckets ------------------------------------------------------


def test_zero_chunks_with_text_goes_to_index():
    bucket, _ = reindex.classify_os_state(_paper(), set(), _chunker(3))
    assert bucket == reindex.BUCKET_TO_INDEX


def test_unreadable_ids_is_error_not_index():
    bucket, _ = reindex.classify_os_state(_paper(), None, _chunker(3))
    assert bucket == reindex.BUCKET_ERROR


def test_all_random_ids_skip_has_chunks():
    """Papers already indexed with random ids and valid embeddings: no re-embed."""
    bucket, detail = reindex.classify_os_state(_paper(), {"auto1", "auto2", "auto3"}, _chunker(3))
    assert bucket == reindex.BUCKET_SKIP_HAS_CHUNKS
    assert "random" in detail


def test_complete_stable_ids_are_already_recovered():
    ids = {"1706.03762:0", "1706.03762:1"}
    bucket, _ = reindex.classify_os_state(_paper(), ids, _chunker(2))
    assert bucket == reindex.BUCKET_ALREADY_RECOVERED


def test_mixed_stable_and_random_ids_retry():
    """A paper mid-recovery (stable + leftover random ids) re-enters the batch."""
    ids = {"1706.03762:0", "1706.03762:1", "auto-old"}
    bucket, _ = reindex.classify_os_state(_paper(), ids, _chunker(2))
    assert bucket == reindex.BUCKET_TO_INDEX


def test_stable_ids_not_matching_rechunk_retry():
    """Stable ids present but not the expected set: mixed-chunk retry."""
    bucket, _ = reindex.classify_os_state(_paper(), {"1706.03762:0"}, _chunker(2))
    assert bucket == reindex.BUCKET_TO_INDEX


def test_build_plan_skips_no_text_without_touching_opensearch():
    papers = [_paper(raw_text="", sections=[])]
    get_ids = MagicMock(return_value=set())

    plan = reindex.build_plan(papers, get_ids, _chunker(1))

    assert plan[0]["bucket"] == reindex.BUCKET_SKIP_NO_TEXT
    get_ids.assert_not_called()


# --- run(): dry-run safety, limit, stop-on-error ----------------------------


@pytest.mark.asyncio
async def test_dry_run_reads_but_never_calls_jina_or_writes(monkeypatch, capsys):
    papers = [
        _stored_paper("1706.03762"),
        _stored_paper("no-text-1", raw_text=None, sections=[]),
    ]
    os_client, indexing = _wire_run(monkeypatch, papers, {"1706.03762": set()})

    args = reindex.build_parser().parse_args([])
    assert args.dry_run is True
    rc = await reindex.run(args)

    assert rc == 0
    indexing.index_paper.assert_not_called()
    # the only OpenSearch calls are id reads
    assert {c[0] for c in os_client.mock_calls} <= {"get_chunk_ids"}
    out = capsys.readouterr().out
    assert "to_index" in out
    assert "skip_no_text" in out
    assert "selected=1" in out


@pytest.mark.asyncio
async def test_dry_run_with_unreadable_paper_exits_nonzero(monkeypatch, capsys):
    """A paper whose ids cannot be read is not evaluated: dry-run must not exit 0."""
    papers = [_stored_paper("1706.03762"), _stored_paper("2401.00001")]
    # 2401.00001 is missing from the map -> get_chunk_ids returns None
    _, indexing = _wire_run(monkeypatch, papers, {"1706.03762": set()})

    rc = await reindex.run(reindex.build_parser().parse_args([]))

    assert rc == 1
    indexing.index_paper.assert_not_called()
    out = capsys.readouterr().out
    assert "error=1" in out
    assert "unread: 1 paper(s)" in out
    assert "2401.00001" in out


@pytest.mark.asyncio
async def test_no_dry_run_indexes_others_but_exits_nonzero_on_unreadable(monkeypatch, capsys):
    """Readable papers are still indexed; the unread one turns the exit code to 1."""
    papers = [_stored_paper("1706.03762"), _stored_paper("2401.00001")]
    _, indexing = _wire_run(
        monkeypatch,
        papers,
        {"1706.03762": set()},
        indexing_stats=[
            {"status": "success", "chunks_indexed": 4, "chunks_with_page_start": 4, "total_tokens": 4000, "errors": 0},
        ],
    )

    rc = await reindex.run(reindex.build_parser().parse_args(["--no-dry-run"]))

    assert rc == 1
    assert indexing.index_paper.await_count == 1
    out = capsys.readouterr().out
    assert "done: papers=1" in out
    assert "unread: 1 paper(s)" in out


@pytest.mark.asyncio
async def test_only_unreadable_papers_exits_nonzero_without_indexing(monkeypatch, capsys):
    """Nothing selected because every read failed: still not a success."""
    papers = [_stored_paper("1706.03762")]
    _, indexing = _wire_run(monkeypatch, papers, {})

    rc = await reindex.run(reindex.build_parser().parse_args(["--no-dry-run"]))

    assert rc == 1
    indexing.index_paper.assert_not_called()
    assert "unread: 1 paper(s)" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_no_dry_run_indexes_selected_and_reports_tokens(monkeypatch, capsys):
    papers = [_stored_paper("1706.03762"), _stored_paper("2401.00001")]
    _, indexing = _wire_run(
        monkeypatch,
        papers,
        {"1706.03762": set(), "2401.00001": set()},
        indexing_stats=[
            {"status": "success", "chunks_indexed": 4, "chunks_with_page_start": 3, "total_tokens": 4000, "errors": 0},
            {"status": "success", "chunks_indexed": 2, "chunks_with_page_start": 2, "total_tokens": 2000, "errors": 0},
        ],
    )

    args = reindex.build_parser().parse_args(["--no-dry-run"])
    rc = await reindex.run(args)

    assert rc == 0
    assert indexing.index_paper.await_count == 2
    out = capsys.readouterr().out
    assert "tokens_per_chunk" in out
    assert "total_tokens=6000" in out


@pytest.mark.asyncio
async def test_limit_caps_indexed_not_scanned(monkeypatch):
    papers = [_stored_paper("1706.03762"), _stored_paper("2401.00001")]
    _, indexing = _wire_run(
        monkeypatch,
        papers,
        {"1706.03762": set(), "2401.00001": set()},
        indexing_stats=[
            {"status": "success", "chunks_indexed": 1, "chunks_with_page_start": 1, "total_tokens": 100, "errors": 0},
        ],
    )

    args = reindex.build_parser().parse_args(["--no-dry-run", "--limit", "1"])
    rc = await reindex.run(args)

    assert rc == 0
    assert indexing.index_paper.await_count == 1
    # both papers were still scanned and classified
    first_call_paper = indexing.index_paper.await_args_list[0].args[0]
    assert first_call_paper["arxiv_id"] == "1706.03762"


@pytest.mark.asyncio
async def test_no_dry_run_stops_on_first_mixed_chunks(monkeypatch, capsys):
    papers = [
        _stored_paper("1706.03762"),
        _stored_paper("2401.00001"),
        _stored_paper("2402.00002"),
    ]
    _, indexing = _wire_run(
        monkeypatch,
        papers,
        {aid: set() for aid in ("1706.03762", "2401.00001", "2402.00002")},
        indexing_stats=[
            {"status": "success", "chunks_indexed": 2, "chunks_with_page_start": 2, "total_tokens": 2000, "errors": 0},
            {"status": "mixed_chunks", "chunks_indexed": 0, "chunks_with_page_start": 0, "total_tokens": 1500, "errors": 1},
            {"status": "success", "chunks_indexed": 9, "chunks_with_page_start": 9, "total_tokens": 9000, "errors": 0},
        ],
    )

    args = reindex.build_parser().parse_args(["--no-dry-run"])
    rc = await reindex.run(args)

    assert rc == 1
    # stopped after the mixed paper: the third was never indexed
    assert indexing.index_paper.await_count == 2
    out = capsys.readouterr().out
    assert "total_tokens=3500" in out
    assert "tokens_per_chunk" in out


@pytest.mark.asyncio
async def test_no_dry_run_stops_on_failed_no_write(monkeypatch):
    papers = [_stored_paper("1706.03762"), _stored_paper("2401.00001")]
    _, indexing = _wire_run(
        monkeypatch,
        papers,
        {"1706.03762": set(), "2401.00001": set()},
        indexing_stats=[
            {"status": "failed_no_write", "chunks_indexed": 0, "chunks_with_page_start": 0, "total_tokens": 500, "errors": 1},
        ],
    )

    args = reindex.build_parser().parse_args(["--no-dry-run"])
    rc = await reindex.run(args)

    assert rc == 1
    assert indexing.index_paper.await_count == 1
