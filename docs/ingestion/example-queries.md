# Ingest profile example queries (`POST /api/v1/ask-agentic`)

All examples use the same `AskRequest` fields: `query`, `top_k`, `use_hybrid`,
`model`, `domains`. Omit `domains` to search the entire mixed index.

`domains` is an **OR/union** filter: chunks tagged with any listed domain are
eligible.

## How to use these examples

Every example is shown in two forms:

- **curl** — copy-paste the bash block into a terminal.
- **FastAPI / Swagger UI** — copy the `JSON body` block, open
  `http://localhost:8000/docs`, pick `POST /api/v1/ask-agentic`, click
  **Try it out**, paste the JSON, and click **Execute**.

`domains` is an OR/union filter: chunks tagged with any of the listed domains
are eligible. Omit `domains` to search the whole mixed index.

---

## Scientific — corpus (`synthetic-population`)

Retrieves the Ye 2009 paper **plus** any arXiv papers already tagged
`synthetic-population`.

### 1. IPF vs IPU

**FastAPI (Swagger) body:**

```json
{
  "query": "How do IPF and IPU differ, and when should I use each to reconstruct a demographic profile versus synthesize a local population?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "How do IPF and IPU differ, and when should I use each to reconstruct a demographic profile versus synthesize a local population?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}'
```

**Assert:** answer references IPF (iterative proportional fitting) and IPU
(iterative proportional updating); sources may include `ye-2009-ipu` and arXiv
papers.

### 2. Household and person attributes

**FastAPI (Swagger) body:**

```json
{
  "query": "How does IPU match both household and person attributes, while IPF only matches household-level attributes?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "How does IPU match both household and person attributes, while IPF only matches household-level attributes?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}'
```

**Assert:** contrast between household-only IPF and joint household/person IPU.

### 3. Simulator prompt/spec

**FastAPI (Swagger) body:**

```json
{
  "query": "Write a prompt and spec for an IPU/IPF synthetic population simulator",
  "top_k": 8,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "Write a prompt and spec for an IPU/IPF synthetic population simulator",
  "top_k": 8,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population"]
}'
```

**Assert:** answer combines methods from multiple `synthetic-population` papers,
including `ye-2009-ipu`.

### 4. Cross-domain: synthetic population + knowledge graphs

**FastAPI (Swagger) body:**

```json
{
  "query": "Can a knowledge graph schema guide demographic constraints for population synthesis?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population", "knowledge-graphs"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "Can a knowledge graph schema guide demographic constraints for population synthesis?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["synthetic-population", "knowledge-graphs"]
}'
```

**Assert:** union of both niches; the IPU paper may not win `top_k` if
knowledge-graph chunks rank higher.

## Scientific — document (`ye-2009-ipu`)

Retrieves **only** the Ye 2009 paper.

### 5. Step-by-step IPU from this paper

**FastAPI (Swagger) body:**

```json
{
  "query": "Explain step-by-step how IPU works according to this paper",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "Explain step-by-step how IPU works according to this paper",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}'
```

**Assert:** sources are only `ye-2009-ipu`; answer is grounded in that PDF.

### 6. Idea of the abstract

**FastAPI (Swagger) body:**

```json
{
  "query": "What is the main idea of the abstract?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What is the main idea of the abstract?",
  "top_k": 3,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}'
```

**Assert:** single source `ye-2009-ipu`; summary matches the paper abstract.

### 7. Maricopa County / block-group illustration

**FastAPI (Swagger) body:**

```json
{
  "query": "What Maricopa County / block-group illustration does this paper use?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What Maricopa County / block-group illustration does this paper use?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}'
```

**Assert:** answer references the Maricopa County example and block groups.

### 8. Implementation prompt grounded only in this paper

**FastAPI (Swagger) body:**

```json
{
  "query": "Write an implementation prompt for an IPU solver that is grounded only in this paper",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "Write an implementation prompt for an IPU solver that is grounded only in this paper",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}'
```

**Assert:** only `ye-2009-ipu` appears in sources.

### 9. What this paper says IPF cannot control

**FastAPI (Swagger) body:**

```json
{
  "query": "What does this paper say IPF cannot control?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What does this paper say IPF cannot control?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["ye-2009-ipu"]
}'
```

**Assert:** answer identifies person/household attribute constraints that IPF
cannot satisfy.

## Scientific — whole index

