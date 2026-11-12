"""Unit tests for tools/ingest_local.py file selection and validation."""

import argparse
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
TOOLS_DIR = REPO_ROOT / "tools"

if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

_spec = importlib.util.spec_from_file_location("ingest_local", TOOLS_DIR / "ingest_local.py")
ingest_local = importlib.util.module_from_spec(_spec)
sys.modules["ingest_local"] = ingest_local
_spec.loader.exec_module(ingest_local)


def test_slugify_removes_punctuation_and_spaces():
    assert ingest_local.slugify("Ye_2009_IPU") == "ye-2009-ipu"
    assert ingest_local.slugify("Methodology to match distributions") == "methodology-to-match-distributions"
    assert ingest_local.slugify("p596") == "p596"


def test_derive_doc_id_scientific():
    assert ingest_local.derive_doc_id(Path("/foo/Ye_2009_IPU.pdf"), "scientific", ["synthetic-population"]) == "ye-2009-ipu"


def test_derive_doc_id_operational_irs():
    assert ingest_local.derive_doc_id(Path("/foo/p596.pdf"), "operational", ["irs-2025"]) == "irs:p596"


def test_derive_authors_defaults():
    assert ingest_local.derive_authors("scientific", ["synthetic-population"]) == ["unknown"]
    assert ingest_local.derive_authors("operational", ["irs-2025"]) == ["IRS"]


def test_resolve_max_pages_operational_defaults_to_at_least_50():
    assert ingest_local.resolve_max_pages("operational", None) >= 50


def test_resolve_max_pages_scientific_uses_settings_or_override():
    assert ingest_local.resolve_max_pages("scientific", 7) == 7


def test_validate_args_refuses_missing_profile():
    args = argparse.Namespace(profile=None, domains=["synthetic-population"], pdf=["x.pdf"], dir=[], doc_id=None)
    with pytest.raises(SystemExit):
        ingest_local.validate_args(args)


def test_validate_args_refuses_missing_domains():
    args = argparse.Namespace(profile="scientific", domains=None, pdf=["x.pdf"], dir=[], doc_id=None)
    with pytest.raises(SystemExit):
        ingest_local.validate_args(args)


def test_validate_args_refuses_operational_lookalike_under_scientific():
    args = argparse.Namespace(profile="scientific", domains=["irs-2025"], pdf=["x.pdf"], dir=[], doc_id=None)
    with pytest.raises(SystemExit):
        ingest_local.validate_args(args)


def test_validate_args_refuses_scientific_domain_under_operational():
    args = argparse.Namespace(profile="operational", domains=["synthetic-population"], pdf=["x.pdf"], dir=[], doc_id=None)
    with pytest.raises(SystemExit):
        ingest_local.validate_args(args)


def test_validate_args_allows_valid_scientific():
    args = argparse.Namespace(profile="scientific", domains=["synthetic-population"], pdf=["x.pdf"], dir=[], doc_id=None)
    ingest_local.validate_args(args)  # does not raise


def test_profile_choices_come_from_family_directory_profiles(monkeypatch):
    """The CLI --profile choices are the same list the directory DAG walks."""
    assert ingest_local.FAMILY_DIRECTORY_PROFILES == ("scientific", "operational")
    for profile in ingest_local.FAMILY_DIRECTORY_PROFILES:
        monkeypatch.setattr(sys, "argv", ["ingest_local.py", "--profile", profile])
        assert ingest_local.parse_args().profile == profile
    monkeypatch.setattr(sys, "argv", ["ingest_local.py", "--profile", "bogus"])
    with pytest.raises(SystemExit):
        ingest_local.parse_args()


def test_collect_files_include_and_exclude(tmp_path):
    d = tmp_path / "docs"
    d.mkdir()
    (d / "p596.pdf").write_text("p")
    (d / "p17.pdf").write_text("q")
    (d / "p596_draft.pdf").write_text("r")
    (d / "other.txt").write_text("not a pdf")

    args = SimpleNamespace(
        dir=[str(d)],
        pdf=[],
        include=["p596.pdf", "p17.pdf", "p596_draft.pdf"],
        exclude=["*draft*"],
        recursive=False,
    )
    rows = ingest_local.collect_files(args)
    selected = [p for p, reason in rows if not reason]
    skipped = [reason for _, reason in rows if reason]

    assert len(selected) == 2
    assert {p.name for p in selected} == {"p596.pdf", "p17.pdf"}
    assert any("excluded" in s for s in skipped)
    assert not any(p.name == "other.txt" for p in selected)


def test_collect_files_pdf_arg_deduplicates(tmp_path):
    p = tmp_path / "a.pdf"
    p.write_text("a")
    args = SimpleNamespace(dir=[], pdf=[str(p), str(p)], include=[], exclude=[], recursive=False)
    rows = ingest_local.collect_files(args)
    selected = [p for p, reason in rows if not reason]
    assert len(selected) == 1


