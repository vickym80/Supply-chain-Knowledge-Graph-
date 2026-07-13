"""Gold-standard causal test: DoWhy recovers known ATE on a synthetic SCM.

Generates a synthetic structural causal model where:
    X → M → Y  (with confounder Z → X and Z → Y)
    True ATE of X on Y = 2.5 (via the backdoor path through M)

The DoWhy estimator must recover the ATE within ±0.5 (20% tolerance)
and report p < 0.05.

This test requires: dowhy, pandas, numpy
Skip otherwise (CI without heavy deps).
"""

import pytest

pytest.importorskip("dowhy")
pytest.importorskip("pandas")
pytest.importorskip("numpy")


def _generate_scm(n: int = 800, seed: int = 42) -> "pd.DataFrame":  # type: ignore[name-defined]
    import numpy as np
    import pandas as pd

    rng = np.random.default_rng(seed)
    Z = rng.normal(0, 1, n)            # confounder
    X = 0.8 * Z + rng.normal(0, 0.5, n)  # treatment, confounded by Z
    M = 2.5 * X + rng.normal(0, 0.3, n)  # mediator — carries the ATE
    Y = 1.0 * M + 0.5 * Z + rng.normal(0, 0.4, n)  # outcome

    # True ATE of X on Y through M = 2.5 * 1.0 = 2.5
    return pd.DataFrame({"X": X, "M": M, "Z": Z, "Y": Y})


def test_dowhy_recovers_known_ate() -> None:
    from rca_agent.dowhy_estimator import estimate_ate_backdoor

    df = _generate_scm(n=1000)
    effect = estimate_ate_backdoor(
        data=df,
        treatment="X",
        outcome="Y",
        confounders=["Z"],
        mediators=["M"],
    )

    true_ate = 2.5
    assert abs(effect.estimate - true_ate) < 0.5, (
        f"DoWhy ATE {effect.estimate:.3f} not within ±0.5 of true ATE {true_ate}"
    )
    assert effect.p_value < 0.05, (
        f"p-value {effect.p_value} not significant at 0.05 level"
    )
    assert len(effect.confidence_interval) == 2
    ci_lo, ci_hi = effect.confidence_interval
    assert ci_lo <= effect.estimate <= ci_hi + 1e-9, (
        f"Estimate {effect.estimate} not within CI [{ci_lo}, {ci_hi}]"
    )


def test_placebo_treatment_has_small_ate() -> None:
    """Replacing treatment with random noise should produce ~0 ATE."""
    import numpy as np
    import pandas as pd
    from rca_agent.dowhy_estimator import estimate_ate_backdoor

    rng = np.random.default_rng(99)
    n = 500
    df = pd.DataFrame({
        "placebo": rng.normal(0, 1, n),
        "Z": rng.normal(0, 1, n),
        "Y": rng.normal(0, 1, n),  # Y is pure noise, unrelated to placebo
    })
    effect = estimate_ate_backdoor(
        data=df,
        treatment="placebo",
        outcome="Y",
        confounders=["Z"],
    )
    assert abs(effect.estimate) < 1.0, (
        f"Placebo ATE {effect.estimate:.3f} suspiciously large"
    )
