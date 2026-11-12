"""Task callable for the ``family_directory_ingestion`` DAG.

Kept free of Airflow imports so unit tests can exercise it directly; the DAG
file only wires the schedule and the operator. All ingestion logic lives in
``src.services.ingestion.local``.
"""

import asyncio
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, "/opt/airflow")

from src.services.ingestion.local import run_family_directory_ingestion, summarize_report

logger = logging.getLogger(__name__)

#: Where compose mounts ./data/ingest_pdfs inside the airflow container.
DEFAULT_INGEST_ROOT = "/opt/airflow/data/ingest_pdfs"


def ingest_family_directories(**context):
    """Seed legacy hashes, walk the family directories, ingest what changed.

    Per-file failures are collected in the report, not raised mid-run, so one
    bad file never discards its siblings. The task fails at the end when
    ``report["failed"]`` is non-empty so Airflow shows it. ``retries`` is 0:
    the next scheduled run is the retry, and a file that always fails must not
    be parsed and embedded three times per run. Files whose stored sha256 came
    from a success or an adoption are skipped and never re-embedded; files
    marked with the retry sentinel are re-embedded on purpose until they
    succeed.
    """
    ingest_root = Path(os.environ.get("FAMILY_INGEST_ROOT") or DEFAULT_INGEST_ROOT)
    report = asyncio.run(run_family_directory_ingestion(ingest_root=ingest_root))
    logger.info("family_directory_ingestion report:\n%s", summarize_report(report))

    ti = context.get("ti")
    if ti:
        ti.xcom_push(key="family_ingest_report", value=report)

    if report["failed"]:
        raise RuntimeError(
            f"family_directory_ingestion: {len(report['failed'])} file(s) failed; see family_ingest_report in XCom for details"
        )
    return report
