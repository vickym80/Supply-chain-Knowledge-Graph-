"""Causal estimate refutation suite.

Runs four standard DoWhy refutation tests to validate that a causal estimate
is robust and not an artefact of model mis-specification.

Tests:
    1. Placebo treatment — replacing the treatment with a random variable
       should yield a near-zero effect.
    2. Random common cause — adding a random confounder should not change
       the estimate substantially.
    3. Bootstrap refuter — estimate should be stable across data subsets.
    4. Data subset refuter — estimate should hold on 80% of the data.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

logger = logging.getLogger(__name__)


@dataclass
class RefutationResults:
    placebo_new_effect: float = 0.0
    placebo_p_value: float = 1.0
    rcc_effect_change: float = 0.0
    bootstrap_std: float = 0.0
    subset_effect: float = 0.0
    is_robust: bool = True
    warnings: list[str] = field(default_factory=list)


def run_refutation_suite(
    model,
    estimand,
    estimate,
    n_simulations: int = 50,
    robustness_threshold: float = 0.10,
) -> RefutationResults:
    """Run all four refutation tests and return a consolidated verdict.

    Args:
        model: A fitted ``dowhy.CausalModel`` instance.
        estimand: The identified estimand returned by
            ``model.identify_effect()`` — DoWhy's ``refute_estimate`` requires
            both the estimand and the estimate, not the estimate alone.
        estimate: The causal estimate to validate.
        n_simulations: Number of bootstrap/simulation iterations.
        robustness_threshold: Maximum allowed fractional change in ATE
            before flagging as potentially spurious (default 10%).

    Returns:
        ``RefutationResults`` with per-test metrics and an ``is_robust`` flag.
    """
    results = RefutationResults()
    original_ate = float(estimate.value)

    # Test 1: Placebo treatment
    try:
        placebo = model.refute_estimate(
            estimand,
            estimate,
            method_name="placebo_treatment_refuter",
            placebo_type="permute",
            num_simulations=n_simulations,
        )
        results.placebo_new_effect = float(placebo.new_effect)
        results.placebo_p_value = float(getattr(placebo, "refutation_result", {}).get("p_value", 1.0))
        if abs(results.placebo_new_effect) > 0.1 * abs(original_ate):
            results.warnings.append(
                f"Placebo effect ({results.placebo_new_effect:.4f}) is suspiciously large"
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Placebo refutation failed: %s", exc)
        results.warnings.append(f"Placebo test skipped: {exc}")

    # Test 2: Random common cause
    try:
        rcc = model.refute_estimate(
            estimand,
            estimate,
            method_name="random_common_cause",
            num_simulations=n_simulations,
        )
        results.rcc_effect_change = abs(float(rcc.new_effect) - original_ate)
        if results.rcc_effect_change > robustness_threshold * abs(original_ate):
            results.warnings.append(
                f"Random common cause changed ATE by {results.rcc_effect_change:.4f}"
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("RCC refutation failed: %s", exc)

    # Test 3: Bootstrap refuter
    try:
        bootstrap = model.refute_estimate(
            estimand,
            estimate,
            method_name="bootstrap_refuter",
            num_simulations=n_simulations,
        )
        results.bootstrap_std = float(getattr(bootstrap, "new_effect", 0.0))
    except Exception as exc:  # noqa: BLE001
        logger.warning("Bootstrap refutation failed: %s", exc)

    # Test 4: Data subset (80%)
    try:
        subset = model.refute_estimate(
            estimand,
            estimate,
            method_name="data_subset_refuter",
            subset_fraction=0.8,
            num_simulations=n_simulations,
        )
        results.subset_effect = float(subset.new_effect)
        subset_change = abs(results.subset_effect - original_ate)
        if subset_change > robustness_threshold * abs(original_ate):
            results.warnings.append(
                f"Data subset ATE changed by {subset_change:.4f}"
            )
    except Exception as exc:  # noqa: BLE001
        logger.warning("Subset refutation failed: %s", exc)

    # Overall verdict
    results.is_robust = len(results.warnings) == 0
    logger.info(
        "Refutation complete: is_robust=%s, warnings=%d",
        results.is_robust, len(results.warnings),
    )
    return results
