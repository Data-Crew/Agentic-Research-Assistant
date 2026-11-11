"""index_papers_hybrid processes the whole batch, then fails on any error."""

import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DAGS_DIR = REPO_ROOT / "airflow" / "dags"
if str(DAGS_DIR) not in sys.path:
    sys.path.insert(0, str(DAGS_DIR))

from arxiv_ingestion import indexing as indexing_mod


def _mock_database(papers):
    database = MagicMock()
    session = MagicMock()
    database.get_session.return_value.__enter__.return_value = session
    session.query.return_value.filter.return_value.all.return_value = papers
    return database


def _stats(total_errors=0, **overrides):
    stats = {
        "papers_processed": 2,
        "total_chunks_created": 10,
        "total_chunks_indexed": 10,
        "total_embeddings_generated": 10,
        "total_errors": total_errors,
        "total_tokens": 5000,
        "papers_success": 2,
        "papers_empty": 0,
        "papers_failed_no_write": 0,
        "papers_mixed_chunks": 0,
        "papers_failed": 0,
        "statuses": ["success", "success"],
    }
    stats.update(overrides)
    return stats


def test_task_returns_stats_when_no_paper_errors(monkeypatch):
    """Papers that end empty or successful keep total_errors at 0: no raise."""
    monkeypatch.setattr(indexing_mod, "make_database", lambda: _mock_database([SimpleNamespace(), SimpleNamespace()]))
    monkeypatch.setattr(
        indexing_mod,
        "_index_papers_with_chunks",
        AsyncMock(return_value=_stats(total_errors=0, papers_empty=1, statuses=["success", "empty"])),
    )

    result = indexing_mod.index_papers_hybrid()

    assert result["total_errors"] == 0


def test_task_fails_when_any_paper_has_no_write_failure(monkeypatch):
    monkeypatch.setattr(indexing_mod, "make_database", lambda: _mock_database([SimpleNamespace(), SimpleNamespace()]))
    monkeypatch.setattr(
        indexing_mod,
        "_index_papers_with_chunks",
        AsyncMock(
            return_value=_stats(
                total_errors=1,
                papers_success=1,
                papers_failed_no_write=1,
                statuses=["success", "failed_no_write"],
            )
        ),
    )

    with pytest.raises(RuntimeError, match="paper error"):
        indexing_mod.index_papers_hybrid()


def test_task_fails_on_mixed_chunks_and_failed_states(monkeypatch):
    monkeypatch.setattr(indexing_mod, "make_database", lambda: _mock_database([SimpleNamespace()]))
    monkeypatch.setattr(
        indexing_mod,
        "_index_papers_with_chunks",
        AsyncMock(return_value=_stats(total_errors=2, papers_mixed_chunks=1, papers_failed=1)),
    )

    with pytest.raises(RuntimeError):
        indexing_mod.index_papers_hybrid()
