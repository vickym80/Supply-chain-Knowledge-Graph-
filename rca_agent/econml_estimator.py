"""EconML Double Machine Learning estimator for heterogeneous treatment effects.

Activates when the path has enough depth to support a two-stage ML approach,
or when the context packer recommends ``econml_double_ml``.
"""

from __future__ import annotations

import logging
from typing import Optional

from rca_agent.schemas import CausalEffect

logger = logging.getLogger(__name__)


def estimate_ate_double_ml(
    data,  # pd.DataFrame
    treatment: str,
    outcome: str,
    confounders: list[str],
    mediators: Optional[list[str]] = None,
) -> CausalEffect:
    """Estimate ATE using EconML's DoubleML estimator (LinearDML).

    This method is appropriate when the treatment effect may be heterogeneous
    across confounder values.  Uses cross-fitting to avoid overfitting.
    """
    try:
        import numpy as np
        from econml.dml import LinearDML  # type: ignore[import]
        from sklearn.ensemble import GradientBoostingRegressor, GradientBoostingClassifier
    except ImportError as exc:
        raise ImportError("Install econml and scikit-learn: pip install econml scikit-learn") from exc

    available_confs = [c for c in confounders if c in data.columns]
    if treatment not in data.columns or outcome not in data.columns:
        logger.warning("Treatment or outcome column missing from data")
        return CausalEffect(estimate=0.0, p_value=1.0, confidence_interval=[0.0, 0.0])

    Y = data[outcome].values
    T = data[treatment].values
    X = data[available_confs].values if available_confs else np.ones((len(Y), 1))

    est = LinearDML(
        model_y=GradientBoostingRegressor(),
        model_t=GradientBoostingClassifier() if len(set(T)) == 2 else GradientBoostingRegressor(),
        cv=3,
        random_state=42,
    )
    est.fit(Y, T, X=X)

    ate = float(est.ate(X=X))
    ci_raw = est.ate_interval(X=X)
    ci = [float(ci_raw[0].mean()), float(ci_raw[1].mean())]

    # EconML's LinearDML supports real inference via ate_inference() (a
    # NormalInferenceResults object with a proper p-value from the DML
    # asymptotic normal approximation) — use that instead of a fabricated
    # constant. If inference can't be computed for this configuration, report
    # p_value_available=False rather than a fake number.
    p_value: Optional[float] = None
    p_value_available = False
    try:
        ate_inf = est.ate_inference(X=X)
        p_value = float(np.asarray(ate_inf.pvalue()).mean())
        p_value_available = True
    except Exception as exc:  # noqa: BLE001
        logger.warning("EconML ate_inference() unavailable: %s", exc)

    logger.info("EconML Double ML ATE: treatment=%s, outcome=%s, ATE=%.4f", treatment, outcome, ate)
    return CausalEffect(
        estimate=ate,
        p_value=p_value,
        p_value_available=p_value_available,
        confidence_interval=ci,
    )
