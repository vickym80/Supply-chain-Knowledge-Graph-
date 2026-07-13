"""Batch ATE re-estimation — the only mechanism authorized to update the
canonical ``ate_estimate``/``confidence``/``provenance`` priors baked into
``ontology/edges.yaml`` / Neo4j.

Why this is separate from the per-request ``/v1/rca/query`` causal
estimate: a single incident's estimate (one SKU/DC, a ~30-day window) is
the wrong statistical basis for updating a prior that every future RCA
query relies on — one noisy week could poison every subsequent analysis
touching that edge. This job instead pools feature history across every
representative SKU/DC context, gates the resulting estimate through the
same DoWhy refutation suite exercised in ``tests/causal/``, and only writes
back if the estimate is robust (see ``graph_loader/ate_writeback.py``).
Runs on a slow (weekly, by default — see ``config.settings.
ate_reestimation_cron``) schedule via ``infrastructure/scheduler.py``.

True online/incremental causal re-estimation (continuously updating the ATE
as each new data point streams in) is deliberately not attempted: DoWhy/
EconML's backdoor-adjustment and DML estimators are batch estimators over a
fixed dataset, and there is no widely-accepted incremental/streaming
analogue (unlike online gradient descent for predictive ML). Faking one
(e.g. a running average of per-request point estimates) would discard the
confounder-adjustment and refutation-testing rigor that makes these
estimates trustworthy in the first place.

Only edges whose type is a causal relationship (CAUSES/CONTRIBUTES_TO/
MEDIATES/AMPLIFIES) are eligible, and only edge-level ATE *values* are
written back — never new nodes/edges/relationship types. Adding or removing
a causal relationship stays a human-reviewed ``nodes.yaml``/``edges.yaml``
change, loaded via ``graph_loader.load_all``.

Always uses the DoWhy backdoor-adjustment method regardless of what
``recommended_causal_methods`` a live path recommends, because DoWhy is the
only estimator in this codebase that exposes the model/estimand/estimate
triple the refutation suite requires — EconML and GCM remain per-request
enrichment only, never canonical write-back.
"""

from __future__ import annotations

import logging
from typing import Any, Optional

from graph_loader.ate_writeback import write_back_ate
from graph_loader.mock_data_generator import SKU_DC_PAIRS
from graphrag_service.context_packer import CAUSAL_EDGE_TYPES, OntologyMappings, derive_confounders
from observability.mlflow_tracker import log_rca_run

from .databricks_client import fetch_features
from .dowhy_estimator import estimate_ate_backdoor, fit_backdoor_model
from .refutation_suite import run_refutation_suite

logger = logging.getLogger(__name__)

# Below this pooled row count, an ATE estimate is too noisy to trust as a
# canonical prior update — skip rather than write back a thin estimate.
MIN_ROWS_FOR_REESTIMATION = 60


def _pooled_feature_frame(features: list[str], gold_tables: list[str]):  # -> pd.DataFrame
    import pandas as pd

    frames = []
    for sku_id, dc_id in SKU_DC_PAIRS:
        raw = fetch_features({"sku_id": sku_id, "dc_id": dc_id}, features, gold_tables, "90d")
        df = pd.DataFrame(raw)
        if not df.empty:
            df["_sku_id"] = sku_id
            df["_dc_id"] = dc_id
            frames.append(df)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def _outcome_feature(node_id: str, graph, mappings: OntologyMappings) -> Optional[str]:
    node_attrs = graph.nodes.get(node_id) or {}
    if node_attrs.get("outcome_column"):
        return node_attrs["outcome_column"]
    feats = mappings.features_for_driver(node_id)
    return feats[0] if feats else None


