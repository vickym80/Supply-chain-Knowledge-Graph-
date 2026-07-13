"""Builds a neo4j_graphrag-compatible LLM client from this project's existing settings.

Deliberately does NOT reuse llm_service.llm_factory.get_llm_client(): that factory
returns clients implementing this repo's own LLMClient Protocol
(llm_service/base_client.py), not neo4j_graphrag.llm.LLMInterface. Both read the
same underlying .env values (LLM_PROVIDER, OPENAI_API_KEY, AZURE_OPENAI_*, etc.) via
config.settings.get_settings(), so the two stay consistent without being coupled.
"""

from __future__ import annotations

import sys

from neo4j_graphrag.llm import AnthropicLLM, AzureOpenAILLM, LLMInterface, OpenAILLM

from config.settings import Settings, get_settings


def build_llm(settings: Settings | None = None) -> LLMInterface:
    settings = settings or get_settings()

    if settings.llm_provider == "openai":
        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        return OpenAILLM(
            model_name=settings.openai_model,
            api_key=settings.openai_api_key.get_secret_value(),
        )

    if settings.llm_provider == "azure_openai":
        api_key = settings.azure_openai_api_key
        endpoint = settings.azure_openai_endpoint
        api_version = settings.azure_openai_api_version
        deployment = settings.azure_openai_deployment
        missing = [
            name
            for name, value in {
                "AZURE_OPENAI_API_KEY": api_key,
                "AZURE_OPENAI_ENDPOINT": endpoint,
                "AZURE_OPENAI_API_VERSION": api_version,
                "AZURE_OPENAI_DEPLOYMENT": deployment,
            }.items()
            if not value
        ]
        if missing:
            raise ValueError(
                f"{', '.join(missing)} required when LLM_PROVIDER=azure_openai"
            )
        assert api_key is not None
        assert endpoint is not None
        assert api_version is not None
        assert deployment is not None
        return AzureOpenAILLM(
            model_name=deployment,
            api_key=api_key.get_secret_value(),
            azure_endpoint=endpoint,
            api_version=api_version,
        )

    if settings.llm_provider == "claude":
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when LLM_PROVIDER=claude")
        return AnthropicLLM(
            model_name=settings.anthropic_model,
            api_key=settings.anthropic_api_key.get_secret_value(),
        )

    raise ValueError(f"Unsupported LLM_PROVIDER for NL2Cypher: {settings.llm_provider!r}")


def main() -> int:
    """Run a minimal live connectivity check for the configured LLM provider."""
    try:
        settings = get_settings()
        llm = build_llm(settings)
        print(f"LLM provider: {settings.llm_provider}")
        print(f"LLM client:   {type(llm).__name__}")
        print(f"Model:        {llm.model_name}")

        response = llm.invoke(
            "Reply with exactly this text and nothing else: LLM connectivity OK"
        )
        content = response.content.strip()
        print(f"Response:     {content}")

        if "LLM connectivity OK" not in content:
            print(
                "Connectivity check reached the LLM, but the response did not match "
                "the expected confirmation text.",
                file=sys.stderr,
            )
            return 1

        print("Status:       LLM connectivity confirmed")
        return 0
    except Exception as exc:  # noqa: BLE001 - command-line smoke test should surface all failures
        print(f"Status:       LLM connectivity failed: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
