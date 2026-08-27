# Example invocation: Synthetic populations (IPF / IPU)

Copy-paste into any agent runner (Cursor CLI, Claude Code, Devin, etc.).  
Process: [`PROMPT.md`](./PROMPT.md) · Acceptance: [`../specs/domain-extension/SPEC.md`](../specs/domain-extension/SPEC.md)  
Operator guide: [`../../docs/domain-extension/guide.md`](../../docs/domain-extension/guide.md)

This example uses a **ResearchGate seed** (IPU / synthetic populations). Discovery
and ingest still go through **arXiv** via `tools/extend_domain.py` — the seed is
provenance only.

Related: [`EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md`](./EXAMPLE-INVOCATION-KNOWLEDGE-GRAPHS.md)

---

## Refine an existing playbook (recommended first try)

The repo already ships `domains/synthetic-population.yaml` from this seed. Use
this prompt to **refine** it against the SPEC (query tuning, not a duplicate domain):

```text
Follow agentic-playbooks/domain-extension/PROMPT.md and satisfy
agentic-playbooks/specs/domain-extension/SPEC.md to refine the existing domain
playbook agentic-playbooks/domain-extension/domains/synthetic-population.yaml
for my research niche (do not invent a second overlapping domain unless the
SPEC clearly requires a split).

Seed paper title:
A Methodology to Match Distributions of Both Household and Person Attributes
in the Generation of Synthetic Populations

Abstract:
The advent of microsimulation approaches in travel demand modeling, wherein
activity-travel patterns of individual travelers are simulated in time and
space, has motivated the development of synthetic population generators. These
generators typically use census-based marginal distributions on household
attributes to generate joint distributions on variables of interest using
standard iterative proportional fitting (IPF) procedures. Households are then
randomly drawn from an available sample in accordance with the joint
distribution such that household-level attributes are matched perfectly.
However, these traditional procedures do not control for person-level
attributes and joint distributions of personal characteristics. In this paper,
a heuristic approach, called the Iterative Proportional Updating (IPU)
algorithm, is presented to generate synthetic populations whereby both
household-level and person-level characteristics of interest can be matched in
a computationally efficient manner. The algorithm involves iteratively
adjusting and reallocating weights among households of a certain type (cell in
the joint distribution) until both household and person-level attributes are
matched. The algorithm is illustrated with a small example, and then
demonstrated in the context of a real-world application using small
geographies (blockgroups) in the Maricopa County of Arizona in the United
States. The algorithm is found to perform very well, both from the standpoint
of matching household and person-level distributions and computation time. It
appears that the proposed algorithm holds promise to serve as a practical
population synthesis procedure in the context of activity-based microsimulation
modeling.

Keywords: synthetic population, population generator, heuristic algorithm,
iterative proportional fitting, iterative proportional updating, travel demand
forecasting, activity based modeling, microsimulation

Notes:
- Domain id/name by research niche: synthetic populations / IPF / IPU /
  microsimulation / ABM — not travel-only, not a vendor/tool name.
- Seed found on ResearchGate; use it as provenance only. Discovery/ingest still
  goes through arXiv via tools/extend_domain.py.
- Keep or tighten arxiv.include_any / exclude_categories per the SPEC dry-run gates.
- End with the dry-run command for tools/extend_domain.py (no full ingest unless I ask).
```

Expected dry-run after the agent finishes:

```bash
uv run python tools/extend_domain.py \
  --playbook synthetic-population --max-results 10 --dry-run
```

Ingest tags papers with `domains=["synthetic-population"]`. Filter search with:

```bash
curl -X POST 'http://localhost:8000/api/v1/hybrid-search/' \
  -H 'Content-Type: application/json' \
  -d '{
    "query": "IPF IPU synthetic population",
    "size": 5,
    "use_hybrid": true,
    "domains": ["synthetic-population"]
  }'
```

---

## Create a new domain from scratch (template)

Use when your niche is **different** from `synthetic-population`. Replace
`<TITLE>`, `<ABSTRACT>`, and notes; pick a new kebab-case `<id>`.

```text
Follow agentic-playbooks/domain-extension/PROMPT.md and satisfy
agentic-playbooks/specs/domain-extension/SPEC.md to create a new domain
playbook for my research niche.

Seed paper title:
<TITLE>

Abstract:
<ABSTRACT>

Notes:
- Domains should be named by the research niche, not a vendor or tool.
- Write agentic-playbooks/domain-extension/domains/<id>.yaml from _template.yaml
- End with the dry-run command for tools/extend_domain.py
```

Expected dry-run (replace `<id>`):

```bash
uv run python tools/extend_domain.py --playbook <id> --max-results 10 --dry-run
```