def reestimate_edge(graph, mappings: OntologyMappings, source: str, target: str) -> dict[str, Any]:
    """Re-estimate the ATE for one ontology edge (source -> target).

    Returns a result dict with ``status`` one of:
      - "robust": a new, refutation-passing estimate is ready to write back
      - "not_robust": the refutation suite flagged the estimate as unstable
      - "skipped": not enough mapped features/data to attempt an estimate
    """
    treatment_feats = mappings.features_for_driver(source)
    if not treatment_feats:
        return {"status": "skipped", "reason": f"no mapped feature for treatment node {source}"}
    treatment = treatment_feats[0]

    outcome = _outcome_feature(target, graph, mappings)
    if not outcome:
        return {"status": "skipped", "reason": f"no mapped feature for outcome node {target}"}

    confounders = derive_confounders([source, target], graph, source)
    all_features = list(dict.fromkeys([treatment, outcome] + confounders))
    gold_tables = mappings.gold_tables_for_features(all_features)

    df = _pooled_feature_frame(all_features, gold_tables)
    if len(df) < MIN_ROWS_FOR_REESTIMATION or treatment not in df.columns or outcome not in df.columns:
        return {"status": "skipped", "reason": f"insufficient pooled data ({len(df)} rows)"}

    available_confounders = [c for c in confounders if c in df.columns]

    try:
        effect = estimate_ate_backdoor(df, treatment, outcome, available_confounders)
        # Re-fit to get the model/estimand pair the refutation suite needs —
        # a second DoWhy fit, acceptable given this runs weekly, not per-request.
        model, estimand, estimate = fit_backdoor_model(df, treatment, outcome, available_confounders)
    except Exception as exc:  # noqa: BLE001
        logger.warning("Batch re-estimation fit failed for %s->%s: %s", source, target, exc)
        return {"status": "skipped", "reason": str(exc)}

    refutation = run_refutation_suite(model, estimand, estimate, n_simulations=30)

    log_rca_run(
        kpi=target,
        treatment=treatment,
        method="dowhy_backdoor_adjustment_batch",
        ate=effect.estimate,
        p_value=effect.p_value if effect.p_value is not None else float("nan"),
        evidence_score=0.0,
        refutation_passed=refutation.is_robust,
        extra_metrics={"rows": float(len(df)), "n_confounders": float(len(available_confounders))},
    )

    if not refutation.is_robust:
        logger.info("Batch re-estimation for %s->%s not robust: %s", source, target, refutation.warnings)
        return {"status": "not_robust", "ate": effect.estimate, "warnings": refutation.warnings}

    return {
        "status": "robust",
        "ate": effect.estimate,
        "confidence_interval": effect.confidence_interval,
        "confidence": 0.9 if len(df) >= 3 * MIN_ROWS_FOR_REESTIMATION else 0.75,
        "n_rows": len(df),
    }


def run_batch_reestimation(client, edge_filter: Optional[tuple[str, str]] = None) -> dict[str, Any]:
    """Re-estimate ATEs for every causal edge in the ontology graph (or just
    ``edge_filter=(source, target)`` if given), writing back any robust
    estimate via ``graph_loader.ate_writeback``."""
    from graphrag_service.neo4j_retriever import fetch_ontology_graph

    graph = fetch_ontology_graph(client)
    mappings = OntologyMappings()

    edges = [
        (u, v) for u, v, data in graph.edges(data=True)
        if data.get("type") in CAUSAL_EDGE_TYPES
    ]
    if edge_filter:
        edges = [e for e in edges if e == edge_filter]

    summary = {"robust": 0, "not_robust": 0, "skipped": 0, "written": 0}
    details = []
    for source, target in edges:
        outcome = reestimate_edge(graph, mappings, source, target)
        details.append({"source": source, "target": target, **outcome})
        status = outcome["status"]
        if status == "robust":
            summary["robust"] += 1
            written = write_back_ate(
                client,
                source=source,
                target=target,
                ate_estimate=outcome["ate"],
                ate_ci=outcome["confidence_interval"],
                confidence=outcome["confidence"],
                provenance_note=(
                    f"batch_reestimation_v1 — n={outcome['n_rows']} pooled rows"
                ),
            )
            if written:
                summary["written"] += 1
        elif status == "not_robust":
            summary["not_robust"] += 1
        else:
            summary["skipped"] += 1

    logger.info("Batch re-estimation summary: %s", summary)
    return {**summary, "edges": details}


def main(argv: Optional[list[str]] = None) -> int:
    import argparse
    import sys

    from config.settings import get_settings
    from graph_loader.neo4j_client import Neo4jClient

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Run a single re-estimation pass and exit")
    parser.add_argument("--edge", help="source:TYPE:target — re-estimate only this edge")
    args = parser.parse_args(argv)
    if not args.once:
        parser.error("only --once is currently supported (scheduled ticks run via infrastructure.scheduler)")

    settings = get_settings()
    client = Neo4jClient(
        uri=settings.neo4j_uri,
        user=settings.neo4j_user,
        password=settings.neo4j_password.get_secret_value(),
        database=settings.neo4j_database,
        max_pool_size=settings.neo4j_max_pool_size,
    )
    try:
        if not client.health_check():
            print("ERROR: Neo4j health check failed", file=sys.stderr)
            return 1
        edge_filter = None
        if args.edge:
            source, _rel, target = args.edge.split(":", 2)
            edge_filter = (source, target)
        result = run_batch_reestimation(client, edge_filter=edge_filter)
        print({k: v for k, v in result.items() if k != "edges"})
        return 0
    finally:
        client.close()


if __name__ == "__main__":
    import sys
    sys.exit(main())
