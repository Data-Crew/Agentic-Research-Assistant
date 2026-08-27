"""Corpus domain tags used to isolate hybrid-search / ask by niche."""

from __future__ import annotations

from typing import Any, Iterable, List, Optional

# Default tag for the daily Airflow cs.AI (or ARXIV__SEARCH_QUERY) stream.
DEFAULT_DAILY_DOMAIN = "cs-ai"

# Niche playbooks included in the daily Airflow DAG by default (optional / disable-able).
DEFAULT_DAILY_DOMAIN_PLAYBOOKS = [
    "synthetic-population",
    "knowledge-graphs",
    "graph-traversal",
]


def normalize_domains(domains: Optional[Iterable[str]]) -> List[str]:
    """Deduplicate domain tags while preserving order."""
    cleaned: List[str] = []
    for tag in domains or []:
        value = (tag or "").strip()
        if value and value not in cleaned:
            cleaned.append(value)
    return cleaned


def parse_domain_playbooks(value: Any) -> List[str]:
    """Parse env / DAG conf into playbook ids.

    Accepts a list, comma-separated string, or disable sentinels
    (``None``, ``""``, ``[]``, ``"none"``, ``"null"``, ``false``).
    """
    if value is None:
        return []
    if isinstance(value, bool):
        return [] if not value else list(DEFAULT_DAILY_DOMAIN_PLAYBOOKS)
    if isinstance(value, (list, tuple)):
        return normalize_domains([str(item) for item in value])
    if isinstance(value, str):
        cleaned = value.strip()
        if not cleaned or cleaned.lower() in {"none", "null", "false", "off"}:
            return []
        # JSON-ish list from some env loaders
        if cleaned.startswith("[") and cleaned.endswith("]"):
            inner = cleaned[1:-1].strip()
            if not inner:
                return []
            parts = [part.strip().strip("'\"") for part in inner.split(",")]
            return normalize_domains(parts)
        return normalize_domains(cleaned.split(","))
    return normalize_domains([str(value)])


def resolve_daily_domain_playbooks(
    conf: Optional[dict] = None,
    settings_playbooks: Optional[List[str]] = None,
) -> List[str]:
    """Resolve niche playbooks for a daily DAG run.

    If ``conf`` contains ``domain_playbooks``, that value wins (including empty
    to disable niches for one run). Otherwise use settings (or the default list).
    """
    conf = conf or {}
    if "domain_playbooks" in conf:
        return parse_domain_playbooks(conf.get("domain_playbooks"))
    if settings_playbooks is not None:
        return normalize_domains(settings_playbooks)
    return list(DEFAULT_DAILY_DOMAIN_PLAYBOOKS)
