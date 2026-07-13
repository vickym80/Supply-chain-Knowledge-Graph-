# NL2Cypher Troubleshooting Context

This file is intended as a compact project map for GitHub Copilot or another coding assistant when troubleshooting the NL2Cypher POC.

Do not paste secrets from `.env` into prompts. The project reads secrets locally through `config/settings.py`.

## Project Purpose

NL2Cypher is a standalone proof of concept that converts natural-language questions into read-only Cypher queries against a Neo4j supply-chain knowledge graph.

The core runtime flow is:

1. `cli.py` or `service.py` receives a user question.
2. `engine.py` creates a Neo4j driver, loads either live or curated schema context, and builds an LLM via `llm_provider.py`.
3. `neo4j_graphrag.retrievers.Text2CypherRetriever` asks the LLM to generate Cypher.
4. The retriever rejects non-read-only Cypher.
5. Results are returned as plain dictionaries and optionally appended through `results_writer.py`.

## Current Provider Support

`llm_provider.py` supports:

- `LLM_PROVIDER=openai`
- `LLM_PROVIDER=azure_openai`
- `LLM_PROVIDER=claude`

Azure provider aliases normalized by `config/settings.py`:

- `azureOpenAI`
- `azure-openai`
- `azure_openai`

## Environment Variables

Required for Neo4j:

```env
NEO4J_URI=bolt://localhost:7687
NEO4J_USER=neo4j
NEO4J_PASSWORD=...
NEO4J_DATABASE=neo4j
```

OpenAI:

```env
LLM_PROVIDER=openai
OPENAI_API_KEY=...
OPENAI_MODEL=gpt-4o-mini
```

Azure OpenAI:

```env
LLM_PROVIDER=azure_openai
AZURE_OPENAI_API_KEY=...
AZURE_OPENAI_ENDPOINT=https://<resource>.openai.azure.com/
AZURE_OPENAI_API_VERSION=...
AZURE_OPENAI_DEPLOYMENT=<deployment-name>
```

Claude:

```env
LLM_PROVIDER=claude
ANTHROPIC_API_KEY=...
ANTHROPIC_MODEL=claude-sonnet-4-6
```

## Project Structure

```text
NL2Cypher/
├── .env                         # Local secrets/config; ignored by git
├── .gitignore                   # Ignore rules for venvs, env files, caches, build outputs
├── COPILOT_TROUBLESHOOTING_CONTEXT.md
├── Readme.md                    # Long implementation notes and captured POC results
├── __init__.py                  # Package docstring
├── cli.py                       # CLI entry point for one-off natural-language queries
├── config/
│   ├── __init__.py
│   └── settings.py              # Pydantic settings loaded from .env/environment
├── engine.py                    # NL2CypherEngine, Neo4j driver, schema loading, retriever setup
├── examples.py                  # Few-shot NL-to-Cypher examples and schema steering rules
├── llm_provider.py              # Builds OpenAI, Azure OpenAI, or Anthropic GraphRAG LLM client
├── requirements/
│   ├── base.txt                 # Runtime dependencies
│   └── dev.txt                  # Test/dev dependencies
├── results/
│   └── nl2cypher_log.txt        # Local run log; mutable runtime output
├── results_writer.py            # Appends query/result runs to results log
├── schema_context.py            # Curated schema context fallback
├── schema_diff.py               # Compares curated schema labels against live Neo4j schema
├── service.py                   # Standalone FastAPI app on port 9060
├── start_nl2cypher.sh           # Starts the FastAPI service using .venv
└── tests/
    ├── __init__.py
    ├── test_llm_provider.py     # LLM provider connectivity smoke test
    └── test_nl2cypher.py        # Live Neo4j + LLM integration tests
```

Ignored/local generated items commonly present:

```text
.venv/
__pycache__/
.DS_Store
*.pyc
```

## File Responsibilities

### `config/settings.py`

Defines `Settings`, loaded from `.env` by `pydantic-settings`.

Important fields:

- `llm_provider`
- `openai_api_key`, `openai_model`
- `azure_openai_api_key`, `azure_openai_endpoint`, `azure_openai_api_version`, `azure_openai_deployment`
- `anthropic_api_key`, `anthropic_model`
- `neo4j_uri`, `neo4j_user`, `neo4j_password`, `neo4j_database`

Troubleshooting focus:

- Verify provider spelling normalizes to `openai`, `azure_openai`, or `claude`.
- Verify required provider-specific settings are present.
- Do not print secret values; print booleans only.

### `llm_provider.py`

Builds a `neo4j_graphrag.llm.LLMInterface` instance for the current provider.

Branches:

- OpenAI: returns `OpenAILLM(model_name=settings.openai_model, api_key=...)`
- Azure OpenAI: returns `AzureOpenAILLM(model_name=settings.azure_openai_deployment, api_key=..., azure_endpoint=..., api_version=...)`
- Claude: returns `AnthropicLLM(model_name=settings.anthropic_model, api_key=...)`

It can also be run directly:

```bash
./.venv/bin/python llm_provider.py
```

Expected success:

```text
Status:       LLM connectivity confirmed
```

### `engine.py`

Creates the full NL2Cypher runtime:

- Creates Neo4j driver.
- Loads live schema via `neo4j_graphrag.schema.get_schema()` when `schema_source="live"`.
- Loads curated schema from `schema_context.py` when `schema_source="curated"`.
- Builds LLM through `build_llm(settings)`.
- Creates `Text2CypherRetriever`.
- Formats Neo4j rows as dictionaries.

