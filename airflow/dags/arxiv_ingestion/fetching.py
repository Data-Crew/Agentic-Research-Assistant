import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

from .common import get_cached_services
from src.config import get_settings
from src.services.arxiv.domain_query import load_playbook
from src.services.arxiv.domains import (
    DEFAULT_DAILY_DOMAIN,
    resolve_daily_domain_playbooks,
)

logger = logging.getLogger(__name__)


def _empty_stream_stats() -> Dict[str, Any]:
    return {
        "papers_fetched": 0,
        "papers_stored": 0,
        "papers_processed": 0,
    }


async def run_paper_ingestion_pipeline(
    target_date: str,
    process_pdfs: bool = True,
    search_query: Optional[str] = None,
    domains: Optional[List[str]] = None,
) -> dict:
    """Async wrapper for a single paper ingestion stream.

    :param target_date: Date to fetch papers for (YYYYMMDD format)
    :param process_pdfs: Whether to download and process PDFs
    :param search_query: Optional arXiv query override for this run
    :param domains: Corpus domain tags to attach (defaults to cs-ai)
    :returns: Dictionary with ingestion statistics
    """
    arxiv_client, _, database, metadata_fetcher, _ = get_cached_services()

    max_results = arxiv_client.max_results
    domain_tags = domains if domains is not None else [DEFAULT_DAILY_DOMAIN]
    resolved_query = arxiv_client.resolve_search_query(search_query)
    logger.info(
        "Ingest stream domains=%s max_results=%s query=%s",
        domain_tags,
        max_results,
        resolved_query,
    )

    with database.get_session() as session:
        return await metadata_fetcher.fetch_and_process_papers(
            max_results=max_results,
            from_date=target_date,
            to_date=target_date,
            process_pdfs=process_pdfs,
            store_to_db=True,
            db_session=session,
            search_query=search_query,
            domains=domain_tags,
        )


def _merge_stream_stats(totals: Dict[str, Any], stream: Dict[str, Any]) -> None:
    for key in ("papers_fetched", "papers_stored", "papers_processed"):
        totals[key] = int(totals.get(key, 0)) + int(stream.get(key, 0) or 0)


def fetch_daily_papers(**context):
    """Fetch daily papers from arXiv and store in PostgreSQL.

    Always runs the cs-ai (or ARXIV__SEARCH_QUERY) stream, then optionally
    runs each configured niche playbook as a **separate** stream with its own
    domain tag (default: synthetic-population, knowledge-graphs).

    Optional dag_run.conf keys:
      - search_query: override ARXIV__SEARCH_QUERY / category for the cs-ai stream
      - target_date: YYYYMMDD override
      - domain_playbooks: list / comma string of playbook ids; [] or \"none\" disables niches

    Note: OpenSearch indexing is handled by a separate dedicated task
    """
    logger.info("Starting daily paper fetching task")

    settings = get_settings()
    dag_run = context.get("dag_run")
    conf = (dag_run.conf if dag_run else None) or {}
    search_query = conf.get("search_query")
    playbooks = resolve_daily_domain_playbooks(
        conf=conf,
        settings_playbooks=settings.arxiv.daily_domain_playbook_ids(),
    )

    if conf.get("target_date"):
        target_date = conf["target_date"]
    else:
        execution_date = context.get("execution_date")
        if execution_date:
            target_dt = execution_date - timedelta(days=1)
            target_date = target_dt.strftime("%Y%m%d")
        else:
            yesterday = datetime.now() - timedelta(days=1)
            target_date = yesterday.strftime("%Y%m%d")

    logger.info(
        "Fetching papers for date=%s niche_playbooks=%s",
        target_date,
        playbooks or "(none)",
    )

    totals = _empty_stream_stats()
    streams: List[Dict[str, Any]] = []
    rate_delay = float(settings.arxiv.rate_limit_delay)

    # Stream 1: default daily cs.AI / ARXIV__SEARCH_QUERY
    cs_ai_results = asyncio.run(
        run_paper_ingestion_pipeline(
            target_date=target_date,
            process_pdfs=True,
            search_query=search_query,
            domains=[DEFAULT_DAILY_DOMAIN],
        )
    )
    _merge_stream_stats(totals, cs_ai_results)
    streams.append(
        {
            "stream": DEFAULT_DAILY_DOMAIN,
            "domains": [DEFAULT_DAILY_DOMAIN],
            "papers_fetched": cs_ai_results.get("papers_fetched", 0),
            "papers_stored": cs_ai_results.get("papers_stored", 0),
        }
    )
    logger.info(
        "Daily stream %s complete: fetched=%s stored=%s",
        DEFAULT_DAILY_DOMAIN,
        cs_ai_results.get("papers_fetched", 0),
        cs_ai_results.get("papers_stored", 0),
    )

    # Additional niche playbook streams (separate queries + tags)
    for playbook_id in playbooks:
        if rate_delay > 0:
            logger.info("Waiting %.1fs before niche stream %s (arXiv rate limit)", rate_delay, playbook_id)
            time.sleep(rate_delay)

        playbook = load_playbook(playbook_id)
        niche_query = playbook.build_arxiv_query()
        niche_results = asyncio.run(
            run_paper_ingestion_pipeline(
                target_date=target_date,
                process_pdfs=True,
                search_query=niche_query,
                domains=[playbook_id],
            )
        )
        _merge_stream_stats(totals, niche_results)
        streams.append(
            {
                "stream": playbook_id,
                "domains": [playbook_id],
                "papers_fetched": niche_results.get("papers_fetched", 0),
                "papers_stored": niche_results.get("papers_stored", 0),
            }
        )
        logger.info(
            "Daily stream %s complete: fetched=%s stored=%s",
            playbook_id,
            niche_results.get("papers_fetched", 0),
            niche_results.get("papers_stored", 0),
        )

    results = {
        **totals,
        "date": target_date,
        "streams": streams,
        "domain_playbooks": playbooks,
    }

    logger.info(
        "Daily fetch complete for %s: fetched=%s stored=%s streams=%s",
        target_date,
        results["papers_fetched"],
        results["papers_stored"],
        len(streams),
    )

    ti = context.get("ti")
    if ti:
        ti.xcom_push(key="fetch_results", value=results)

    return results
