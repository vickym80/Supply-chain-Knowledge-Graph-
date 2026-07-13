"""Ontology validation utilities.

This module provides simple functions to check consistency of the ontology
definitions.  It reads the YAML files from the ``ontology`` directory and
validates uniqueness of node IDs, mapping of KPIs to gold tables, mapping of
features to gold tables, and presence of interventions for drivers.

The validation rules are intentionally light‑weight for the MVP.  Teams are
encouraged to extend them or use more formal schema validation as the
ontology grows.
"""

from __future__ import annotations

from pathlib import Path
from typing import Dict, Set

import yaml


def load_yaml(path: Path):
    with path.open("r", encoding="utf-8") as f:
        return yaml.safe_load(f)


def validate_unique_node_ids(nodes: list[dict]) -> list[str]:
    seen: Set[str] = set()
    duplicates: list[str] = []
    for node in nodes:
        node_id = node.get("id")
        if node_id in seen:
            duplicates.append(node_id)
        seen.add(node_id)
    return duplicates


def validate_kpis_have_gold_table(kpis: Dict[str, dict]) -> list[str]:
    missing = []
    for kpi_id, kpi in kpis.items():
        if not kpi.get("gold_table") or not kpi.get("outcome_column"):
            missing.append(kpi_id)
    return missing


def validate_features_have_source(features: list[dict]) -> list[str]:
    missing = []
    for feat in features:
        if not feat.get("gold_table") or not feat.get("column"):
            missing.append(feat.get("id", "<unknown>"))
    return missing


def validate_drivers_have_intervention(drivers: list[dict], intervention_map: list[dict]) -> list[str]:
    # Collect driver ids with interventions
    drivers_with_interventions: Set[str] = set()
    for entry in intervention_map:
        driver_id = entry.get("driver_id")
        if driver_id:
            drivers_with_interventions.add(driver_id)
    missing = []
    for node in drivers:
        if node.get("label") == "CausalDriver" and node.get("id") not in drivers_with_interventions:
            missing.append(node.get("id"))
    return missing


def main() -> None:
    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / "ontology"

    nodes = load_yaml(ontology_dir / "nodes.yaml")
    kpis = load_yaml(ontology_dir / "kpi_definitions.yaml")
    features = load_yaml(ontology_dir / "feature_mapping.yaml")
    intervention_map = load_yaml(ontology_dir / "intervention_mapping.yaml")

    # Validate unique node IDs
    dup_nodes = validate_unique_node_ids(nodes)
    if dup_nodes:
        print(f"Duplicate node IDs found: {dup_nodes}")
    else:
        print("All node IDs are unique.")

    # Validate KPI gold table and outcome column
    if isinstance(kpis, list):
        kpi_dict = {kpi['id']: kpi for kpi in kpis}
    else:
        kpi_dict = kpis
    missing_kpi = validate_kpis_have_gold_table(kpi_dict)
    if missing_kpi:
        print(f"KPIs missing gold_table or outcome_column: {missing_kpi}")
    else:
        print("All KPIs define gold_table and outcome_column.")

    # Validate features have source
    missing_features = validate_features_have_source(features)
    if missing_features:
        print(f"Features missing gold_table or column: {missing_features}")
    else:
        print("All features define gold_table and column.")

    # Validate drivers have interventions
    missing_driver_intervention = validate_drivers_have_intervention(nodes, intervention_map)
    if missing_driver_intervention:
        print(f"Drivers missing interventions: {missing_driver_intervention}")
    else:
        print("All drivers have at least one intervention defined.")


if __name__ == "__main__":
    main()