# Ontology Design

This document describes the core ontology used to build the supply‑chain causal knowledge graph.  The ontology defines node and edge types, their properties and how they relate to each other.  The goal is to capture not only the relationships between entities but also causal drivers, KPI definitions, intermediate factors, data features and recommended interventions.

## 1. Goals

The ontology should enable the following capabilities:

* **Entity Resolution** – mapping user‑provided business terms (e.g. “beverage SKU” or “East warehouse”) to canonical nodes (SKU, Category, DistributionCenter, etc.).
* **Causal Path Retrieval** – traversing from a target KPI back to potential causal drivers through intermediate factors and processes.
* **Feature Mapping** – linking each causal driver and KPI to the data columns and tables needed for RCA.
* **Intervention Mapping** – mapping drivers to possible actions that can mitigate them.
* **RCA Preparation** – identifying treatments, outcomes, confounders and mediators needed for causal inference methods.

## 2. Node Types

The ontology is organised into six high‑level domains.  For each domain, key node labels are defined below.  The YAML files under `ontology/` provide concrete examples.

### 2.1 Business Entities

Physical and logical components of the supply chain:

- `SKU`, `Product`, `Category`, `Brand`
- `Supplier`, `DistributionCenter`, `Warehouse`, `Store`
- `Region`, `Lane`, `Carrier`
- `PurchaseOrder`, `Shipment`, `InventorySnapshot`, `ForecastSnapshot`, `DemandSnapshot`
- `Promotion`, `CalendarEvent`, `WeatherEvent`

### 2.2 KPIs

Represents key performance indicators and their definitions:

- `KPI` – a high‑level KPI such as `stockout_rate` or `fill_rate`.
- `KPIDefinition` – includes formula, directionality, grain and threshold.
- `KPIObservation` – a specific measured value of a KPI for a given entity and time window.
- `BusinessGrain` – describes the granularity (e.g. `sku_dc_day`, `sku_store_week`).
- `TimeWindow` – time period of observation.

### 2.3 Causal Drivers

Nodes representing potential root causes, intermediate factors and variables used in causal analysis:

- `CausalDriver` – high‑level drivers such as `demand_spike`, `forecast_error`, `supplier_lead_time_delay`.
- `IntermediateFactor` – intermediate states or mechanisms (e.g. `low_inventory_cover`, `inbound_delay`).
- `Confounder`, `Mediator`, `Collider` – variables identified as such in causal analysis.
- `LeadingIndicator`, `LaggingIndicator` – variables that precede or follow a KPI movement.

### 2.4 Processes

Operational steps connecting supply‑chain activities:

- `DemandPlanning`, `SupplyPlanning`, `Procurement`, `Manufacturing`, `InboundLogistics`, `Warehousing`, `Allocation`, `Replenishment`, `OutboundLogistics`, `StoreFulfillment`, `CustomerFulfillment`.

These nodes are optional in the MVP but useful for capturing the process context of causal paths.

### 2.5 Interventions

Represents potential actions that can mitigate drivers or improve KPIs:

- `Intervention` – e.g. `expedite_po`, `increase_safety_stock`, `rebalance_inventory`, `override_forecast`.
- `Recommendation` – a higher‑level suggestion that may group several interventions.
- `PolicyConstraint`, `ApprovalRequirement`, `ActionOwner` – nodes used to model constraints, approvals and ownership of interventions.

### 2.6 Data and Models

Nodes that link the graph to data and modelling resources:

- `DataProduct`, `GoldTable`, `DataColumn` – represent the lakehouse layer used to populate features and KPIs.
- `Feature` – a derived metric or column used in analysis.
- `FeatureGroup` – a grouping of features with a shared refresh cadence.
- `ModelCandidate`, `CausalMethod` – identify statistical or causal methods (e.g. DoWhy, EconML) that can test hypotheses defined in the graph.
- `NotebookJob`, `MLflowExperiment` – refer to jobs or experiments used to produce results.


