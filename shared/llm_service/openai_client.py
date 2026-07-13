"""OpenAI LLM client implementation.

Implements the LLMClient protocol using the openai Python SDK.
Supports:
  - Structured output via function_calling / json_object response format
  - Streaming via stream=True
  - Async throughout (openai.AsyncOpenAI)
"""

from __future__ import annotations

import json
import logging
from typing import Any, AsyncIterator

from pydantic import BaseModel

logger = logging.getLogger(__name__)

# Agentic tool definitions shared with the orchestration layer
SUPPLY_CHAIN_TOOLS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "check_graph_path_exists",
            "description": "Verify that a causal path exists in the supply chain ontology graph.",
            "parameters": {
                "type": "object",
                "properties": {
                    "source_node": {"type": "string", "description": "Source node ID"},
                    "target_node": {"type": "string", "description": "Target node ID"},
                },
                "required": ["source_node", "target_node"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_node_properties",
            "description": "Retrieve properties of an ontology node for grounding.",
            "parameters": {
                "type": "object",
                "properties": {"node_id": {"type": "string"}},
                "required": ["node_id"],
            },
        },
    },
]

EXPLANATION_SYSTEM = """You are a senior supply chain analyst writing a root cause analysis report.

Format your entire response using exactly these four markdown sections (use ## for headings):

## Root Cause
Identify the primary driver in 1-2 sentences. Name the specific node (e.g. **forecast_error**) and cite its evidence score.

## Causal Chain
Show the causal pathway using → notation (e.g. forecast_error → low_inventory_cover → stockout_rate).
Explain each link in the chain in one sentence.

## Supporting Evidence
Bullet list of key metric changes from the evidence. Format each as:
- metric_name: baseline_value → current_value (direction and magnitude)

## Recommended Actions
Numbered list of 2-3 specific interventions directly tied to the root causes above. Include expected impact where the evidence supports it.

Rules:
- Under 320 words total.
- Use node names from the evidence exactly as given.
- Do not speculate beyond the provided data.
- Every factual claim must reference a node, edge, or metric from the RCA context."""


class OpenAIClient:
    """Async OpenAI client implementing the LLMClient protocol."""

    def __init__(self, api_key: str, model: str = "gpt-4o") -> None:
        try:
            from openai import AsyncOpenAI  # type: ignore[import]
        except ImportError as exc:
            raise ImportError("Install the openai package: pip install openai") from exc

        import httpx
        self._client = AsyncOpenAI(
            api_key=api_key,
            http_client=httpx.AsyncClient(timeout=httpx.Timeout(30.0, connect=10.0)),
        )
        self._model = model
        logger.info("OpenAI client initialised (model=%s)", model)

    async def structured_completion(
        self,
        system: str,
        user: str,
        output_schema: type[BaseModel],
        tools: list[dict[str, Any]] | None = None,
    ) -> BaseModel:
        """Extract a Pydantic object from the model using JSON mode."""
        messages = [
            {"role": "system", "content": system},
            {"role": "user", "content": user},
        ]
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=messages,
            response_format={"type": "json_object"},
            tools=tools or [],
            temperature=0.0,
        )
        raw = response.choices[0].message.content or "{}"
        data = json.loads(raw)
        return output_schema.model_validate(data)

    async def stream_explanation(
        self,
        rca_context: str,
        query: str,
    ) -> AsyncIterator[str]:
        """Stream explanation tokens for a given RCA context."""
        user_message = (
            f"Original question: {query}\n\n"
            f"RCA findings:\n{rca_context}\n\n"
            "Provide a grounded explanation with specific root causes and recommended actions."
        )
        stream = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": EXPLANATION_SYSTEM},
                {"role": "user", "content": user_message},
            ],
            stream=True,
            temperature=0.3,
        )
        async for chunk in stream:
            delta = chunk.choices[0].delta.content
            if delta:
                yield delta

    async def complete(self, system: str, user: str) -> str:
        response = await self._client.chat.completions.create(
            model=self._model,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": user},
            ],
            temperature=0.0,
        )
        return response.choices[0].message.content or ""
