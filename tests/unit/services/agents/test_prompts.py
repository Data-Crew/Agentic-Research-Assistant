"""Tests for profile-aware agent prompts."""

from src.services.agents.prompts import _is_operational, build_guardrail_prompt


def test_is_operational_recognizes_corpus_tags():
    assert _is_operational(["irs-2025"])
    assert _is_operational(["faa-2026"])
    assert _is_operational(["cs-ai", "irs-2025"])


def test_is_operational_recognizes_doc_tags():
    assert _is_operational(["irs:p596-2025"])
    assert _is_operational(["faa:order-1234"])


def test_is_operational_rejects_scientific_tags():
    assert not _is_operational(["synthetic-population"])
    assert not _is_operational(["ye-2009-ipu"])
    assert not _is_operational(["cs-ai", "knowledge-graphs"])
    assert not _is_operational([])
    assert not _is_operational(None)


def test_guardrail_prompt_uses_operational_for_doc_tag():
    prompt = build_guardrail_prompt("What is the EIC limit?", ["irs:p596-2025"])
    assert "operational" in prompt.lower()
    assert "irs:p596-2025" in prompt
