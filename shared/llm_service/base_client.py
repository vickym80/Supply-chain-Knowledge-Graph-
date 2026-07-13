"""Abstract LLM client protocol.

All provider implementations (OpenAI, Claude) satisfy this interface so
callers never depend on a specific provider.
"""

from __future__ import annotations

from typing import Any, AsyncIterator, Protocol, runtime_checkable

from pydantic import BaseModel


@runtime_checkable
class LLMClient(Protocol):
    """Provider-agnostic LLM interface."""

    async def structured_completion(
        self,
        system: str,
        user: str,
        output_schema: type[BaseModel],
        tools: list[dict[str, Any]] | None = None,
    ) -> BaseModel:
        """Return a validated Pydantic object extracted from the LLM response."""
        ...

    async def stream_explanation(
        self,
        rca_context: str,
        query: str,
    ) -> AsyncIterator[str]:
        """Yield explanation tokens as an async stream."""
        ...

    async def complete(self, system: str, user: str) -> str:
        """Simple non-structured completion — returns raw text."""
        ...
