"""Anthropic Claude LLM client implementation.

Implements the LLMClient protocol using the anthropic Python SDK.
Supports:
  - Structured output via tool_use (forces JSON extraction)
  - Streaming via stream context manager
  - Async throughout (anthropic.AsyncAnthropic)
"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

from pydantic import BaseModel

logger = logging.getLogger(__name__)

EXPLANATION_SYSTEM = """You are a senior supply chain analyst explaining root cause analysis results.
Provide a clear, business-friendly explanation grounded in the causal evidence provided.
Cite specific graph nodes and relationships when making causal claims.
Be concise and actionable — recommend interventions directly tied to root causes.
Do not speculate beyond the evidence in the RCA context."""

# Tool definition for forcing structured JSON output from Claude
def _build_extraction_tool(schema: type[BaseModel]) -> dict[str, Any]:
    return {
        "name": "extract_structured_output",
        "description": "Extract the structured output matching the required schema.",
        "input_schema": schema.model_json_schema(),
    }


class ClaudeClient:
    """Async Anthropic Claude client implementing the LLMClient protocol."""

    def __init__(self, api_key: str, model: str = "claude-sonnet-4-6") -> None:
        try:
            import anthropic  # type: ignore[import]
        except ImportError as exc:
            raise ImportError("Install the anthropic package: pip install anthropic") from exc

        self._client = anthropic.AsyncAnthropic(api_key=api_key)
        self._model = model
        logger.info("Claude client initialised (model=%s)", model)

    async def structured_completion(
        self,
        system: str,
        user: str,
        output_schema: type[BaseModel],
        tools: list[dict[str, Any]] | None = None,
    ) -> BaseModel:
        """Use Claude tool_use to force structured JSON output."""
        extraction_tool = _build_extraction_tool(output_schema)
        all_tools = [extraction_tool] + (tools or [])

        response = await self._client.messages.create(
            model=self._model,
            max_tokens=2048,
            system=system,
            messages=[{"role": "user", "content": user}],
            tools=all_tools,
            tool_choice={"type": "tool", "name": "extract_structured_output"},
        )
        for block in response.content:
            if block.type == "tool_use" and block.name == "extract_structured_output":
                return output_schema.model_validate(block.input)

        raise ValueError("Claude did not return a tool_use block with structured output")

    async def stream_explanation(
        self,
        rca_context: str,
        query: str,
    ) -> AsyncIterator[str]:
        """Stream explanation tokens using Claude's streaming API."""
        user_message = (
            f"Original question: {query}\n\n"
            f"RCA findings:\n{rca_context}\n\n"
            "Provide a grounded explanation with specific root causes and recommended actions."
        )
        async with self._client.messages.stream(
            model=self._model,
            max_tokens=1024,
            system=EXPLANATION_SYSTEM,
            messages=[{"role": "user", "content": user_message}],
        ) as stream:
            async for text in stream.text_stream:
                yield text

    async def complete(self, system: str, user: str) -> str:
        response = await self._client.messages.create(
            model=self._model,
            max_tokens=1024,
            system=system,
            messages=[{"role": "user", "content": user}],
        )
        return response.content[0].text if response.content else ""