## 3. Relationship Types

The ontology avoids generic relationships.  Each relationship type has explicit semantics and direction.  Important relationship labels include:

- `BELONGS_TO`, `SUPPLIED_BY`, `STORED_AT`, `SERVED_BY` – connect entities along the supply chain.
- `HAS_KPI`, `HAS_OBSERVATION`, `HAS_COMPONENT` – relate KPIs to definitions and observations.
- `CAUSES`, `CONTRIBUTES_TO`, `MEDIATES`, `CONFOUNDS` – causal relationships between drivers, intermediates and KPIs.
- `OBSERVED_BY`, `DERIVED_FROM`, `MEASURED_AT` – link drivers and KPIs to data features and columns.
- `MITIGATED_BY`, `RECOMMENDED_ACTION`, `REQUIRES_APPROVAL` – map drivers to interventions and interventions to approvals.
- `TESTED_BY` – connects a causal hypothesis to a specific causal method.

Each `CAUSES` edge includes metadata such as confidence, evidence type, lag and valid grains.  This metadata helps GraphRAG rank paths and guides the RCA agent on the appropriate causal methods and data windows.


## 4. Ontology Files

The ontology is defined in YAML files under the `ontology/` directory.  The following files are included:

- **nodes.yaml** – defines all node instances with their labels and properties.  For example, a `CausalDriver` node might include `id`, `name`, `description`, `domain`, `default_lag_days`, `feature_ids` and `applicable_kpis`.
- **edges.yaml** – defines relationships between nodes, including the relationship type and any edge properties (e.g. `confidence`, `lag_days_min`, `lag_days_max`, `evidence_type`).
- **kpi_definitions.yaml** – defines each KPI’s formula, directionality and default grains.
- **feature_mapping.yaml** – maps features to data columns and gold tables.  This helps the RCA agent know where to fetch data.
- **intervention_mapping.yaml** – maps causal drivers to interventions and includes constraints such as approval requirements.
- **validation_rules.yaml** – describes rules for validating the ontology (e.g. every driver must map to a feature, every KPI must have at least one observation path).

These files can be extended or replaced with your own definitions.  The graph loader scripts read these YAML files to build the graph.


## 5. Example Node Definition

Below is an example of a `CausalDriver` node definition as it might appear in `nodes.yaml`:

```yaml
- id: supplier_lead_time_delay
  label: CausalDriver
  name: Supplier Lead Time Delay
  description: Delay between expected and actual supplier fulfilment or delivery.
  domain: procurement
  rca_relevance: high
  applicable_kpis:
    - stockout_rate
    - fill_rate
    - otifd
  default_lag_days: 3
  valid_grains:
    - sku_supplier_day
    - sku_dc_day
  observable: true
  feature_ids:
    - supplier_lead_time_days
    - po_delay_days
  data_quality_dependencies:
    - po_actual_arrival_date
    - po_expected_arrival_date
```

And here is an example edge definition in `edges.yaml`:

```yaml
- source: supplier_lead_time_delay
  target: inbound_delay
  type: CAUSES
  confidence: 0.86
  lag_days_min: 1
  lag_days_max: 5
  evidence_type: SME_VALIDATED
  valid_grains:
    - sku_supplier_day
    - sku_dc_day
```

## 6. Extending the Ontology

This ontology is a starting point.  Real supply chains may require many more entities and relationships.  To extend the ontology:

1. Add new node definitions to `nodes.yaml` with appropriate labels and properties.
2. Add relationships to `edges.yaml`, making sure to set the direction and metadata.
3. Update `kpi_definitions.yaml`, `feature_mapping.yaml` and `intervention_mapping.yaml` to include new concepts and data mappings.
4. Add validation rules to `validation_rules.yaml` to enforce consistency.

The graph loader and GraphRAG service will pick up the new definitions when they are reloaded.