Omit `domains` to search the full mixed corpus. Expect `cs-ai` papers to
outrank niche content for generic ML queries.

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What is iterative proportional fitting?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b"
}'
```

**Assert:** answer may draw from `cs-ai` or other domains; `sources` are mixed.

## Operational — corpus (`irs-2025`)

**Requires operational family ingest** (at minimum Pub 596). Later, adding FAA
uses a **different domain tag**, not a different family.

### 10. Schedule SE

**FastAPI (Swagger) body:**

```json
{
  "query": "When must a taxpayer file Schedule SE?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "When must a taxpayer file Schedule SE?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** thin until Schedule SE is ingested; if only Pub 596 is present,
answer may say the topic is not in the indexed Pub 596 content.

### 11. 2025 EIC AGI limits MFJ

**FastAPI (Swagger) body:**

```json
{
  "query": "What are the 2025 EIC AGI limits for married filing jointly by number of qualifying children?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What are the 2025 EIC AGI limits for married filing jointly by number of qualifying children?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** answer cites 2025 limits from Pub 596; source is `irs:p596-2025` or
future `irs:…` docs.

### 12. Rule 8 qualifying child tests

**FastAPI (Swagger) body:**

```json
{
  "query": "What are the 8 qualifying child tests for the EIC?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What are the 8 qualifying child tests for the EIC?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** answer lists the eight tests from Pub 596 Chapter 2/3.

### 13. Earned income for EIC vs general income

**FastAPI (Swagger) body:**

```json
{
  "query": "What counts as earned income for EIC versus general income?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What counts as earned income for EIC versus general income?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** answer distinguishes earned vs other income per Pub 596.

### 14. Schedule SE vs EIC optional methods

**FastAPI (Swagger) body:**

```json
{
  "query": "What optional methods are available on Schedule SE versus the EIC worksheets?",
  "top_k": 8,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What optional methods are available on Schedule SE versus the EIC worksheets?",
  "top_k": 8,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** may be thin if Schedule SE is not ingested; Pub 596 can still
discuss the EIC side.

### 15. Tiebreaker rules for qualifying child

**FastAPI (Swagger) body:**

```json
{
  "query": "What are the tiebreaker rules for a qualifying child?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What are the tiebreaker rules for a qualifying child?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** answer references tiebreaker rules in Pub 596.

### 16. Investment income cap 2025

**FastAPI (Swagger) body:**

```json
{
  "query": "What is the 2025 EIC investment income cap?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What is the 2025 EIC investment income cap?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** answer gives the 2025 dollar cap from Pub 596.

### 17. EIC age and residency requirements

**FastAPI (Swagger) body:**

```json
{
  "query": "What are the age and residency requirements for the EIC in 2025?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What are the age and residency requirements for the EIC in 2025?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs-2025"]
}'
```

**Assert:** answer cites age and residency rules from Pub 596.

## Operational — document (`irs:p596-2025`)

Retrieves **only** Pub 596.

### 18. Chapter 1 rules for everyone

**FastAPI (Swagger) body:**

```json
{
  "query": "Summarize the Chapter 1 rules that apply to everyone for the EIC",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "Summarize the Chapter 1 rules that apply to everyone for the EIC",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}'
```

**Assert:** single source `irs:p596-2025`; summary of Chapter 1.

### 19. Max EIC amounts 2025

**FastAPI (Swagger) body:**

```json
{
  "query": "What are the maximum EIC amounts for 2025?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What are the maximum EIC amounts for 2025?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}'
```

**Assert:** answer gives dollar amounts from Pub 596; source is `irs:p596-2025`.

### 20. Worksheet A vs B

**FastAPI (Swagger) body:**

```json
{
  "query": "When should a taxpayer use Worksheet A versus Worksheet B for the EIC?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "When should a taxpayer use Worksheet A versus Worksheet B for the EIC?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}'
```

**Assert:** distinction between self-employed (Worksheet B) and others
(Worksheet A).

### 21. Form 8862 / disallowance

**FastAPI (Swagger) body:**

```json
{
  "query": "What does Pub 596 say about Form 8862 and the 2-year and 10-year disallowance rules?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What does Pub 596 say about Form 8862 and the 2-year and 10-year disallowance rules?",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:p596-2025"]
}'
```

**Assert:** only `irs:p596-2025` in sources; answer covers disallowance if
present in the indexed Pub 596 content.

---

## Operational — Schedule F (`irs:i1040sf-2025`)

Requires `i1040sf.pdf` to be ingested as `irs:i1040sf-2025`.

### 22. Main concepts in Schedule F

**FastAPI (Swagger) body:**

```json
{
  "query": "What are the main or most relevant concepts in Schedule F (Form 1040)? Provide a list. Use examples from EIC such as Qualifying child, Filing Status, and Earned Income as a reference for the type of concepts to look for, but focus on Schedule F.",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:i1040sf-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "What are the main or most relevant concepts in Schedule F (Form 1040)? Provide a list. Use examples from EIC such as Qualifying child, Filing Status, and Earned Income as a reference for the type of concepts to look for, but focus on Schedule F.",
  "top_k": 5,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:i1040sf-2025"]
}'
```

**Assert:** answer enumerates relevant Schedule F concepts (income, expenses,
accounting methods, etc.) and rules from `irs:i1040sf-2025`.

### 23. Write an EDCT-style curator protocol for Schedule F

**FastAPI (Swagger) body:**

```json
{
  "query": "Use the EDCT curator protocol file `docs/ingestion/curator-protocols/faa/edct_curator_protocol.yaml` and the example digest `docs/ingestion/curator-protocols/faa/edct_digest_jo_7110_65bb.md` as the format reference. Write a dyad curation protocol (YAML + markdown) for a group of relevant Schedule F (Form 1040) concepts and rules. Include a diverse mix of instance_type values, with both 'concept' and 'rule' entries.",
  "top_k": 8,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:i1040sf-2025"]
}
```

**curl:**

```bash
curl -X 'POST' \
  'http://localhost:8000/api/v1/ask-agentic' \
  -H 'accept: application/json' \
  -H 'Content-Type: application/json' \
  -d '{
  "query": "Use the EDCT curator protocol file `docs/ingestion/curator-protocols/faa/edct_curator_protocol.yaml` and the example digest `docs/ingestion/curator-protocols/faa/edct_digest_jo_7110_65bb.md` as the format reference. Write a dyad curation protocol (YAML + markdown) for a group of relevant Schedule F (Form 1040) concepts and rules. Include a diverse mix of instance_type values, with both 'concept' and 'rule' entries.",
  "top_k": 8,
  "use_hybrid": true,
  "model": "llama3.2:1b",
  "domains": ["irs:i1040sf-2025"]
}'
```

**Assert:** answer produces a YAML + markdown dyad with `instance_type: concept`
and `instance_type: rule` instances grounded in `irs:i1040sf-2025`.

**Note:** the query names the EDCT reference files but does not load them
automatically. To make the model follow the format, paste the content of
`edct_curator_protocol.yaml` and selected digest entries at the start of the
`query` string, or use a model with a context window large enough to hold them.
