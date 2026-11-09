"""Page backfill planning: arXiv papers in a domain, not local uploads."""

import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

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
