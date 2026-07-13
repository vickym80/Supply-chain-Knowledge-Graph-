"""RCA agent package.

Consumes the context returned by the GraphRAG service, fetches feature/KPI
data (real Delta tables via Databricks when configured, otherwise a
simulated live feed — see ``databricks_client.py``), and produces a ranked
list of probable root causes with real causal-effect estimates (DoWhy
backdoor adjustment, EconML double-ML, PyWhy-GCM — see ``causal_rca.py``
and ``causal_model_registry.py``). ``batch_reestimation.py`` runs on a
schedule to refresh the canonical ontology ATE priors, gated by
``refutation_suite.py`` so only robust estimates get written back — see
``docs/causal_reestimation_design.md`` for why that's separate from the
per-request estimate computed here.
"""