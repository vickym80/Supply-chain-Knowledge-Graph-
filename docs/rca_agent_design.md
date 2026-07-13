# RCA Agent Design

> **Status note:** this document describes the original design intent and still accurately reflects the architecture. Where it says "placeholder"/"stub"/"skeleton" below, that has since been implemented — see `docs/rca_walkthrough_sku1002_stockout.md` for a real, current-state trace of a live request, and `docs/causal_reestimation_design.md` for the batch ATE re-estimation design added after this doc was written.

The Root Cause Analysis (RCA) agent is responsible for validating and ranking potential causes for a KPI change based on the context retrieved by GraphRAG.  This document outlines the key responsibilities of the RCA agent and provides a high‑level design for its implementation.

## 1. Responsibilities

The RCA agent should perform the following steps for each user question that requires causal analysis:

1. **Interpret GraphRAG output** – parse the structured context object returned by GraphRAG, including causal paths, treatments, confounders, mediators, required features, gold tables and recommended causal methods.
2. **Fetch data** – retrieve the necessary feature columns and KPI observations from the Gold layer in the lakehouse.  Data must be filtered by the business context and time window specified in the query.
3. **Baseline RCA** – run an interpretable model (e.g. gradient boosting tree) to provide a quick ranking of candidate drivers.  Use SHAP values or feature importance to measure each driver’s contribution to the KPI change.
4. **Causal RCA** – where possible, apply causal inference methods such as DoWhy backdoor adjustment, EconML Doubly Robust Learners or PyWhy GCM to estimate the causal effect of each treatment on the outcome while controlling for confounders.  Not all paths will have enough data or satisfy the assumptions; baseline results should always be available as a fallback.
5. **Aggregate evidence** – combine the results of baseline and causal analyses into a final score for each candidate root cause.  Include metric evidence (baseline vs. current values), effect estimates, confidence levels and refutation tests.
6. **Produce output** – return a structured RCA result containing ranked root causes, evidence details and any recommended interventions mapped from the graph.

## 2. Input Contract

The RCA agent receives a JSON object (via API or function call) containing:

```json
{
  "target_kpi": "stockout_rate",
  "business_context": {
    "sku_id": "SKU_1001",
    "dc_id": "DC_EAST",
    "time_window": "last_7_days"
  },
  "candidate_paths": [
    {
      "path_id": "path_001",
      "candidate_treatments": ["supplier_lead_time_delay_days"],
      "candidate_confounders": ["demand_units", "promotion_flag", "seasonality_index"],
      "mediators": ["inbound_delay_hours", "inventory_cover_days"],
      "required_features": [
        "supplier_lead_time_days",
        "po_expected_arrival_date",
        "po_actual_arrival_date",
        "dc_on_hand_units",
        "daily_demand_units",
        "inventory_cover_days",
        "stockout_flag"
      ],
      "gold_tables": [
        "gold_purchase_order_fulfillment",
        "gold_inventory_snapshot",
        "gold_demand_kpi_daily"
      ],
      "recommended_causal_methods": ["dowhy_backdoor_adjustment"]
    }
  ]
}
```

The agent must interpret the structure and prepare data accordingly.

## 3. Data Retrieval

The agent queries the lakehouse for the required feature columns and KPI observations at the appropriate grain (e.g. `sku_dc_day`) for the specified time window.  `databricks_client.py` implements this: real point-in-time SQL queries against Delta gold tables when `DATABRICKS_HOST`/`DATABRICKS_HTTP_PATH`/`DATABRICKS_TOKEN` are configured, otherwise a deterministic simulated feed anchored to the real calendar (a rolling window, not a fixed dataset) so the rest of the pipeline always has real-shaped data to run against.

Data retrieval must enforce **point‑in‑time correctness**, meaning that only data available prior to or during the time window should be used in the analysis.  For example, to compute the effect of a supplier lead time delay on stockout rate, the agent should not use future inventory or demand information.

## 4. Baseline RCA

A baseline model provides an approximate ranking of factors using supervised learning.  A simple implementation could use a tree‑based model such as XGBoost or LightGBM to predict the target KPI using all candidate treatments, confounders and mediators as features.  Feature importance or SHAP values are used to assess how much each driver contributes to the KPI change.

Baseline analysis is quick to compute and can handle complex nonlinear relationships, but it does not provide causal estimates.  It is useful when causal inference assumptions are violated or when data is insufficient for causal methods.

## 5. Causal RCA

Where possible, the agent should apply causal inference methods recommended by the graph.  For example:

* **DoWhy backdoor adjustment** – estimate the causal effect of the treatment on the outcome by controlling for confounders.  Suitable when the graph identifies a treatment, outcome and valid confounder set.
* **EconML Double Machine Learning (DML)** – estimate treatment effects using machine learning models for outcome and treatment.  Useful for heterogeneous treatment effect estimation across SKUs or regions.
* **PyWhy GCM** – perform graph‑based attribution using the causal graph structure.

The causal agent must verify that the necessary assumptions hold (e.g. unconfoundedness, positivity) and perform refutation tests (e.g. placebo tests, bootstrap, resampling) to assess robustness.

## 6. Evidence Aggregation

After computing baseline and causal metrics, the agent aggregates evidence for each candidate root cause.  A typical output entry might include:

```json
{
  "root_cause": "Supplier Lead Time Delay",
  "evidence_score": 0.88,
  "causal_path": "Supplier Lead Time Delay → Inbound Delay → Low DC Inventory → Low Inventory Cover → Stockout Rate",
  "metric_evidence": [
    { "metric": "supplier_lead_time_days", "baseline": 2.1, "current": 5.6, "change": 3.5 },
    { "metric": "inventory_cover_days", "baseline": 5.1, "current": 1.8, "change": -3.3 }
  ],
  "causal_effect": {
    "estimate": 0.056,
    "p_value": 0.015,
    "confidence_interval": [0.012, 0.098]
  },
  "refutation_tests": {
    "placebo": 0.008,
    "bootstrap": 0.02
  },
  "recommended_actions": [
    "expedite_po",
    "rebalance_inventory"
  ]
}
```

Aggregation logic should weight baseline importance and causal estimates appropriately; for example, if the causal effect estimate is strong and significant, it should be weighted more than baseline feature importance.

## 7. Output Contract

The RCA agent returns a JSON response containing:

* `target_kpi` – the KPI under investigation.
* `rca_summary` – a natural language summary of the findings.
* `ranked_root_causes` – a list of root causes with evidence scores, causal paths and metric/causal evidence.
* `metric_evidence` – any relevant aggregated metrics (e.g. baseline vs. current values).
* `causal_evidence` – effect estimates and confidence intervals when causal analysis is applied.
* `recommended_actions` – candidate interventions for each root cause.

The exact schema is defined in `docs/api_contracts.md`.

## 8. Extending the RCA Agent

To move from this skeleton to a production‑ready RCA agent:

1. **Integrate with data platforms** – replace the stub databricks client with calls to the actual lakehouse or data warehouse used by your organisation.
2. **Develop model pipelines** – implement baseline models (e.g. gradient boosting, random forests) and causal inference pipelines with DoWhy/EconML.  Integrate with MLFlow for tracking.
3. **Optimise performance** – use caching and parallelism for data retrieval and modelling.  Precompute aggregates where possible.
4. **Add guardrails** – validate assumptions of causal methods, flag unreliable results, and handle missing data gracefully.
5. **Collect feedback** – incorporate user feedback into the weighting of evidence and ranking of causes, enabling continuous improvement.

A well‑designed RCA agent provides transparency and evidence‑based explanations for KPI movements, enabling supply‑chain planners to focus on the most impactful levers.