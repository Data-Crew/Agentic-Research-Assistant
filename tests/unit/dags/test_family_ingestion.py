"""family_ingestion.ingestion task wrapper: report, XCom, fail on file errors."""

import sys
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock

import pytest

REPO_ROOT = Path(__file__).resolve().parents[3]
DAGS_DIR = REPO_ROOT / "airflow" / "dags"
for p in (str(REPO_ROOT), str(DAGS_DIR)):
    if p not in sys.path:
        sys.path.insert(0, p)

from family_ingestion import ingestion as ingestion_mod
from src.services.ingestion import local


def _report(**overrides):
    report = local._empty_report(Path("/opt/airflow/data/ingest_pdfs"), ["scientific", "operational"])
    report.update(overrides)
    return report


def test_task_returns_report_and_pushes_xcom(monkeypatch):
    report = _report(noop=True, files_seen=3)
    monkeypatch.setattr(ingestion_mod, "run_family_directory_ingestion", AsyncMock(return_value=report))
    ti = MagicMock()

    result = ingestion_mod.ingest_family_directories(ti=ti)

    assert result is report
    ti.xcom_push.assert_called_once_with(key="family_ingest_report", value=report)


def test_task_raises_when_files_failed(monkeypatch):
    report = _report(noop=False, failed=[{"file": "a/b.pdf", "status": "index_failed"}])
    monkeypatch.setattr(ingestion_mod, "run_family_directory_ingestion", AsyncMock(return_value=report))
    ti = MagicMock()

    with pytest.raises(RuntimeError, match="1 file"):
        ingestion_mod.ingest_family_directories(ti=ti)

    # the report is still pushed before the raise so Airflow keeps it
    ti.xcom_push.assert_called_once_with(key="family_ingest_report", value=report)


def test_task_reads_ingest_root_from_env(monkeypatch, tmp_path):
    monkeypatch.setenv("FAMILY_INGEST_ROOT", str(tmp_path))
    captured = {}

    async def fake_run(ingest_root, **kwargs):
        captured["ingest_root"] = ingest_root
        return _report()

    monkeypatch.setattr(ingestion_mod, "run_family_directory_ingestion", fake_run)

    ingestion_mod.ingest_family_directories()

    assert captured["ingest_root"] == tmp_path