# --- index status from the read-back state (D-003, D-006) -------------------


def test_index_result_status_maps_only_success_to_indexed():
    assert ingest_local.index_result_status("success") == "indexed"
    assert ingest_local.index_result_status("mixed_chunks") == "chunks_mixtos"
    for state in ("failed_no_write", "failed", "empty", None):
        assert ingest_local.index_result_status(state) == "index_failed"


def test_failing_results_flags_non_success_statuses():
    results = [
        {"status": "indexed"},
        {"status": "chunks_mixtos"},
        {"status": "stored_only"},
        {"status": "index_failed"},
        {"status": "parse_error"},
    ]
    assert [r["status"] for r in ingest_local.failing_results(results)] == ["chunks_mixtos", "index_failed"]


def _ingest_args(**overrides):
    base = dict(
        title=None,
        authors=None,
        abstract=None,
        published_date=None,
        max_pages=None,
        skip_index=False,
    )
    base.update(overrides)
    return SimpleNamespace(**base)


def _mock_storage(monkeypatch):
    stored = SimpleNamespace(id="abc-123", domains=["synthetic-population", "doc"])
    repo = MagicMock()
    repo.upsert.return_value = stored
    database = MagicMock()
    database.get_session.return_value.__enter__.return_value = MagicMock()
    monkeypatch.setattr(ingest_local, "make_database", lambda: database)
    monkeypatch.setattr(ingest_local, "PaperRepository", lambda session: repo)
    return repo


@pytest.mark.asyncio
async def test_skip_index_returns_doc_path_not_pdf_path(tmp_path, monkeypatch):
    """Regression: the --skip-index branch referenced an undefined pdf_path."""
    md = tmp_path / "doc.md"
    md.write_text("# Title\n\nSome substantial content for the parser.\n")
    _mock_storage(monkeypatch)

    result = await ingest_local.parse_and_index(md, "doc", "scientific", ["synthetic-population"], _ingest_args(skip_index=True))

    assert result["status"] == "stored_only"
    assert result["path"] == str(md)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "state,expected_status",
    [
        ("success", "indexed"),
        ("mixed_chunks", "chunks_mixtos"),
        ("failed_no_write", "index_failed"),
        ("failed", "index_failed"),
        ("empty", "index_failed"),
    ],
)
async def test_indexed_status_comes_from_read_back_state(tmp_path, monkeypatch, state, expected_status):
    md = tmp_path / "doc.md"
    md.write_text("# Title\n\nSome substantial content for the parser.\n")
    _mock_storage(monkeypatch)
    monkeypatch.setattr(ingest_local, "make_opensearch_client", lambda: MagicMock())

    indexing_service = MagicMock()
    indexing_service.index_papers_batch = AsyncMock(
        return_value={
            "statuses": [state],
            "total_chunks_indexed": 3 if state == "success" else 0,
            "total_errors": 0 if state == "success" else 1,
        }
    )
    monkeypatch.setattr(ingest_local, "make_hybrid_indexing_service", lambda: indexing_service)

    result = await ingest_local.parse_and_index(md, "doc", "scientific", ["synthetic-population"], _ingest_args(skip_index=False))

    assert result["status"] == expected_status
    assert result["index_state"] == state


@pytest.mark.asyncio
async def test_oversized_pdf_returns_skipped_size(tmp_path, monkeypatch):
    """The size gate lives in ingest_document: the CLI reports skipped_size,
    not a parse error, and never touches the parser or the index."""
    pdf = tmp_path / "big.pdf"
    pdf.write_bytes(b"%PDF-1.4 " + b"x" * 100)
    repo = _mock_storage(monkeypatch)
    monkeypatch.setattr(
        ingest_local,
        "get_settings",
        lambda: SimpleNamespace(
            pdf_parser=SimpleNamespace(max_file_size_mb=0, max_pages=50, do_ocr=False, do_table_structure=True)
        ),
    )
    monkeypatch.setattr(ingest_local, "make_opensearch_client", lambda: MagicMock())
    indexing_service = MagicMock()
    indexing_service.index_papers_batch = AsyncMock()
    monkeypatch.setattr(ingest_local, "make_hybrid_indexing_service", lambda: indexing_service)

    result = await ingest_local.parse_and_index(pdf, "big", "operational", ["irs-2025"], _ingest_args())

    assert result["status"] == "skipped_size"
    repo.upsert.assert_not_called()
    indexing_service.index_papers_batch.assert_not_awaited()


