"""Causal RCA orchestrator — dispatches to DoWhy / EconML / GCM.

For each candidate path, selects the best available causal estimator
(based on ``recommended_causal_methods`` set by context_packer), fetches
feature data, and computes an ATE with confidence interval and refutation.

Falls back gracefully when causal libraries or data are unavailable.
"""

from __future__ import annotations

import logging
import time
from typing import Optional

from observability.metrics import CAUSAL_ESTIMATION_DURATION, RCA_RUN_TOTAL
from observability.mlflow_tracker import log_rca_run

from .causal_model_registry import get_estimator
from .databricks_client import DatabricksUnavailableError, fetch_features
from .schemas import CausalEffect, RCAInput, RCARootCause

logger = logging.getLogger(__name__)


def run_causal_rca(
    rca_input: RCAInput,
    baseline_causes: list[RCARootCause],
) -> list[RCARootCause]:
    """Enrich baseline root causes with real causal effect estimates.

    For each baseline root cause that maps to a candidate path with a
    registered causal method, this function:
      1. Fetches feature data from the data layer.
      2. Runs the recommended causal estimator (DoWhy → EconML → GCM).
      3. Optionally runs the refutation suite to validate robustness.
      4. Updates the ``causal_effect`` field on the root cause.

    Args:
        rca_input: Context including business_context and candidate_paths.
        baseline_causes: Root causes from baseline_rca (already ranked).

    Returns:
        Updated list of root causes with causal_effect populated where possible.
    """
    try:
        import pandas as pd
    except ImportError:
        logger.warning("pandas not installed; causal RCA skipped")
        return baseline_causes

    updated: list[RCARootCause] = []

    # C3 fix: match paths by the treatment feature they represent, not by path_id.
    # cause.root_cause is a feature name (e.g. "supplier_lead_time_days"); candidate
    # path treatments are the feature IDs observable for the root-cause driver node.
    def _find_path(cause_name: str):
        # Primary: path whose first treatment feature matches cause name exactly
        for p in rca_input.candidate_paths:
            if cause_name in (p.candidate_treatments or []):
                return p
        # Secondary: path whose treatment list contains the cause as a substring
        for p in rca_input.candidate_paths:
            for t in (p.candidate_treatments or []):
                if cause_name in t or t in cause_name:
                    return p
        return None

    for cause in baseline_causes:
        path = _find_path(cause.root_cause)

        if path is None or not path.recommended_causal_methods:
            updated.append(cause)
            continue

        # Find the first available estimator
        estimator = None
        method_used = None
        for method in path.recommended_causal_methods:
            estimator = get_estimator(method)
            if estimator is not None:
                method_used = method
                break

        if estimator is None:
            logger.info("No causal estimator available for path %s", cause.root_cause)
            updated.append(cause)
            continue

        # Fetch real or synthetic feature data
        try:
            raw_data = fetch_features(
                rca_input.business_context,
                path.required_features,
                path.gold_tables,
                rca_input.business_context.get("time_window", ""),
            )
            df = pd.DataFrame(raw_data)
        except DatabricksUnavailableError as exc:
            # A hard outage (feature_data_fail_mode="raise"), not the expected
            # dev/demo synthetic fallback — surface it on the response instead
            # of silently returning a cause with no causal_effect at all.
            logger.error("Live data source unavailable for %s: %s", cause.root_cause, exc)
            RCA_RUN_TOTAL.labels(status="data_source_unavailable").inc()
            updated.append(cause.model_copy(update={"data_source_degraded": True}))
            continue
        except Exception as exc:  # noqa: BLE001
            logger.warning("Feature fetch failed for %s: %s", cause.root_cause, exc)
            updated.append(cause)
            continue

        if df.empty:
            updated.append(cause)
            continue

        # Select treatment and outcome columns
        treatment = path.candidate_treatments[0] if path.candidate_treatments else cause.root_cause
        outcome_col = _outcome_column(rca_input.target_kpi, df)
        if treatment not in df.columns or outcome_col not in df.columns:
            updated.append(cause)
            continue

        confounders = [c for c in path.candidate_confounders if c in df.columns]

        # Run causal estimation
        t0 = time.perf_counter()
        try:
            causal_effect: Optional[CausalEffect] = estimator(
                data=df,
                treatment=treatment,
                outcome=outcome_col,
                confounders=confounders,
                mediators=path.mediators,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("Causal estimation failed for %s (%s): %s", cause.root_cause, method_used, exc)
            RCA_RUN_TOTAL.labels(status="estimation_failed").inc()
            updated.append(cause)
            continue
        finally:
            CAUSAL_ESTIMATION_DURATION.labels(method=method_used).observe(time.perf_counter() - t0)

        logger.info(
            "Causal effect for %s: ATE=%.4f p=%s (method=%s)",
            cause.root_cause,
            causal_effect.estimate,
            causal_effect.p_value,
            method_used,
        )
        RCA_RUN_TOTAL.labels(status="success").inc()
        # refutation_passed=False here means "not run", not "failed" — the DoWhy
        # refutation suite is deliberately not invoked on the per-request path
        # (too slow for interactive latency); it only gates the batch ATE
        # re-estimation job that updates the canonical ontology priors.
        log_rca_run(
            kpi=rca_input.target_kpi,
            treatment=treatment,
            method=method_used,
            ate=causal_effect.estimate,
            p_value=causal_effect.p_value if causal_effect.p_value is not None else float("nan"),
            evidence_score=cause.evidence_score,
            refutation_passed=False,
            extra_metrics={"p_value_available": float(causal_effect.p_value_available)},
        )
        updated.append(cause.model_copy(update={"causal_effect": causal_effect}))

    return updated


def _outcome_column(target_kpi: str, df) -> str:  # type: ignore[type-arg]
    """Resolve the outcome column name from the KPI id.

    H3 fix: raise instead of silently falling back to df.columns[-1], which
    would run causal estimation on an arbitrary unrelated column.
    """
    candidates = [
        target_kpi,
        f"{target_kpi}_flag",
        "stockout_flag",
        "fill_rate",
        "otifd_flag",
        "inventory_cover_days",
        "supplier_otd_flag",
    ]
    for col in candidates:
        if col in df.columns:
            return col
    available = list(df.columns)
    raise ValueError(
        f"Outcome column for KPI '{target_kpi}' not found in DataFrame columns: {available}. "
        "Add outcome_column to the KPI node in nodes.yaml and ensure context_packer uses it."
    )
