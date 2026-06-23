"""LLM client factory.

Returns the correct LLMClient implementation based on settings.llm_provider.
Validates that the required API key is present before constructing the client.
"""

from __future__ import annotations

import logging
from typing import Any

from config.settings import Settings

logger = logging.getLogger(__name__)

_cached_client: Any = None
_cached_provider: str | None = None


def get_llm_client(settings: Settings):  # type: ignore[return]
    """Return a module-level singleton LLMClient for the configured provider.

    Raises:
        ValueError: if the provider is unknown or the API key is missing.
    """
    global _cached_client, _cached_provider
    provider = settings.llm_provider.lower()
    if _cached_client is not None and _cached_provider == provider:
        return _cached_client

    if provider == "openai":
        if not settings.openai_api_key:
            raise ValueError("OPENAI_API_KEY is required when llm_provider=openai")
        from .openai_client import OpenAIClient
        logger.info("LLM provider: OpenAI (model=%s)", settings.openai_model)
        _cached_client = OpenAIClient(
            api_key=settings.openai_api_key.get_secret_value(),
            model=settings.openai_model,
        )
        _cached_provider = provider
        return _cached_client

    if provider == "claude":
        if not settings.anthropic_api_key:
            raise ValueError("ANTHROPIC_API_KEY is required when llm_provider=claude")
        from .claude_client import ClaudeClient
        logger.info("LLM provider: Claude (model=%s)", settings.anthropic_model)
        _cached_client = ClaudeClient(
            api_key=settings.anthropic_api_key.get_secret_value(),
            model=settings.anthropic_model,
        )
        _cached_provider = provider
        return _cached_client

    raise ValueError(f"Unknown llm_provider: '{provider}'. Choose 'openai' or 'claude'.")
