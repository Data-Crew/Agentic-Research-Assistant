"""Load domain playbooks and build arXiv search queries dynamically."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

PROJECT_ROOT = Path(__file__).resolve().parents[3]
PLAYBOOKS_DIR = PROJECT_ROOT / "agentic-playbooks" / "domain-extension" / "domains"


@dataclass
class DomainPlaybook:
    """Domain profile used to expand bibliographic search on arXiv."""

    id: str
    name: str
    description: str = ""
    seed: Dict[str, Any] = field(default_factory=dict)
    include_any: List[str] = field(default_factory=list)
    exclude_categories: List[str] = field(default_factory=list)
    custom_query: Optional[str] = None
    daily_with_cs_ai: bool = False

    def build_arxiv_query(self) -> str:
        """Build an arXiv API search_query string from this playbook."""
        if self.custom_query:
            return self.custom_query.strip()

        if not self.include_any:
            raise ValueError(f"Playbook '{self.id}' has no include_any clauses and no custom_query")

        clauses = [clause.strip() for clause in self.include_any if clause and clause.strip()]
        query = f"({' OR '.join(clauses)})" if len(clauses) > 1 else clauses[0]

        for category in self.exclude_categories:
            cat = category.strip()
            if cat:
                query = f"({query}) ANDNOT cat:{cat}"

        return query

    def build_daily_query(self) -> str:
        """Optional daily query that also keeps default cs.AI coverage."""
        domain_query = self.build_arxiv_query()
        if not self.daily_with_cs_ai:
            return domain_query
        return f"(cat:cs.AI OR {domain_query})"


def list_playbooks(playbooks_dir: Optional[Path] = None) -> List[str]:
    """Return available domain playbook ids (YAML filenames without extension)."""
    root = playbooks_dir or PLAYBOOKS_DIR
    if not root.exists():
        return []
    return sorted(path.stem for path in root.glob("*.yaml") if not path.name.startswith("_"))


def load_playbook(playbook_id: str, playbooks_dir: Optional[Path] = None) -> DomainPlaybook:
    """Load a domain playbook YAML by id."""
    root = playbooks_dir or PLAYBOOKS_DIR
    path = root / f"{playbook_id}.yaml"
    if not path.exists():
        available = ", ".join(list_playbooks(root)) or "(none)"
        raise FileNotFoundError(f"Playbook '{playbook_id}' not found at {path}. Available: {available}")

    with path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}

    arxiv = data.get("arxiv") or {}
    return DomainPlaybook(
        id=data.get("id") or playbook_id,
        name=data.get("name") or playbook_id,
        description=data.get("description") or "",
        seed=data.get("seed") or {},
        include_any=list(arxiv.get("include_any") or []),
        exclude_categories=list(arxiv.get("exclude_categories") or []),
        custom_query=arxiv.get("custom_query"),
        daily_with_cs_ai=bool(arxiv.get("daily_with_cs_ai", False)),
    )


def build_query_from_seed(
    phrases: List[str],
    terms: Optional[List[str]] = None,
    exclude_categories: Optional[List[str]] = None,
) -> str:
    """Build a simple arXiv query from seed phrases/terms (no YAML required)."""
    include_any: List[str] = []
    for phrase in phrases:
        cleaned = phrase.strip().strip('"')
        if cleaned:
            include_any.append(f'all:"{cleaned}"')
    for term in terms or []:
        cleaned = term.strip()
        if cleaned:
            include_any.append(f"all:{cleaned}")

    playbook = DomainPlaybook(
        id="ad-hoc",
        name="ad-hoc",
        include_any=include_any,
        exclude_categories=exclude_categories or [],
    )
    return playbook.build_arxiv_query()