Important behavior:

- Live schema mode requires APOC in Neo4j.
- Curated schema mode avoids APOC but can drift.
- Retriever should refuse write queries.

### `cli.py`

Manual query runner:

```bash
PYTHONPATH="$(pwd)/.." ./.venv/bin/python -m NL2Cypher.cli --curated-schema "List all KPIs"
```

Useful flags:

- `--curated-schema`
- `--no-save`
- `--save-to <path>`

### `service.py`

Standalone FastAPI app for local POC use.

Start:

```bash
./start_nl2cypher.sh
```

Query:

```bash
curl -X POST http://localhost:9060/nl2cypher/query \
  -H 'Content-Type: application/json' \
  -d '{"question":"List all KPIs","max_rows":10,"save":false}'
```

### `tests/test_llm_provider.py`

Direct Azure OpenAI connectivity check:

```bash
./.venv/bin/python tests/test_llm_provider.py
```

Pytest live check, opt-in only:

```bash
RUN_AZURE_OPENAI_CONNECTIVITY_TEST=1 ./.venv/bin/python -m pytest tests/test_llm_provider.py -q
```

The pytest test skips unless `RUN_AZURE_OPENAI_CONNECTIVITY_TEST=1` is set, so normal test runs do not depend on Azure credentials/network.

### `tests/test_nl2cypher.py`

Live integration tests. These require:

- Running Neo4j instance.
- Valid LLM provider credentials.
- APOC when using live schema.
- `pytest` from `requirements/dev.txt`.

Run:

```bash
PYTHONPATH="$(pwd)/.." ./.venv/bin/python -m pytest tests/test_nl2cypher.py -q
```

## Safe Verification Commands

Compile core files:

```bash
./.venv/bin/python -m compileall llm_provider.py config/settings.py engine.py tests/test_llm_provider.py
```

Check loaded provider without printing secrets:

```bash
./.venv/bin/python - <<'PY'
from pathlib import Path
from config.settings import Settings

settings = Settings(_env_file=Path(".env"))
print("llm_provider=", settings.llm_provider)
print("openai_model=", settings.openai_model)
print("has_openai_key=", bool(settings.openai_api_key))
print("has_azure_key=", bool(settings.azure_openai_api_key))
print("has_azure_endpoint=", bool(settings.azure_openai_endpoint))
print("has_azure_api_version=", bool(settings.azure_openai_api_version))
print("has_azure_deployment=", bool(settings.azure_openai_deployment))
PY
```

Check provider construction without making API calls:

```bash
./.venv/bin/python - <<'PY'
from pydantic import SecretStr
from config.settings import Settings
from llm_provider import build_llm
from neo4j_graphrag.llm import AzureOpenAILLM, OpenAILLM, AnthropicLLM

azure = Settings(
    _env_file=None,
    llm_provider="azureOpenAI",
    azure_openai_api_key=SecretStr("dummy"),
    azure_openai_endpoint="https://example.openai.azure.com/",
    azure_openai_api_version="2024-02-15-preview",
    azure_openai_deployment="deployment",
)
assert isinstance(build_llm(azure), AzureOpenAILLM)

openai = Settings(_env_file=None, llm_provider="openai", openai_api_key=SecretStr("dummy"))
assert isinstance(build_llm(openai), OpenAILLM)

claude = Settings(_env_file=None, llm_provider="claude", anthropic_api_key=SecretStr("dummy"))
assert isinstance(build_llm(claude), AnthropicLLM)
print("provider construction checks passed")
PY
```

Live OpenAI connectivity:

```bash
./.venv/bin/python llm_provider.py
```

Live Azure OpenAI connectivity:

```bash
./.venv/bin/python tests/test_llm_provider.py
```

## Common Troubleshooting Notes

### `Connection error.`

Likely causes:

- Local network is blocked.
- Sandbox or VPN blocks outbound API calls.
- Azure endpoint is wrong.
- OpenAI/Azure service is unreachable.

First verify that provider construction works before debugging credentials.

### `OPENAI_API_KEY is required when LLM_PROVIDER=openai`

`.env` is missing `OPENAI_API_KEY`, or `Settings` is not loading the expected `.env`.

### `Set LLM_PROVIDER=azure_openai`

The Azure smoke test only validates Azure. Set:

```env
LLM_PROVIDER=azure_openai
```

### `Missing Azure OpenAI settings`

Ensure these are all present:

```env
AZURE_OPENAI_API_KEY=...
AZURE_OPENAI_ENDPOINT=...
AZURE_OPENAI_API_VERSION=...
AZURE_OPENAI_DEPLOYMENT=...
```

### Live schema fetch failed

`engine.py` defaults to `schema_source="live"`, which requires APOC. Use curated schema to isolate LLM/provider issues:

```bash
PYTHONPATH="$(pwd)/.." ./.venv/bin/python -m NL2Cypher.cli --curated-schema --no-save "List all KPIs"
```

### Pytest not installed

Install dev dependencies:

```bash
./.venv/bin/pip install -r requirements/dev.txt
```

## Current Known Local State

At the time this context file was created, the working tree had edits in:

- `config/settings.py`
- `llm_provider.py`
- `Readme.md`
- `results/nl2cypher_log.txt`
- `tests/test_llm_provider.py`

`results/nl2cypher_log.txt` is runtime output and may be dirty from manual runs.
