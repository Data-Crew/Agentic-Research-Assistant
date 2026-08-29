"""Unit tests for tools/ingest_local.py file selection and validation."""

import argparse
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace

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
    args = argparse.Namespace(
        profile="scientific", domains=["irs-2025"], pdf=["x.pdf"], dir=[], doc_id=None
    )
    with pytest.raises(SystemExit):
        ingest_local.validate_args(args)


def test_validate_args_refuses_scientific_domain_under_operational():
    args = argparse.Namespace(
        profile="operational", domains=["synthetic-population"], pdf=["x.pdf"], dir=[], doc_id=None
    )
    with pytest.raises(SystemExit):
        ingest_local.validate_args(args)


def test_validate_args_allows_valid_scientific():
    args = argparse.Namespace(
        profile="scientific", domains=["synthetic-population"], pdf=["x.pdf"], dir=[], doc_id=None
    )
    ingest_local.validate_args(args)  # does not raise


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
