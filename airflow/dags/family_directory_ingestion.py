"""Family directory ingestion: local documents -> Postgres + hybrid OpenSearch.

Second ingestion DAG next to ``arxiv_paper_ingestion``. It walks the family
directories mounted at ``/opt/airflow/data/ingest_pdfs``
(``<profile>/<domain>/<file>``), detects changes by content sha256 stored in
Postgres, and only parses + indexes what is new or revised. Unchanged runs are
a no-op: no parsing, no Jina calls, no OpenSearch writes.
"""

from datetime import datetime

from airflow import DAG
from airflow.operators.python import PythonOperator
from family_ingestion.ingestion import ingest_family_directories

# Default DAG arguments
default_args = {
    "owner": "family-ingestion",
    "depends_on_past": False,
    "start_date": datetime(2026, 11, 11),
    "email_on_failure": False,
    "email_on_retry": False,
    "retries": 0,  # the next scheduled run is the retry; a failing file must not re-embed 3x per run
    "catchup": False,
}

# Create the DAG
dag = DAG(
    "family_directory_ingestion",
    default_args=default_args,
    description=(
        "Family directory ingestion: data/ingest_pdfs/<profile>/<domain>/ files "
        "-> sha256 change detection -> PostgreSQL -> chunk & embed -> hybrid OpenSearch"
    ),
    schedule="0 7 * * 1,4",  # Monday and Thursday at 07:00 UTC
    max_active_runs=1,
    catchup=False,
    tags=["local", "family", "directories", "ingestion", "hybrid-search"],
)

ingest_task = PythonOperator(
    task_id="ingest_family_directories",
    python_callable=ingest_family_directories,
    dag=dag,
)
