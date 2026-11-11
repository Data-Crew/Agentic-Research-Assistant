"""Page backfill planning: arXiv papers in a domain, not local uploads."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest
from src.services.arxiv.source import plan_backfill, resolved_source

_spec = importlib.util.spec_from_file_location(
    "backfill_pages",
    Path(__file__).resolve().parents[3] / "tools" / "backfill_pages.py",
)
backfill_pages = importlib.util.module_from_spec(_spec)
sys.modules["backfill_pages"] = backfill_pages
_spec.loader.exec_module(backfill_pages)


def _paper(**kwargs):
    defaults = dict(
        arxiv_id="1706.03762",
        title="Attention",
        authors=["Vaswani"],
        abstract="abs",
        categories=["cs.AI"],
        domains=["synthetic-population"],
        published_date=None,
        pdf_url="https://arxiv.org/pdf/1706.03762.pdf",
        source="arxiv",
        sections=[{"title": "Intro", "content": "text"}],
    )
    defaults.update(kwargs)
    return SimpleNamespace(**defaults)


def test_resolved_source_keeps_an_explicit_value():
    assert resolved_source("local", "https://arxiv.org/pdf/1706.03762.pdf") == "local"
    assert resolved_source("arxiv", "file:///tmp/p596.pdf") == "arxiv"


def test_resolved_source_infers_only_when_empty():
    assert resolved_source(None, "https://arxiv.org/pdf/1706.03762.pdf") == "arxiv"
    assert resolved_source(None, "file:///tmp/ye.pdf") == "local"
    assert resolved_source("", "https://export.arxiv.org/pdf/1.pdf") == "arxiv"


def test_dry_run_plan_keeps_arxiv_skips_local_and_paged():
    papers = [
        _paper(),
        _paper(
            arxiv_id="ye-2009-ipu",
            title="Ye 2009",
            pdf_url="file:///data/ye.pdf",
            source="local",
        ),
        _paper(
            arxiv_id="2301.00001",
            sections=[{"title": "Intro", "content": "text", "page_start": 2, "page_end": 3}],
        ),
        _paper(arxiv_id="9999.00001", domains=["cs-ai"]),
    ]
    plan = {item["arxiv_id"]: item["action"] for item in backfill_pages.select_papers(papers, ["synthetic-population"])}
    assert plan["1706.03762"] == "reparse"
    assert plan["ye-2009-ipu"] == "skip_local"
    assert plan["2301.00001"] == "skip_has_pages"
    assert "9999.00001" not in plan


def test_plan_backfill_does_not_download_a_local_file_in_the_same_domain():
    assert (
        plan_backfill(
            source="local",
            pdf_url="file:///data/ye.pdf",
            domains=["synthetic-population"],
            sections=[],
            requested_domains=["synthetic-population"],
        )
        == "skip_local"
    )


# --- Postgres pages are not enough: OpenSearch decides (Devin Review, PR #3) ---

PAGED = [{"title": "Intro", "content": "text", "page_start": 2, "page_end": 3}]


def _plan(chunks_have_page):
    return plan_backfill(
        source="arxiv",
        pdf_url="https://arxiv.org/pdf/2301.00001",
        domains=["cs-ai"],
        sections=PAGED,
        requested_domains=["cs-ai"],
        chunks_have_page=chunks_have_page,
    )


def test_paged_sections_but_no_paged_chunk_is_reparsed():
    """A failed index left pages in Postgres only: the paper must come back."""
    assert _plan(False) == "reparse"


def test_paged_sections_and_a_paged_chunk_is_skipped():
    """At least one chunk with a page: partial pages are not re-embedded each run."""
    assert _plan(True) == "skip_has_pages"


def test_unknown_chunk_pages_keep_the_old_skip():
    assert _plan(None) == "skip_has_pages"


def test_select_papers_checks_opensearch_only_for_paged_papers():
    papers = [
        _paper(arxiv_id="no-pages"),
        _paper(arxiv_id="lost-index", sections=PAGED),
        _paper(arxiv_id="indexed", sections=PAGED),
        _paper(arxiv_id="unreadable", sections=PAGED),
    ]
    counts = {"lost-index": 0, "indexed": 7, "unreadable": None}
    asked = []

    def counter(arxiv_id):
        asked.append(arxiv_id)
        return counts[arxiv_id]

    plan = {
        item["arxiv_id"]: item for item in backfill_pages.select_papers(papers, ["synthetic-population"], page_counter=counter)
    }

    assert sorted(asked) == ["indexed", "lost-index", "unreadable"]
    assert plan["no-pages"]["action"] == "reparse"
    assert plan["lost-index"]["action"] == "reparse"
    assert plan["indexed"]["action"] == "skip_has_pages"
    assert plan["unreadable"]["action"] == "skip_has_pages"
    assert plan["unreadable"]["page_check_failed"] is True
    assert plan["indexed"]["page_check_failed"] is False


def _wire_run(monkeypatch, papers, page_counts, index_statuses, parsed=None):
    from datetime import datetime
    from unittest.mock import AsyncMock, MagicMock

    database = MagicMock()
    database.get_session.return_value.__enter__.return_value = MagicMock()
    repo = MagicMock()
    repo.get_all.return_value = papers
    repo.upsert.side_effect = lambda create: SimpleNamespace(id="uuid", **create.model_dump())

    os_client = MagicMock()
    os_client.index_name = "arxiv-papers-chunks"

    def count(index, body):
        arxiv_id = body["query"]["bool"]["filter"][0]["term"]["arxiv_id"]
        value = page_counts.get(arxiv_id)
        if value is None:
            raise RuntimeError("opensearch down")
        return {"count": value}

    os_client.client.count.side_effect = count

    indexing = MagicMock()
    indexing.index_papers_batch = AsyncMock(side_effect=[{"statuses": [s]} for s in index_statuses])

    monkeypatch.setattr("src.db.factory.make_database", lambda: database)
    monkeypatch.setattr("src.services.arxiv.factory.make_arxiv_client", lambda: MagicMock())
    monkeypatch.setattr("src.services.opensearch.factory.make_opensearch_client_fresh", lambda: os_client)
    monkeypatch.setattr("src.services.pdf_parser.parser.PDFParserService", lambda **kw: MagicMock())
    monkeypatch.setattr(backfill_pages, "PaperRepository", lambda session: repo)
    monkeypatch.setattr(backfill_pages, "make_hybrid_indexing_service", lambda: indexing)
    monkeypatch.setattr(
        backfill_pages,
        "reparse_one",
        AsyncMock(return_value=parsed or {"raw_text": "text", "sections": PAGED}),
    )
    for paper in papers:
        paper.published_date = datetime(2026, 6, 1)
    return indexing


def _args(*extra):
    return backfill_pages.build_parser().parse_args(["--domains", "synthetic-population", *extra])


@pytest.mark.asyncio
async def test_index_failure_is_counted_and_exits_nonzero(monkeypatch, capsys):
    """The indexer returns a failure state instead of raising: not 'indexed'."""
    papers = [_paper(arxiv_id="a"), _paper(arxiv_id="b")]
    indexing = _wire_run(monkeypatch, papers, {}, ["failed_no_write", "success"])

    rc = await backfill_pages.run(_args("--no-dry-run"))

    out = capsys.readouterr().out
    assert rc == 1
    assert indexing.index_papers_batch.await_count == 2
    assert "indexed=1 skipped=0 failed=1" in out
    assert "a (failed_no_write)" in out


@pytest.mark.asyncio
async def test_all_success_exits_zero(monkeypatch, capsys):
    papers = [_paper(arxiv_id="a")]
    _wire_run(monkeypatch, papers, {}, ["success"])

    rc = await backfill_pages.run(_args("--no-dry-run"))

    assert rc == 0
    assert "indexed=1 skipped=0 failed=0" in capsys.readouterr().out


@pytest.mark.asyncio
async def test_dry_run_reparses_a_lost_index_and_reports_unreadable(monkeypatch, capsys):
    papers = [_paper(arxiv_id="lost", sections=PAGED), _paper(arxiv_id="unreadable", sections=PAGED)]
    indexing = _wire_run(monkeypatch, papers, {"lost": 0}, [])

    rc = await backfill_pages.run(_args())

    out = capsys.readouterr().out
    assert rc == 1
    indexing.index_papers_batch.assert_not_called()
    assert "reparse\tlost" in out
    assert "reparse=1 skip_local=0 skip_has_pages=1" in out
    assert "page_check_failed: 1 paper(s)" in out
