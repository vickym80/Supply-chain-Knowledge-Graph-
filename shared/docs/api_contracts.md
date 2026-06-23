# API Contracts

This document defines the input and output schemas for the main API endpoints exposed by the GraphRAG and RCA services.  Use these contracts as a reference when integrating the services into a larger application (e.g. a chatbot or orchestrator).

## 1. GraphRAG Service

### 1.1 POST /resolve-context

**Description**: Parse a raw user query, identify the intent and extract the target KPI, entities and time window.

**Request Body**

```json
{
  "query": "Why did stockout rate increase for SKU_1001 in DC_EAST over the last 7 days?"
}
```

**Response Body**

```json
{
  "intent": "causal_rca",
  "target_kpi": "stockout_rate",
  "resolved_entities": {
    "sku_id": "SKU_1001",
    "distribution_center": "DC_EAST",
    "supplier": null,
    "region": null
  },
  "time_window": "last_7_days",
  "confidence_scores": {
    "intent": 0.94,
    "kpi": 0.97,
    "entities": 0.83,
    "time_window": 0.90
  }
}
```

**Notes**

- The `resolved_entities` object may include additional keys depending on the ontology (e.g. `category`, `lane`, `carrier`).
- Confidence scores are optional but useful for ranking the reliability of the resolution.  They can be used to decide when to ask follow‑up questions.


### 1.2 POST /retrieve-rca-context

**Description**: Given a target KPI, business context and time window, retrieve the top N causal paths and associated context needed for root cause analysis.

**Request Body**

```json
{
  "target_kpi": "stockout_rate",
  "business_context": {
    "sku_id": "SKU_1001",
    "dc_id": "DC_EAST"
  },
  "time_window": "last_7_days",
  "max_paths": 3
}
```

**Response Body**

```json
{
  "request_id": "ctx_req_001",
  "intent": "causal_rca",
  "target_kpi": {
    "id": "stockout_rate",
    "name": "Stockout Rate"
  },
  "resolved_entities": {
    "sku": {
      "sku_id": "SKU_1001",
      "name": "Mock Beverage SKU",
      "category": "Beverages"
    },
    "distribution_center": {
      "dc_id": "DC_EAST",
      "region": "East"
    },
    "time_window": "last_7_days"
  },
  "retrieved_paths": [
    {
      "path_id": "path_001",
      "path_text": "Supplier Lead Time Delay -> Inbound Delay -> Low DC Inventory -> Low Inventory Cover -> Stockout Rate",
      "score": 0.91,
      "causal_edges": [
        {
          "source": "supplier_lead_time_delay",
          "target": "inbound_delay",
          "relationship": "CAUSES",
          "confidence": 0.86,
          "lag_days_min": 1,
          "lag_days_max": 5
        },
        {
          "source": "inbound_delay",
          "target": "low_dc_inventory",
          "relationship": "CAUSES",
          "confidence": 0.89
        },
        {
          "source": "low_dc_inventory",
          "target": "low_inventory_cover",
          "relationship": "CAUSES",
          "confidence": 0.94
        },
        {
          "source": "low_inventory_cover",
          "target": "stockout_rate",
          "relationship": "CAUSES",
          "confidence": 0.93
        }
      ],
      "candidate_treatments": [
        "supplier_lead_time_delay_days",
        "inbound_delay_hours"
      ],
      "candidate_confounders": [
        "demand_units",
        "promotion_flag",
        "seasonality_index",
        "supplier_capacity_utilization"
      ],
      "mediators": [
        "low_dc_inventory",
        "low_inventory_cover"
      ],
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
      "recommended_causal_methods": [
        "dowhy_backdoor_adjustment",
        "econml_dml",
        "pywhy_gcm"
      ],
      "linked_interventions": [
        "expedite_po",
        "activate_alternate_supplier",
        "rebalance_inventory"
      ]
    }
  ]
}
```

**Notes**

- `retrieved_paths` is an array of objects, each summarising a causal chain.  The maximum number of paths is controlled by `max_paths`.
- `score` indicates the relative relevance of each path.  Higher is better.
- `causal_edges` contains metadata for each edge.  Lag values and confidence scores may be omitted if not available.
- `candidate_treatments`, `candidate_confounders` and `mediators` come directly from the graph.  They guide the RCA agent on how to set up the analysis.
- `required_features` and `gold_tables` tell the RCA agent which columns and tables to fetch from the lakehouse.
- `linked_interventions` lists actions that could mitigate the drivers in the path.


## 2. RCA Agent Service

The RCA agent can be called as a service or via an internal function.  The API is not currently exposed in this repository, but a possible contract is described for completeness.

### 2.1 POST /run-rca

**Description**: Execute baseline and causal RCA based on the context returned by GraphRAG and return ranked root causes with evidence.

**Request Body**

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
        "dc_on_hand_units",
        "inventory_cover_days",
        "demand_units",
        "promotion_flag",
        "stockout_rate"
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

**Response Body**

```json
{
  "target_kpi": "stockout_rate",
  "rca_summary": "The increase in stockout rate is most strongly associated with supplier lead time delays and low inventory cover.",
  "ranked_root_causes": [
    {
      "root_cause": "Supplier Lead Time Delay",
      "evidence_score": 0.88,
      "causal_path": "Supplier Lead Time Delay → Inbound Delay → Low DC Inventory → Low Inventory Cover → Stockout Rate",
      "metric_evidence": [
        { "metric": "supplier_lead_time_days", "baseline": 2.1, "current": 5.6, "change": 3.5 },
        { "metric": "inventory_cover_days", "baseline": 5.1, "current": 1.8, "change": -3.3 },
        { "metric": "stockout_rate", "baseline": 0.042, "current": 0.089, "change": 0.047 }
      ],
      "causal_effect": {
        "estimate": 0.056,
        "p_value": 0.015,
        "confidence_interval": [0.012, 0.098]
      },
      "recommended_actions": [
        "expedite_po",
        "rebalance_inventory"
      ]
    }
  ],
  "overall_confidence": 0.87
}
```

**Notes**

- The `rca_summary` gives a concise explanation suitable for the LLM to incorporate into a user message.
- `ranked_root_causes` lists the probable causes in order of evidence strength.  Each entry includes metric and causal evidence and a list of interventions.
- `overall_confidence` reflects the reliability of the RCA given data quality and causal tests.


## 3. Error Handling

Both GraphRAG and RCA services should return structured error responses in case of invalid input, missing data or processing failures.  A standard format might include a `message` and optional `details` field.

```json
{
  "error": {
    "message": "Invalid KPI identifier: unknown_kpi",
    "details": "The KPI 'unknown_kpi' does not exist in the ontology.  Available KPIs are: stockout_rate, fill_rate, ..."
  }
}
```

Use appropriate HTTP status codes (e.g. 400 for validation errors, 500 for internal errors) when exposing these APIs externally.