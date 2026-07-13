"""Pydantic schemas for the RCA agent.

These data models define the structures used by the RCA agent to receive
context from GraphRAG and return ranked root causes with evidence.
"""

from __future__ import annotations

from typing import Dict, List, Optional

from pydantic import BaseModel, Field


class CandidatePathInput(BaseModel):
    path_id: str
    candidate_treatments: List[str]
    candidate_confounders: List[str]
    mediators: List[str]
    required_features: List[str]
    gold_tables: List[str]
    recommended_causal_methods: List[str]


class RCAInput(BaseModel):
    target_kpi: str
    business_context: Dict[str, str]
    candidate_paths: List[CandidatePathInput]


class MetricEvidence(BaseModel):
    metric: str
    baseline: float
    current: float
    change: float


class CausalEffect(BaseModel):
    estimate: float
    p_value: Optional[float]
    p_value_available: bool = True
    confidence_interval: List[float]


class RCARootCause(BaseModel):
    root_cause: str
    evidence_score: float
    causal_path: str
    metric_evidence: List[MetricEvidence]
    causal_effect: Optional[CausalEffect] = None
    recommended_actions: List[str]
    data_source_degraded: bool = False


class RCAOutput(BaseModel):
    target_kpi: str
    rca_summary: str
    ranked_root_causes: List[RCARootCause]
    overall_confidence: float = Field(default=0.8)