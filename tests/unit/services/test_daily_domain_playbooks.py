"""Tests for daily domain playbook resolution and Airflow fetch orchestration."""

from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from src.services.arxiv.domains import (
    DEFAULT_DAILY_DOMAIN,
    DEFAULT_DAILY_DOMAIN_PLAYBOOKS,
    parse_domain_playbooks,
    resolve_daily_domain_playbooks,
)


class TestParseDomainPlaybooks:
    def test_default_list_unchanged(self):
        assert parse_domain_playbooks(["synthetic-population", "knowledge-graphs"]) == [
            "synthetic-population",
            "knowledge-graphs",
        ]

    def test_comma_separated_string(self):
        assert parse_domain_playbooks("synthetic-population, knowledge-graphs") == [
            "synthetic-population",
            "knowledge-graphs",
        ]

    def test_empty_string_disables(self):
        assert parse_domain_playbooks("") == []
        assert parse_domain_playbooks("   ") == []

    def test_none_sentinels_disable(self):
        assert parse_domain_playbooks("none") == []
        assert parse_domain_playbooks("null") == []
        assert parse_domain_playbooks("off") == []
        assert parse_domain_playbooks(False) == []
        assert parse_domain_playbooks([]) == []

    def test_jsonish_list_string(self):
        assert parse_domain_playbooks('["knowledge-graphs"]') == ["knowledge-graphs"]
        assert parse_domain_playbooks("[]") == []


class TestResolveDailyDomainPlaybooks:
    def test_settings_default_when_no_conf_key(self):
        assert resolve_daily_domain_playbooks(conf={}, settings_playbooks=None) == list(
            DEFAULT_DAILY_DOMAIN_PLAYBOOKS
        )

    def test_settings_list_used_when_no_conf_key(self):
        assert resolve_daily_domain_playbooks(
            conf={"target_date": "20250701"},
            settings_playbooks=["knowledge-graphs"],
        ) == ["knowledge-graphs"]

    def test_conf_override_wins(self):
        assert resolve_daily_domain_playbooks(
            conf={"domain_playbooks": ["knowledge-graphs"]},
            settings_playbooks=["synthetic-population", "knowledge-graphs"],
        ) == ["knowledge-graphs"]

    def test_conf_empty_disables_niches(self):
        assert (
            resolve_daily_domain_playbooks(
                conf={"domain_playbooks": []},
                settings_playbooks=["synthetic-population"],
            )
            == []
        )

    def test_conf_none_string_disables(self):
        assert (
            resolve_daily_domain_playbooks(
                conf={"domain_playbooks": "none"},
                settings_playbooks=["synthetic-population"],
            )
            == []
        )


class TestArxivSettingsDailyPlaybooks:
    def test_default_includes_both_niches(self):
        from src.config import ArxivSettings

        settings = ArxivSettings()
        ids = settings.daily_domain_playbook_ids()
        assert "synthetic-population" in ids
        assert "knowledge-graphs" in ids
        assert "graph-traversal" in ids

    def test_empty_env_disables(self, monkeypatch):
        from src.config import ArxivSettings

        monkeypatch.setenv("ARXIV__DAILY_DOMAIN_PLAYBOOKS", "")
        settings = ArxivSettings()
        assert settings.daily_domain_playbooks == ""
        assert settings.daily_domain_playbook_ids() == []


class TestFetchDailyPapersOrchestration:
    @pytest.fixture(autouse=True)
    def _import_fetching(self):
        import sys
        from pathlib import Path

        dags_root = Path(__file__).resolve().parents[3] / "airflow" / "dags"
        if str(dags_root) not in sys.path:
            sys.path.insert(0, str(dags_root))

    def test_runs_cs_ai_plus_configured_playbooks(self):
        from arxiv_ingestion import fetching

        calls = []

        async def fake_pipeline(**kwargs):
            calls.append(kwargs)
            return {"papers_fetched": 2, "papers_stored": 2, "papers_processed": 2}

        mock_settings = MagicMock()
        mock_settings.arxiv.daily_domain_playbook_ids.return_value = [
            "synthetic-population",
            "knowledge-graphs",
        ]
        mock_settings.arxiv.rate_limit_delay = 0

        mock_playbook = MagicMock()
        mock_playbook.build_arxiv_query.side_effect = [
            'all:"synthetic population"',
            'all:"knowledge graph"',
        ]

        dag_run = MagicMock()
        dag_run.conf = {"target_date": "20250701"}
        ti = MagicMock()

        with (
            patch.object(fetching, "run_paper_ingestion_pipeline", side_effect=fake_pipeline),
            patch.object(fetching, "get_settings", return_value=mock_settings),
            patch.object(fetching, "load_playbook", return_value=mock_playbook),
            patch.object(fetching.time, "sleep"),
        ):
            result = fetching.fetch_daily_papers(dag_run=dag_run, ti=ti, execution_date=None)

        assert len(calls) == 3
        assert calls[0]["domains"] == [DEFAULT_DAILY_DOMAIN]
        assert calls[0]["search_query"] is None
        assert calls[0]["target_date"] == "20250701"
        assert calls[1]["domains"] == ["synthetic-population"]
        assert calls[1]["search_query"] == 'all:"synthetic population"'
        assert calls[2]["domains"] == ["knowledge-graphs"]
        assert calls[2]["search_query"] == 'all:"knowledge graph"'

        assert result["papers_fetched"] == 6
        assert result["papers_stored"] == 6
        assert len(result["streams"]) == 3
        ti.xcom_push.assert_called_once()
        assert ti.xcom_push.call_args.kwargs["key"] == "fetch_results"

    def test_conf_disables_niche_streams(self):
        from arxiv_ingestion import fetching

        calls = []

        async def fake_pipeline(**kwargs):
            calls.append(kwargs)
            return {"papers_fetched": 1, "papers_stored": 1, "papers_processed": 1}

        mock_settings = MagicMock()
        mock_settings.arxiv.daily_domain_playbook_ids.return_value = ["synthetic-population"]
        mock_settings.arxiv.rate_limit_delay = 0

        dag_run = MagicMock()
        dag_run.conf = {"target_date": "20250701", "domain_playbooks": []}

        with (
            patch.object(fetching, "run_paper_ingestion_pipeline", side_effect=fake_pipeline),
            patch.object(fetching, "get_settings", return_value=mock_settings),
            patch.object(fetching, "load_playbook") as mock_load,
        ):
            result = fetching.fetch_daily_papers(dag_run=dag_run, ti=None, execution_date=None)

        assert len(calls) == 1
        assert calls[0]["domains"] == [DEFAULT_DAILY_DOMAIN]
        mock_load.assert_not_called()
        assert result["domain_playbooks"] == []
        assert result["papers_fetched"] == 1
