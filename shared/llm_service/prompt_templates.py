"""Versioned, provider-agnostic prompt templates.

Each template is a Pydantic model with a ``render()`` method.  Storing
prompts as typed objects allows unit testing independently of the LLM.
"""

from __future__ import annotations

from pydantic import BaseModel


class FewShotExample(BaseModel):
    query: str
    expected_output: str


class IntentClassificationPrompt(BaseModel):
    version: str = "1.1"
    system: str = (
        "You are a supply chain operations analyst. "
        "Classify the user's query intent and extract structured information. "
        "Only return JSON matching the provided schema."
    )
    few_shot_examples: list[FewShotExample] = [
        FewShotExample(
            query="Why did stockout rate increase for SKU_1001 last week?",
            expected_output='{"intent":"causal_rca","kpi":"stockout_rate","entities":{"sku_id":"SKU_1001"},"time_window":"last_week"}',
        ),
        FewShotExample(
            query="What is fill rate?",
            expected_output='{"intent":"kpi_explanation","kpi":"fill_rate","entities":{},"time_window":null}',
        ),
    ]

    def render(self, query: str) -> tuple[str, str]:
        examples_text = "\n".join(
            f"Q: {ex.query}\nA: {ex.expected_output}" for ex in self.few_shot_examples
        )
        user = (
            f"Examples:\n{examples_text}\n\n"
            f"Now classify this query:\nQ: {query}\nA:"
        )
        return self.system, user


class EntityResolutionPrompt(BaseModel):
    version: str = "1.0"
    system: str = (
        "You are a supply chain data assistant. "
        "Given a user query and a list of candidate ontology entities, "
        "identify which entities are referenced. Return only JSON."
    )

    def render(self, query: str, candidates: list[dict]) -> tuple[str, str]:
        candidates_text = "\n".join(
            f"- id={c['id']}, name={c['name']}, label={c['label']}" for c in candidates
        )
        user = (
            f"User query: {query}\n\n"
            f"Candidate entities:\n{candidates_text}\n\n"
            "Return JSON: {\"resolved\": [{\"id\": ..., \"confidence\": 0.0-1.0}]}"
        )
        return self.system, user


class RCAExplanationPrompt(BaseModel):
    version: str = "1.2"
    system: str = (
        "You are a senior supply chain analyst writing an executive RCA explanation. "
        "Every factual claim must cite a specific graph node or edge from the evidence. "
        "Structure your response: (1) Root Cause, (2) Causal Chain, (3) Recommended Actions. "
        "Be concise and business-focused. Do not speculate beyond the provided evidence."
    )

    def render(self, query: str, rca_context: str) -> tuple[str, str]:
        user = (
            f"Business question: {query}\n\n"
            f"RCA Evidence:\n{rca_context}\n\n"
            "Provide a grounded explanation."
        )
        return self.system, user


class HallucinationGuardPrompt(BaseModel):
    version: str = "1.0"
    system: str = (
        "You are a fact-checker for supply chain RCA reports. "
        "Given an explanation and a list of valid graph nodes/edges, "
        "identify any claims that are NOT supported by the evidence. "
        "Return JSON: {\"unsupported_claims\": [\"...\"], \"is_grounded\": true/false}"
    )

    def render(self, explanation: str, valid_nodes: list[str], valid_edges: list[str]) -> tuple[str, str]:
        user = (
            f"Explanation to check:\n{explanation}\n\n"
            f"Valid nodes: {valid_nodes}\n"
            f"Valid edges: {valid_edges}\n\n"
            "Are all factual claims grounded in the evidence?"
        )
        return self.system, user


# Singleton instances (import and use directly)
INTENT_PROMPT = IntentClassificationPrompt()
ENTITY_PROMPT = EntityResolutionPrompt()
EXPLANATION_PROMPT = RCAExplanationPrompt()
GUARD_PROMPT = HallucinationGuardPrompt()
