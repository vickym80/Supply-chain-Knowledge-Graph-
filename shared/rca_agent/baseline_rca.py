"""Baseline RCA using XGBoost + SHAP feature importance.

Replaces the random-number generator with a real feature importance ranking.
When XGBoost / SHAP are not installed, falls back to a statistical approach
(variance-based ranking) so the pipeline always produces a result.
"""

from __future__ import annotations

import logging

from .databricks_client import fetch_features, fetch_kpi
from .schemas import MetricEvidence, RCAInput, RCARootCause

logger = logging.getLogger(__name__)


def _rank_by_shap(df, treatment_features: list[str], outcome_col: str) -> dict[str, float]:
    """Return a dict of feature → importance score (SHAP preferred, XGBoost gain fallback).

    XGBoost ≥2.0 stores base_score as '[4.6331668E-1]' in the model JSON,
    which shap.TreeExplainer cannot parse.  When SHAP fails we fall back to
    XGBoost's built-in gain-based feature_importances_ which is equivalent
    for ranking purposes and has no version constraints.
    """
    try:
        import numpy as np
        import xgboost as xgb  # type: ignore[import]
    except ImportError:
        return {}

    X = df[treatment_features].fillna(0)
    y = df[outcome_col].fillna(0)

    # n_jobs=1 disables XGBoost's OpenMP thread pool, preventing a segfault
    # when PyTorch (sentence-transformers) has already loaded its own libomp.
    model = xgb.XGBRegressor(n_estimators=50, max_depth=3, random_state=42, n_jobs=1)
    model.fit(X, y)

    try:
        import shap  # type: ignore[import]
        explainer = shap.TreeExplainer(model)
        shap_values = explainer.shap_values(X)
        mean_abs = dict(zip(treatment_features, np.abs(shap_values).mean(axis=0).tolist()))
    except Exception:
        # XGBoost 2.x + old SHAP incompatibility — use built-in gain importance
        raw = model.feature_importances_.tolist()
        mean_abs = dict(zip(treatment_features, raw))

    total = sum(mean_abs.values()) or 1.0
    return {k: v / total for k, v in mean_abs.items()}


def _rank_by_variance(df, treatment_features: list[str], outcome_col: str) -> dict[str, float]:
    """Fallback: rank features by absolute correlation with outcome."""
    import numpy as np
    scores: dict[str, float] = {}
    y = df[outcome_col].fillna(0).values if outcome_col in df.columns else None
    for feat in treatment_features:
        if feat not in df.columns:
            continue
        x = df[feat].fillna(0).values
        try:
            corr = abs(float(np.corrcoef(x, y)[0, 1])) if y is not None else 0.5
            scores[feat] = corr if not (corr != corr) else 0.3  # NaN → 0.3
        except Exception:  # noqa: BLE001
            scores[feat] = 0.3
    return scores


