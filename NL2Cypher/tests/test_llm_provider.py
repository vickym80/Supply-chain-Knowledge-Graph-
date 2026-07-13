"""Azure OpenAI connectivity smoke test for NL2Cypher's LLM provider.

Direct live test from the NL2Cypher directory:

    ./.venv/bin/python tests/test_llm_provider.py

Pytest live test, explicit opt-in:

    RUN_AZURE_OPENAI_CONNECTIVITY_TEST=1 ./.venv/bin/python -m pytest tests/test_llm_provider.py -q
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

try:
    import pytest
except ImportError:  # Direct execution only needs runtime dependencies.
    pytest = None  # type: ignore[assignment]

PROJECT_DIR = Path(__file__).resolve().parents[1]
PACKAGE_PARENT = PROJECT_DIR.parent
for path in (PROJECT_DIR, PACKAGE_PARENT):
    if str(path) not in sys.path:
        sys.path.insert(0, str(path))

from config.settings import Settings  # noqa: E402
from NL2Cypher.llm_provider import build_llm  # noqa: E402
from neo4j_graphrag.llm import AzureOpenAILLM  # noqa: E402

EXPECTED_TEXT = "Azure OpenAI connectivity OK"


def _load_azure_settings() -> Settings:
    return Settings(_env_file=PROJECT_DIR / ".env")


def _validate_azure_settings(settings: Settings) -> None:
    if settings.llm_provider != "azure_openai":
        raise ValueError(
            "Set LLM_PROVIDER=azure_openai in .env to test Azure OpenAI connectivity"
        )

    missing = [
        name
        for name, value in {
            "AZURE_OPENAI_API_KEY": settings.azure_openai_api_key,
            "AZURE_OPENAI_ENDPOINT": settings.azure_openai_endpoint,
            "AZURE_OPENAI_API_VERSION": settings.azure_openai_api_version,
            "AZURE_OPENAI_DEPLOYMENT": settings.azure_openai_deployment,
        }.items()
        if not value
    ]
    if missing:
        raise ValueError(f"Missing Azure OpenAI settings: {', '.join(missing)}")


def check_azure_openai_connectivity() -> str:
    """Build the Azure OpenAI LLM from .env and make one live request."""
    settings = _load_azure_settings()
    _validate_azure_settings(settings)

    llm = build_llm(settings)
    if not isinstance(llm, AzureOpenAILLM):
        raise AssertionError(f"Expected AzureOpenAILLM, got {type(llm).__name__}")

    print(f"LLM provider: {settings.llm_provider}")
    print(f"LLM client:   {type(llm).__name__}")
    print(f"Deployment:   {llm.model_name}")

    response = llm.invoke(f"Reply with exactly this text: {EXPECTED_TEXT}")
    content = response.content.strip()
    print(f"Response:     {content}")

    if EXPECTED_TEXT not in content:
        raise AssertionError(
            "Azure OpenAI responded, but did not return the expected confirmation text"
        )
    return content


def test_azure_openai_connectivity_from_env() -> None:
    if os.getenv("RUN_AZURE_OPENAI_CONNECTIVITY_TEST") != "1":
        if pytest is None:
            raise RuntimeError("pytest is required to skip this test")
        pytest.skip("set RUN_AZURE_OPENAI_CONNECTIVITY_TEST=1 to run live Azure test")

    check_azure_openai_connectivity()


def main() -> int:
    try:
        check_azure_openai_connectivity()
    except Exception as exc:  # noqa: BLE001 - CLI smoke test should surface every failure
        print(f"Status:       Azure OpenAI connectivity failed: {exc}", file=sys.stderr)
        return 1

    print("Status:       Azure OpenAI connectivity confirmed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
