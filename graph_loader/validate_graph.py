"""Ontology YAML validation.

Validates the *source* YAML files under `ontology/` before anything is
loaded into Neo4j: node/relationship id uniqueness, referential integrity,
approved label/relationship-type membership, required properties, and the
existing KPI/feature/intervention completeness checks.

Run as `python -m graph_loader.validate_graph` — exits non-zero if any
check fails, so it can gate CI or a `--strict` load.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Dict, Set

from .generate_cypher import (
    load_all_ontology_edges,
    load_all_ontology_nodes,
    load_mock_edges,
    load_mock_nodes,
)
from .schema_taxonomy import (
    APPROVED_NODE_LABELS,
    APPROVED_RELATIONSHIP_TYPES,
    REQUIRED_PROPERTIES_BY_LABEL,
    relationship_id,
)
from .yaml_utils import OntologyYamlError, load_yaml_list


def load_yaml(path: Path):
    """Back-compat helper: load a single YAML file as a list of mappings."""
    return load_yaml_list(path, required=True)


def validate_unique_node_ids(nodes: list[dict]) -> list[str]:
    seen: Set[str] = set()
    duplicates: list[str] = []
    for node in nodes:
        node_id = node.get("id")
        if node_id in seen:
            duplicates.append(node_id)
        seen.add(node_id)
    return duplicates


def validate_unique_relationship_ids(edges: list[dict]) -> list[str]:
    """Detect edges that would collide on the deterministic MERGE key."""
    seen: Set[str] = set()
    duplicates: list[str] = []
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        rel_type = edge.get("type", "RELATES_TO")
        if not source or not target:
            continue
        rel_id = relationship_id(source, rel_type, target)
        if rel_id in seen:
            duplicates.append(rel_id)
        seen.add(rel_id)
    return duplicates


def validate_edges_reference_existing_nodes(nodes: list[dict], edges: list[dict]) -> list[str]:
    node_ids = {n.get("id") for n in nodes if n.get("id")}
    missing: list[str] = []
    for edge in edges:
        source, target = edge.get("source"), edge.get("target")
        rel_type = edge.get("type", "RELATES_TO")
        if not source or not target:
            missing.append(f"<missing source/target> -[{rel_type}]-> <missing source/target>")
            continue
        if source not in node_ids or target not in node_ids:
            missing.append(f"{source} -[{rel_type}]-> {target}")
    return missing


def validate_node_labels_approved(nodes: list[dict]) -> list[str]:
    invalid: list[str] = []
    for node in nodes:
        label = node.get("label")
        if label not in APPROVED_NODE_LABELS:
            invalid.append(f"{node.get('id', '<unknown>')} (label={label!r})")
    return invalid


def validate_relationship_types_approved(edges: list[dict]) -> list[str]:
    invalid: list[str] = []
    for edge in edges:
        rel_type = edge.get("type")
        if rel_type not in APPROVED_RELATIONSHIP_TYPES:
            invalid.append(f"{edge.get('source')} -[{rel_type}]-> {edge.get('target')}")
    return invalid


def validate_required_properties(nodes: list[dict]) -> list[str]:
    violations: list[str] = []
    for node in nodes:
        label = node.get("label")
        required = REQUIRED_PROPERTIES_BY_LABEL.get(label)
        if not required:
            continue
        missing = [prop for prop in required if prop not in node]
        if missing:
            violations.append(f"{node.get('id', '<unknown>')} (label={label}) missing {missing}")
    return violations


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


def main() -> int:
    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / "ontology"

    try:
        ontology_nodes = load_all_ontology_nodes(ontology_dir)
        ontology_edges = load_all_ontology_edges(ontology_dir)
        mock_nodes = load_mock_nodes(ontology_dir)
        mock_edges = load_mock_edges(ontology_dir)
        kpis = load_yaml_list(ontology_dir / "kpi_definitions.yaml", required=True)
        features = load_yaml_list(ontology_dir / "feature_mapping.yaml", required=True)
        intervention_map = load_yaml_list(ontology_dir / "intervention_mapping.yaml", required=True)
    except OntologyYamlError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    # Structural checks (uniqueness, referential integrity, taxonomy,
    # required properties) run over the combined ontology + mock instance
    # data, since mock edges reference ontology concept ids and both sets
    # share the same id/label/relationship-type namespace. The KPI/feature/
    # intervention completeness checks below are ontology-only concerns.
    nodes = ontology_nodes + mock_nodes
    edges = ontology_edges + mock_edges
    if mock_nodes:
        print(f"(Validating {len(ontology_nodes)} ontology + {len(mock_nodes)} mock nodes, "
              f"{len(ontology_edges)} ontology + {len(mock_edges)} mock edges)")

    failed = False

    dup_nodes = validate_unique_node_ids(nodes)
    if dup_nodes:
        print(f"FAIL: Duplicate node IDs found: {dup_nodes}")
        failed = True
    else:
        print("PASS: All node IDs are unique.")

    dup_edges = validate_unique_relationship_ids(edges)
    if dup_edges:
        print(f"FAIL: Duplicate relationship definitions found: {dup_edges}")
        failed = True
    else:
        print("PASS: All relationship definitions are unique.")

    dangling = validate_edges_reference_existing_nodes(nodes, edges)
    if dangling:
        print(f"FAIL: Edges with missing source/target node references: {dangling}")
        failed = True
    else:
        print("PASS: All edges reference existing nodes.")

    invalid_labels = validate_node_labels_approved(nodes)
    if invalid_labels:
        print(f"FAIL: Nodes with labels outside the approved taxonomy: {invalid_labels}")
        failed = True
    else:
        print("PASS: All node labels are part of the approved taxonomy.")

    invalid_rel_types = validate_relationship_types_approved(edges)
    if invalid_rel_types:
        print(f"FAIL: Edges with relationship types outside the approved taxonomy: {invalid_rel_types}")
        failed = True
    else:
        print("PASS: All relationship types are part of the approved taxonomy.")

    missing_props = validate_required_properties(nodes)
    if missing_props:
        print(f"FAIL: Nodes missing required properties for their label: {missing_props}")
        failed = True
    else:
        print("PASS: All nodes define the required properties for their label.")

    kpi_dict = {kpi["id"]: kpi for kpi in kpis}
    missing_kpi = validate_kpis_have_gold_table(kpi_dict)
    if missing_kpi:
        print(f"FAIL: KPIs missing gold_table or outcome_column: {missing_kpi}")
        failed = True
    else:
        print("PASS: All KPIs define gold_table and outcome_column.")

    missing_features = validate_features_have_source(features)
    if missing_features:
        print(f"FAIL: Features missing gold_table or column: {missing_features}")
        failed = True
    else:
        print("PASS: All features define gold_table and column.")

    missing_driver_intervention = validate_drivers_have_intervention(nodes, intervention_map)
    if missing_driver_intervention:
        print(f"FAIL: Drivers missing interventions: {missing_driver_intervention}")
        failed = True
    else:
        print("PASS: All drivers have at least one intervention defined.")

    if failed:
        print("\nOntology YAML validation FAILED.", file=sys.stderr)
        return 1
    print("\nOntology YAML validation PASSED.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