def run_baseline_rca(rca_input: RCAInput) -> list[RCARootCause]:
    """Execute baseline RCA for each candidate path.

    Uses XGBoost + SHAP when available, otherwise falls back to correlation
    ranking.  Always returns a deterministic (non-random) result.

    Returns:
        Root causes sorted by evidence_score descending.
    """
    root_causes: list[RCARootCause] = []

    for path in rca_input.candidate_paths:
        root_cause_name = (
            path.candidate_treatments[0] if path.candidate_treatments else "unknown_driver"
        )

        # Fetch feature data
        feature_data = fetch_features(
            rca_input.business_context,
            path.required_features,
            path.gold_tables,
            rca_input.business_context.get("time_window", ""),
        )

        # Determine outcome column
        outcome_col = _resolve_outcome_col(rca_input.target_kpi, list(feature_data.keys()))

        metric_evidence: list[MetricEvidence] = []
        importance_scores: dict[str, float] = {}

        try:
            import pandas as pd
            df = pd.DataFrame(feature_data)

            if not df.empty and outcome_col in df.columns:
                available_treatments = [f for f in path.candidate_treatments if f in df.columns]
                if available_treatments:
                    importance_scores = _rank_by_shap(df, available_treatments, outcome_col)
                    if not importance_scores:
                        importance_scores = _rank_by_variance(df, available_treatments, outcome_col)

            # Build metric evidence from actual feature deltas
            for feat in path.required_features:
                values = feature_data.get(feat, [])
                if len(values) >= 2:
                    import numpy as np
                    half = len(values) // 2
                    baseline = round(float(np.mean(values[:half])), 4)
                    current = round(float(np.mean(values[half:])), 4)
                else:
                    baseline, current = (values[0] if values else 0.0), (values[-1] if values else 0.0)
                change = round(current - baseline, 4)
                metric_evidence.append(MetricEvidence(
                    metric=feat, baseline=baseline, current=current, change=change
                ))
        except Exception as exc:  # noqa: BLE001
            logger.warning("Feature analysis failed for %s: %s", root_cause_name, exc)

        # Compute evidence score — pass the specific treatment feature so SHAP
        # score is not inflated by taking max() across all features (C6 fix)
        evidence_score = _compute_evidence_score(
            importance_scores, metric_evidence, treatment_feature=root_cause_name
        )

        # Fetch KPI baseline vs current
        fetch_kpi(
            rca_input.business_context,
            rca_input.target_kpi,
            rca_input.business_context.get("time_window", ""),
        )

        root_causes.append(RCARootCause(
            root_cause=root_cause_name,
            evidence_score=evidence_score,
            causal_path=" → ".join(path.mediators + [rca_input.target_kpi]),
            metric_evidence=metric_evidence,
            causal_effect=None,
            recommended_actions=_get_default_actions(root_cause_name),
        ))

    root_causes.sort(key=lambda rc: rc.evidence_score, reverse=True)
    return root_causes


def _resolve_outcome_col(target_kpi: str, available_cols: list[str]) -> str:
    candidates = [target_kpi, f"{target_kpi}_flag", "stockout_flag", "fill_rate", "inventory_cover_days"]
    for col in candidates:
        if col in available_cols:
            return col
    return available_cols[-1] if available_cols else target_kpi


def _compute_evidence_score(
    importance: dict[str, float],
    evidence: list[MetricEvidence],
    treatment_feature: str = "",
) -> float:
    """Combine SHAP importance and metric delta into a [0, 1] score.

    C6 fix: use the treatment-specific SHAP importance, not max() across all
    features.  max() systematically favours shorter paths (fewer features
    means higher max share) regardless of actual predictive signal.
    """
    if importance and treatment_feature and treatment_feature in importance:
        shap_score = importance[treatment_feature]
    elif importance:
        # Treatment not found by exact match: use geometric mean of top-3 to
        # avoid penalising paths where the feature name differs slightly.
        top3 = sorted(importance.values(), reverse=True)[:3]
        shap_score = sum(top3) / len(top3)
    else:
        shap_score = 0.5
    delta_score = 0.5
    if evidence:
        significant = [abs(e.change) / (abs(e.baseline) + 1e-6) for e in evidence if e.baseline != 0]
        if significant:
            delta_score = min(1.0, sum(significant) / len(significant))
    return round(0.6 * shap_score + 0.4 * delta_score, 4)


def _get_default_actions(root_cause: str) -> list[str]:
    _ACTIONS: dict[str, list[str]] = {
        "supplier_lead_time_days": ["expedite_po", "activate_alternate_supplier"],
        "inbound_delay_hours": ["air_freight_escalation", "expedite_po"],
        "forecast_error_pct": ["override_forecast", "adjust_replenishment_frequency"],
        "demand_units": ["increase_safety_stock", "override_forecast"],
        "dc_on_hand_units": ["rebalance_inventory", "adjust_replenishment_frequency"],
        "inventory_cover_days": ["increase_safety_stock", "rebalance_inventory"],
        "promotion_flag": ["override_forecast", "adjust_replenishment_frequency", "increase_safety_stock"],
        "quality_rejection": ["activate_alternate_supplier", "expedite_po"],
    }
    return _ACTIONS.get(root_cause, [])
