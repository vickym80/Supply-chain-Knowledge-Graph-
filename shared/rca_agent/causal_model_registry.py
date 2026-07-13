"""Registry mapping recommended_causal_methods strings to estimator functions.

The context packer sets ``recommended_causal_methods`` on each path based on
path depth and edge evidence.  This registry resolves those strings to the
actual estimator callables, enabling progressive activation.
"""

from __future__ import annotations

from typing import Callable


def _get_dowhy_estimator() -> Callable:
    from .dowhy_estimator import estimate_ate_backdoor
    return estimate_ate_backdoor


def _get_econml_estimator() -> Callable:
    from .econml_estimator import estimate_ate_double_ml
    return estimate_ate_double_ml


def _get_gcm_estimator() -> Callable:
    from .gcm_estimator import estimate_gcm_attribution
    return estimate_gcm_attribution


REGISTRY: dict[str, Callable] = {}

_LAZY_REGISTRY: dict[str, Callable[[], Callable]] = {
    "dowhy_backdoor_adjustment": _get_dowhy_estimator,
    "econml_double_ml": _get_econml_estimator,
    "pywhy_gcm": _get_gcm_estimator,
}


def get_estimator(method_name: str) -> Callable | None:
    """Return the estimator callable for the given method name, or None."""
    if method_name in REGISTRY:
        return REGISTRY[method_name]
    factory = _LAZY_REGISTRY.get(method_name)
    if factory is None:
        return None
    try:
        estimator = factory()
        REGISTRY[method_name] = estimator
        return estimator
    except ImportError:
        return None


def available_methods() -> list[str]:
    """Return method names whose dependencies are installed."""
    available = []
    for name, factory in _LAZY_REGISTRY.items():
        try:
            factory()
            available.append(name)
        except ImportError:
            pass
    return available
