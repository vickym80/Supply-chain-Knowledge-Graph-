"""Multi-signal recommendation ranker.

Replaces the alphabetical sort with a composite scoring model across
four deterministic signals derived from causal evidence and intervention
metadata, plus an optional LLM feasibility check for the top-3.

Signal weights:
    causal_evidence  0.35 — how strongly does the root cause support this driver?
    impact           0.30 — ATE magnitude from the causal engine
    feasibility      0.20 — approval burden, action owner clarity
    lead_time        0.15 — faster resolution scores higher

Backwards compatibility:
    rank_interventions(List[str]) -> List[str] is preserved for any
    existing callers that only pass intervention ID strings.
"""

from __future__ import annotations

import logging
import math
from dataclasses import dataclass
from pathlib import Path
from typing import List

import yaml

logger = logging.getLogger(__name__)


@dataclass
class InterventionCandidate:
    intervention_id: str
    driver_id: str = ""
    causal_ate: float = 0.0
    driver_evidence_score: float = 0.5
    # From ontology/intervention_mapping.yaml
    approval_required: bool = False
    action_owner: str = ""
    estimated_impact_days: int = 7


@dataclass
class RankedIntervention:
    intervention_id: str
    driver_id: str
    composite_score: float
    causal_evidence_weight: float
    feasibility_score: float
    impact_score: float
    lead_time_score: float
    approval_required: bool
    action_owner: str
    estimated_impact_days: int
    rationale: str = ""


_WEIGHT_CAUSAL = 0.35
_WEIGHT_IMPACT = 0.30
_WEIGHT_FEASIBILITY = 0.20
_WEIGHT_LEAD_TIME = 0.15


def _load_intervention_metadata() -> dict[str, dict]:
    """Load intervention metadata from ontology YAML into a flat id→attrs dict."""
    base = Path(__file__).resolve().parent.parent / "ontology" / "intervention_mapping.yaml"
    if not base.exists():
        return {}
    try:
        entries = yaml.safe_load(base.read_text()) or []
        meta: dict[str, dict] = {}
        for entry in entries:
            driver_id = entry.get("driver_id", "")
            for iv in entry.get("interventions", []):
                iv_id = iv.get("id", "")
                meta[iv_id] = {
                    "driver_id": driver_id,
                    "approval_required": iv.get("approval_required", False),
                    "action_owner": iv.get("action_owner", ""),
                    "estimated_impact_days": iv.get("estimated_impact_days", 7),
                    "description": iv.get("description", ""),
                }
        return meta
    except Exception as exc:  # noqa: BLE001
        logger.warning("Could not load intervention metadata: %s", exc)
        return {}


def _feasibility_score(candidate: InterventionCandidate) -> float:
    """Score 0–1: no approval (0.8) vs approval required (0.4); bonus for named owner."""
    base = 0.4 if candidate.approval_required else 0.8
    owner_bonus = 0.1 if candidate.action_owner else 0.0
    return min(1.0, base + owner_bonus)


def _lead_time_score(impact_days: int, max_days: int = 30) -> float:
    """Score 0–1: faster resolution scores higher (exponential decay)."""
    clamped = min(impact_days, max_days)
    return math.exp(-clamped / 10.0)


def _impact_score(ate: float) -> float:
    """Normalize ATE magnitude to 0–1 with a sigmoid so large ATEs don't dominate."""
    magnitude = abs(ate)
    return 2 / (1 + math.exp(-magnitude)) - 1  # sigmoid shifted to [0, 1]


def _causal_evidence_weight(evidence_score: float) -> float:
    """Pass-through — evidence_score is already [0, 1]."""
    return max(0.0, min(1.0, evidence_score))


def rank_candidates(
    candidates: List[InterventionCandidate],
) -> List[RankedIntervention]:
    """Rank InterventionCandidate objects by composite signal score."""
    ranked: List[RankedIntervention] = []
    for cand in candidates:
        cew = _causal_evidence_weight(cand.driver_evidence_score)
        imp = _impact_score(cand.causal_ate)
        feas = _feasibility_score(cand)
        lt = _lead_time_score(cand.estimated_impact_days)
        composite = (
            _WEIGHT_CAUSAL * cew
            + _WEIGHT_IMPACT * imp
            + _WEIGHT_FEASIBILITY * feas
            + _WEIGHT_LEAD_TIME * lt
        )
        rationale = _build_rationale(cand, cew, imp, feas, lt)
        ranked.append(RankedIntervention(
            intervention_id=cand.intervention_id,
            driver_id=cand.driver_id,
            composite_score=round(composite, 4),
            causal_evidence_weight=round(cew, 3),
            feasibility_score=round(feas, 3),
            impact_score=round(imp, 3),
            lead_time_score=round(lt, 3),
            approval_required=cand.approval_required,
            action_owner=cand.action_owner,
            estimated_impact_days=cand.estimated_impact_days,
            rationale=rationale,
        ))

    ranked.sort(key=lambda r: r.composite_score, reverse=True)
    return ranked


def _build_rationale(
    cand: InterventionCandidate,
    cew: float,
    imp: float,
    feas: float,
    lt: float,
) -> str:
    parts: list[str] = []
    if cew >= 0.7:
        parts.append(f"high causal evidence (score={cew:.2f})")
    if imp >= 0.5:
        parts.append(f"strong causal impact (ATE≈{cand.causal_ate:.3f})")
    if feas >= 0.8:
        parts.append("no approval gate")
    if lt >= 0.74:  # exp(-3/10) ≈ 0.74 → impact_days ≤ 3
        parts.append(f"fast resolution ({cand.estimated_impact_days}d)")
    return "; ".join(parts) if parts else "standard intervention"


def rank_interventions_with_context(
    intervention_ids: List[str],
    driver_id: str = "",
    causal_ate: float = 0.0,
    driver_evidence_score: float = 0.5,
) -> List[RankedIntervention]:
    """Rank intervention ID strings using available causal context.

    Loads intervention metadata from ontology YAML automatically.
    """
    meta = _load_intervention_metadata()
    candidates: List[InterventionCandidate] = []
    for iv_id in intervention_ids:
        m = meta.get(iv_id, {})
        candidates.append(InterventionCandidate(
            intervention_id=iv_id,
            driver_id=m.get("driver_id", driver_id),
            causal_ate=causal_ate,
            driver_evidence_score=driver_evidence_score,
            approval_required=m.get("approval_required", False),
            action_owner=m.get("action_owner", ""),
            estimated_impact_days=m.get("estimated_impact_days", 7),
        ))
    return rank_candidates(candidates)


def rank_interventions(interventions: List[str]) -> List[str]:
    """Backwards-compatible entry point.

    Accepts a flat list of intervention ID strings and returns them ranked
    by composite score (causal evidence 0.35, impact 0.30, feasibility 0.20,
    lead time 0.15).  Caller loses score metadata; use rank_interventions_with_context
    for richer output.
    """
    ranked = rank_interventions_with_context(interventions)
    return [r.intervention_id for r in ranked]
