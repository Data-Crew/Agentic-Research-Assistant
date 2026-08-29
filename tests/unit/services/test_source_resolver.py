"""Tests for source_resolver citation helper."""

import pytest
from src.services.source_resolver import looks_like_arxiv, resolve_pdf_source


def test_looks_like_arxiv():
    assert looks_like_arxiv("1706.03762")
    assert looks_like_arxiv("1706.03762v1")
    assert looks_like_arxiv("cs.AI/0601123")
    assert not looks_like_arxiv("ye-2009-ipu")
    assert not looks_like_arxiv("irs:p596-2025")
    assert not looks_like_arxiv("")


def test_resolve_pdf_source_prefers_stored_pdf_url():
    assert resolve_pdf_source("1706.03762", pdf_url="file:///tmp/x.pdf") == "file:///tmp/x.pdf"


def test_resolve_pdf_source_uses_arxiv_for_arxiv_ids():
    assert resolve_pdf_source("1706.03762v2") == "https://arxiv.org/pdf/1706.03762.pdf"
    assert resolve_pdf_source("cs/0601123v1") == "https://arxiv.org/pdf/cs/0601123.pdf"


def test_resolve_pdf_source_falls_back_to_title_id_for_non_arxiv():
    assert resolve_pdf_source("ye-2009-ipu", title="Ye 2009 IPU") == "Ye 2009 IPU (ye-2009-ipu)"
    assert resolve_pdf_source("irs:p596-2025", title="Pub 596") == "Pub 596 (irs:p596-2025)"


def test_resolve_pdf_source_returns_id_when_no_title():
    assert resolve_pdf_source("foo-bar") == "foo-bar"
