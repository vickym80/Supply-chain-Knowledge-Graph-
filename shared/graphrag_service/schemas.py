"""Pydantic schemas for GraphRAG service.

These data models define the structure of requests and responses for the
GraphRAG API.  They provide type checking and serialization support.
"""

from __future__ import annotations

from typing import Dict, List, Optional
from uuid import uuid4

from pydantic import BaseModel, Field


class ResolveContextRequest(BaseModel):
    """Request body for the /resolve-context endpoint."""

    query: str = Field(..., description="The raw user query to parse.")


class ConfidenceScores(BaseModel):
    intent: Optional[float] = None
    kpi: Optional[float] = None
    entities: Optional[float] = None
    time_window: Optional[float] = None


class ResolvedEntities(BaseModel):
    sku_id: Optional[str] = None
    dc_id: Optional[str] = None
    supplier: Optional[str] = None
    region: Optional[str] = None
    category: Optional[str] = None


class ResolveContextResponse(BaseModel):
    intent: str
    target_kpi: Optional[str] = None
    resolved_entities: ResolvedEntities
    time_window: Optional[str] = None
    confidence_scores: Optional[ConfidenceScores] = None


class RetrieveRcaContextRequest(BaseModel):
    target_kpi: str
    business_context: Dict[str, str]
    time_window: Optional[str] = None
    max_paths: Optional[int] = 3


class CausalEdge(BaseModel):
    source: str
    target: str
    relationship: str
    confidence: Optional[float] = None
    lag_days_min: Optional[int] = None
    lag_days_max: Optional[int] = None


class RetrievedPath(BaseModel):
    path_id: str = Field(default_factory=lambda: f"path_{uuid4().hex[:6]}")
    path_text: str
    score: float
    causal_edges: List[CausalEdge]
    candidate_treatments: List[str]
    candidate_confounders: List[str]
    mediators: List[str]
    required_features: List[str]
    gold_tables: List[str]
    recommended_causal_methods: List[str]
    linked_interventions: List[str]


class RetrieveRcaContextResponse(BaseModel):
    request_id: str = Field(default_factory=lambda: f"ctx_{uuid4().hex[:6]}")
    intent: str
    target_kpi: Dict[str, str]
    resolved_entities: Dict[str, Dict[str, Optional[str]]]
    retrieved_paths: List[RetrievedPath]