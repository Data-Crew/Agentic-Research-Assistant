from src.services.arxiv.domain_query import (
    DomainPlaybook,
    build_query_from_seed,
    list_playbooks,
    load_playbook,
)


def test_list_playbooks_includes_synthetic_population():
    playbooks = list_playbooks()
    assert "synthetic-population" in playbooks


def test_load_synthetic_population_playbook_builds_query_with_ipu_and_ipf():
    playbook = load_playbook("synthetic-population")
    query = playbook.build_arxiv_query()
    assert "iterative proportional updating" in query
    assert "iterative proportional fitting" in query
    assert "ANDNOT cat:astro-ph*" in query
    assert playbook.seed.get("title")
    assert "travel" not in playbook.name.lower()


def test_daily_query_includes_cs_ai_when_enabled():
    playbook = load_playbook("synthetic-population")
    daily = playbook.build_daily_query()
    assert daily.startswith("(cat:cs.AI OR ")


def test_build_query_from_seed():
    query = build_query_from_seed(
        phrases=["iterative proportional updating", "synthetic population"],
        terms=["microsimulation"],
        exclude_categories=["astro-ph*"],
    )
    assert 'all:"iterative proportional updating"' in query
    assert "all:microsimulation" in query
    assert "ANDNOT cat:astro-ph*" in query


def test_custom_query_wins():
    playbook = DomainPlaybook(
        id="x",
        name="x",
        include_any=['all:"ignored"'],
        custom_query='all:"exact override"',
    )
    assert playbook.build_arxiv_query() == 'all:"exact override"'
