"""MLflow experiment tracker for RCA runs.

Logs each RCA execution as an MLflow run with:
  - params: treatment, outcome, method, kpi
  - metrics: ATE, p_value, evidence_score, refutation_passed
  - tags: correlation_id, model_version, ontology_version

Gracefully no-ops when mlflow is not installed.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

logger = logging.getLogger(__name__)

_mlflow_available = False
try:
    import mlflow  # type: ignore[import]
    _mlflow_available = True
except ImportError:
    pass


def log_rca_run(
    *,
    kpi: str,
    treatment: str,
    method: str,
    ate: float,
    p_value: float,
    evidence_score: float,
    refutation_passed: bool,
    correlation_id: Optional[str] = None,
    ontology_version: str = "2.0.0",
    extra_metrics: Optional[dict[str, float]] = None,
) -> Optional[str]:
    """Log an RCA run to MLflow and return the run_id, or None if mlflow is absent."""
    if not _mlflow_available:
        logger.debug("MLflow not installed — RCA run not logged")
        return None

    try:
        with mlflow.start_run() as run:
            mlflow.log_params({
                "kpi": kpi,
                "treatment": treatment,
                "causal_method": method,
            })
            mlflow.log_metrics({
                "ate": ate,
                "p_value": p_value,
                "evidence_score": evidence_score,
                "refutation_passed": float(refutation_passed),
                **(extra_metrics or {}),
            })
            mlflow.set_tags({
                "correlation_id": correlation_id or "",
                "ontology_version": ontology_version,
            })
            return run.info.run_id
    except Exception as exc:  # noqa: BLE001
        logger.warning("MLflow log_rca_run failed: %s", exc)
        return None


def set_experiment(name: str = "supply-chain-causal-rca") -> None:
    if _mlflow_available:
        try:
            mlflow.set_experiment(name)
        except Exception as exc:  # noqa: BLE001
            logger.warning("MLflow set_experiment failed: %s", exc)