@pytest.mark.asyncio
async def test_indexed_file_under_ingest_pdfs_records_hash_and_path(tmp_path, monkeypatch):
    """A successful CLI ingest inside data/ingest_pdfs/ stores content_hash and
    source_path so the family DAG does not re-embed it."""
    d = tmp_path / "data" / "ingest_pdfs" / "operational" / "irs-2025"
    d.mkdir(parents=True)
    md = d / "p17.md"
    md.write_text("# Pub 17\n\n" + "lorem ipsum " * 40)
    repo = _mock_storage(monkeypatch)
    repo.upsert.return_value = SimpleNamespace(id="abc-123", domains=["irs-2025", "irs:p17"])
    paper = SimpleNamespace(arxiv_id="irs:p17")
    repo.get_by_arxiv_id.return_value = paper
    monkeypatch.setattr(ingest_local, "make_opensearch_client", lambda: MagicMock())
    indexing_service = MagicMock()
    indexing_service.index_papers_batch = AsyncMock(
        return_value={"statuses": ["success"], "total_chunks_indexed": 3, "total_errors": 0}
    )
    monkeypatch.setattr(ingest_local, "make_hybrid_indexing_service", lambda: indexing_service)

    result = await ingest_local.parse_and_index(md, "irs:p17", "operational", ["irs-2025"], _ingest_args())

    assert result["status"] == "indexed"
    assert paper.content_hash == ingest_local.local_ingest.file_sha256(md)
    assert paper.source_path == "operational/irs-2025/p17.md"
    repo.update.assert_called_once_with(paper)


def _mock_failed_index(monkeypatch, repo, index_state="failed"):
    repo.upsert.return_value = SimpleNamespace(id="abc-123", domains=["irs-2025", "irs:p17"])
    monkeypatch.setattr(ingest_local, "make_opensearch_client", lambda: MagicMock())
    indexing_service = MagicMock()
    indexing_service.index_papers_batch = AsyncMock(
        return_value={"statuses": [index_state], "total_chunks_indexed": 0, "total_errors": 1}
    )
    monkeypatch.setattr(ingest_local, "make_hybrid_indexing_service", lambda: indexing_service)
    return indexing_service


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "index_state,expected_status",
    [("failed", "index_failed"), ("failed_no_write", "index_failed"), ("mixed_chunks", "chunks_mixtos")],
)
async def test_failed_index_under_ingest_pdfs_records_retry_sentinel(tmp_path, monkeypatch, index_state, expected_status):
    """A CLI ingest inside data/ingest_pdfs/ that does not fully index stores
    the retry sentinel so the DAG re-ingests it instead of adopting a
    partial index."""
    d = tmp_path / "data" / "ingest_pdfs" / "operational" / "irs-2025"
    d.mkdir(parents=True)
    md = d / "p17.md"
    md.write_text("# Pub 17\n\n" + "lorem ipsum " * 40)
    repo = _mock_storage(monkeypatch)
    _mock_failed_index(monkeypatch, repo, index_state)
    paper = SimpleNamespace(arxiv_id="irs:p17", content_hash=None)
    repo.get_by_arxiv_id.return_value = paper

    result = await ingest_local.parse_and_index(md, "irs:p17", "operational", ["irs-2025"], _ingest_args())

    assert result["status"] == expected_status
    assert paper.content_hash == ingest_local.local_ingest.CONTENT_HASH_RETRY
    assert paper.source_path == "operational/irs-2025/p17.md"
    repo.update.assert_called_once_with(paper)


@pytest.mark.asyncio
async def test_failed_index_keeps_existing_real_hash(tmp_path, monkeypatch):
    """The sentinel only fills an empty hash: a failed re-ingest of an
    already-hashed document keeps its real hash (it already retries as a
    revision)."""
    d = tmp_path / "data" / "ingest_pdfs" / "operational" / "irs-2025"
    d.mkdir(parents=True)
    md = d / "p17.md"
    md.write_text("# Pub 17\n\n" + "lorem ipsum " * 40)
    repo = _mock_storage(monkeypatch)
    _mock_failed_index(monkeypatch, repo)
    paper = SimpleNamespace(arxiv_id="irs:p17", content_hash="a" * 64)
    repo.get_by_arxiv_id.return_value = paper

    result = await ingest_local.parse_and_index(md, "irs:p17", "operational", ["irs-2025"], _ingest_args())

    assert result["status"] == "index_failed"
    assert paper.content_hash == "a" * 64
    repo.update.assert_not_called()


@pytest.mark.asyncio
async def test_failed_index_outside_ingest_pdfs_records_nothing(tmp_path, monkeypatch):
    """Outside the data/ingest_pdfs tree the CLI records no file state at
    all — not even the retry sentinel."""
    md = tmp_path / "doc.md"
    md.write_text("# Doc\n\n" + "lorem ipsum " * 40)
    repo = _mock_storage(monkeypatch)
    _mock_failed_index(monkeypatch, repo)
    paper = SimpleNamespace(arxiv_id="doc", content_hash=None)
    repo.get_by_arxiv_id.return_value = paper

    result = await ingest_local.parse_and_index(md, "doc", "scientific", ["synthetic-population"], _ingest_args())

    assert result["status"] == "index_failed"
    repo.update.assert_not_called()
