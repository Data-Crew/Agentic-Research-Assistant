"""Backward-compatible query helpers.

Prefer domain playbooks under `agentic-playbooks/domain-extension/domains/` and
`src.services.arxiv.domain_query.load_playbook`.
"""

from src.services.arxiv.domain_query import load_playbook

# Default example domain used by older docs / wrappers
_DEFAULT_PLAYBOOK_ID = "synthetic-population"


def _default_playbook():
    return load_playbook(_DEFAULT_PLAYBOOK_ID)


POPULATION_SYNTHESIS_QUERY = _default_playbook().build_arxiv_query()
DAILY_CS_AI_AND_POPULATION_QUERY = _default_playbook().build_daily_query()
