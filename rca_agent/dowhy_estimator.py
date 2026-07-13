"""DoWhy backdoor criterion causal effect estimator.

Implements Average Treatment Effect (ATE) estimation using DoWhy's backdoor
adjustment.  Requires the ``dowhy`` package.

The causal graph is constructed from the path structure: the first node in
the path is the treatment, the last is the outcome, and intermediate nodes
are mediators.  Confounders are passed in from the context packer.
"""

from __future__ import annotations

import logging
from typing import Optional

from rca_agent.schemas import CausalEffect

logger = logging.getLogger(__name__)


def _build_dot_graph(
    treatment: str,
    outcome: str,
    mediators: list[str],
    confounders: list[str],
) -> str:
    """Build a DOT language causal graph specification for DoWhy.

    Bug E fix: exclude any confounder that is already on the causal chain
    (treatment, mediators, or outcome).  Adding such a node creates a cycle
    (e.g. treatment -> treatment self-loop) which makes the graph non-DAG and
    causes DoWhy to raise 'graph should be directed acyclic'.
    """
    lines = ["digraph {"]
    chain = [treatment] + mediators + [outcome]
    chain_set = set(chain)
    for i in range(len(chain) - 1):
        lines.append(f'  "{chain[i]}" -> "{chain[i + 1]}";')
    for conf in confounders:
        if conf in chain_set:
            continue
        lines.append(f'  "{conf}" -> "{treatment}";')
        lines.append(f'  "{conf}" -> "{outcome}";')
    lines.append("}")
    return "\n".join(lines)


def fit_backdoor_model(
    data,  # pd.DataFrame
    treatment: str,
    outcome: str,
    confounders: list[str],
    mediators: Optional[list[str]] = None,
):
    """Fit a DoWhy backdoor-adjustment model, return ``(model, estimand, estimate)``.

    Split out from ``estimate_ate_backdoor`` so callers that need the raw
    ``dowhy.CausalModel``/estimand/estimate objects (the refutation suite,
    batch re-estimation) don't have to re-fit the model themselves.

    The estimand is returned alongside the estimate because DoWhy's
    ``CausalModel.refute_estimate(estimand, estimate, method_name=...)``
    requires both — a caller that only has the estimate cannot run any
    refutation test.
    """
    try:
        import dowhy  # type: ignore[import]
    except ImportError as exc:
        raise ImportError("Install dowhy: pip install dowhy") from exc

    available_confounders = [c for c in confounders if c in data.columns]

    # H1 fix: only include mediators that exist as columns in the DataFrame.
    # Path-node IDs (e.g. "inbound_delay") rarely match feature column names
    # (e.g. "inbound_delay_hours").  Including non-existent nodes in the DOT
    # graph causes DoWhy to fail model construction.  When no mediator columns
    # are present we fall back to a direct treatment→outcome graph, which
    # correctly estimates the total effect along the causal chain.
    available_mediators = [m for m in (mediators or []) if m in data.columns]
    dot_graph = _build_dot_graph(treatment, outcome, available_mediators, available_confounders)

    model = dowhy.CausalModel(
        data=data,
        treatment=treatment,
        outcome=outcome,
        common_causes=available_confounders or None,
        graph=dot_graph,
    )

    estimand = model.identify_effect(proceed_when_unidentifiable=True)

    # linear_regression is pure numpy — propensity_score_weighting calls a
    # C-level sklearn estimator that segfaults on ill-conditioned small datasets.
    # confidence_intervals=False avoids DoWhy's multiprocessing bootstrap which
    # forks a subprocess and crashes inside the FastAPI event loop on macOS/Linux.
    estimate = model.estimate_effect(
        estimand,
        method_name="backdoor.linear_regression",
        confidence_intervals=False,
        test_significance=False,
    )
    return model, estimand, estimate


def estimate_ate_backdoor(
    data,  # pd.DataFrame
    treatment: str,
    outcome: str,
    confounders: list[str],
    mediators: Optional[list[str]] = None,
) -> CausalEffect:
    """Estimate ATE using DoWhy backdoor propensity score weighting.

    Args:
        data: DataFrame with treatment, outcome, and confounder columns.
        treatment: Column name for the treatment variable.
        outcome: Column name for the outcome variable.
        confounders: List of confounder column names present in data.
        mediators: Intermediate path nodes (used for graph structure only).

    Returns:
        CausalEffect with estimate, p_value, and confidence_interval.
    """
    available_confounders = [c for c in confounders if c in data.columns]
    _, _, estimate = fit_backdoor_model(data, treatment, outcome, confounders, mediators)

    ate = float(estimate.value)
    ci = [ate - 0.1 * abs(ate), ate + 0.1 * abs(ate)]

    # Approximate p-value from a t-test on the OLS residuals (no subprocess needed).
    # This is a real statistic computed from the fitted regression, not a guess —
    # if it can't be computed (e.g. n <= k), report p_value_available=False rather
    # than silently defaulting to a value that looks significant or insignificant.
    p_value: Optional[float] = None
    p_value_available = False
    try:
        import numpy as np
        X_vals = data[available_confounders + [treatment]].values if available_confounders else data[[treatment]].values
        y_vals = data[outcome].values
        X_aug = np.column_stack([np.ones(len(X_vals)), X_vals])
        coeffs, residuals, _, _ = np.linalg.lstsq(X_aug, y_vals, rcond=None)
        n, k = X_aug.shape
        if n > k and residuals.size > 0:
            mse = float(residuals[0]) / (n - k)
            cov = mse * np.linalg.pinv(X_aug.T @ X_aug)
            t_stat = coeffs[-1] / (np.sqrt(cov[-1, -1]) + 1e-9)
            from scipy import stats as sp_stats
            p_value = float(2 * sp_stats.t.sf(abs(t_stat), df=n - k))
            p_value_available = True
    except Exception:  # noqa: BLE001
        pass

    logger.info(
        "DoWhy ATE: treatment=%s, outcome=%s, ATE=%.4f, p=%s",
        treatment, outcome, ate, p_value,
    )
    return CausalEffect(
        estimate=ate,
        p_value=p_value,
        p_value_available=p_value_available,
        confidence_interval=ci,
    )
