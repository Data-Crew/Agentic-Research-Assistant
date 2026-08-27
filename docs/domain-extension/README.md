# Domain extension

Expand the Paper Curator corpus beyond the daily `cs.AI` stream using **domain
playbooks** (YAML + `tools/extend_domain.py`), then isolate search with the
`domains` filter.

By default the Airflow daily DAG also renews configured niches
(`ARXIV__DAILY_DOMAIN_PLAYBOOKS`). How to turn that on/off:
[`../airflow-dag/concepts.md`](../airflow-dag/concepts.md) § Turn extended domains on / off.

| Doc | Purpose |
|---|---|
| [`guide.md`](./guide.md) | Full operator guide: playbooks, CLI, `domains`, inspect DB (§ Option D = onboard) |
| Playbook process | [`../../agentic-playbooks/domain-extension/PROMPT.md`](../../agentic-playbooks/domain-extension/PROMPT.md) |
| Acceptance spec | [`../../agentic-playbooks/specs/domain-extension/SPEC.md`](../../agentic-playbooks/specs/domain-extension/SPEC.md) |
| Onboard skill (seeds → optional ingest + daily) | [`../../agentic-playbooks/skills/domain-extension-onboard/SKILL.md`](../../agentic-playbooks/skills/domain-extension-onboard/SKILL.md) |
| Example: synthetic population | [`../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md`](../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-SYNTHETIC-POPULATION.md) |
| Example: knowledge graphs | [`../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md`](../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md) |
| Example: graph traversal | [`../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-GRAPH-TRAVERSAL.md`](../../agentic-playbooks/domain-extension/EXAMPLE-INVOCATION-GRAPH-TRAVERSAL.md) |

Related serving docs: [`../hybrid-search/concepts.md`](../hybrid-search/concepts.md) ·
[`../linear-rag/example-queries.md`](../linear-rag/example-queries.md) ·
[`../airflow-dag/concepts.md`](../airflow-dag/concepts.md) (daily `cs-ai` vs niches vs backfill).

A second conceptual doc is usually unnecessary — playbook examples already live
under `agentic-playbooks/domain-extension/`. Prefer extending those EXAMPLE
invocations when you add a niche.
