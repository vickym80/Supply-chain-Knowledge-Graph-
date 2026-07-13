"""Live Neo4j graph validation.

Connects to the Neo4j instance configured via `.env`/`config.settings` and
checks the *loaded* graph, as opposed to `validate_graph.py` which checks
the YAML *sources* before anything is loaded. Reports node counts by
label, relationship counts by type, disconnected nodes, missing required
labels/relationship types, sample causal paths to the core KPIs, and
whether the loaded counts match the YAML source counts.

Run as `python -m graph_loader.validate_neo4j_graph` — exits non-zero if
any check fails.
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

from .generate_cypher import (
    load_all_ontology_edges,
    load_all_ontology_nodes,
    load_mock_edges,
    load_mock_nodes,
)
from .neo4j_client import Neo4jClient
from .schema_taxonomy import APPROVED_RELATIONSHIP_TYPES, CORE_KPI_IDS, GRAPH_NODE_LABEL


def get_node_counts_by_label(client: Neo4jClient) -> dict[str, int]:
    rows = client.run_query(
        f"MATCH (n:{GRAPH_NODE_LABEL}) RETURN n.label AS label, count(n) AS count ORDER BY label",
        {},
    )
    return {r["label"]: r["count"] for r in rows}


def get_relationship_counts_by_type(client: Neo4jClient) -> dict[str, int]:
    rows = client.run_query(
        "MATCH ()-[r]->() RETURN type(r) AS rel_type, count(r) AS count ORDER BY rel_type",
        {},
    )
    return {r["rel_type"]: r["count"] for r in rows}


def get_disconnected_nodes(client: Neo4jClient) -> list[dict[str, Any]]:
    return client.run_query(
        f"MATCH (n:{GRAPH_NODE_LABEL}) WHERE NOT (n)--() RETURN labels(n) AS labels, n.id AS id",
        {},
    )


def check_kpi_causal_paths(client: Neo4jClient, kpi_ids: list[str]) -> dict[str, int]:
    result = {}
    for kpi_id in kpi_ids:
        rows = client.run_query(
            "MATCH path = (cause:CausalDriver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*1..5]->"
            "(kpi:KPI {id: $kpi_id}) RETURN count(path) AS path_count",
            {"kpi_id": kpi_id},
        )
        result[kpi_id] = rows[0]["path_count"] if rows else 0
    return result


def check_evidence_linked_chains(client: Neo4jClient, kpi_ids: list[str]) -> dict[str, int]:
    """Concrete, dated evidence tracing through the causal chain to a KPI.

    Pattern: (evidence:InstanceRecord)-[:EVIDENCES]->(driver)
             -[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*0..5]->(kpi:KPI)
    This is the "show me evidence of this causal chain" query the mock
    instance data exists to answer.
    """
    result = {}
    for kpi_id in kpi_ids:
        rows = client.run_query(
            "MATCH (evidence:InstanceRecord)-[:EVIDENCES]->(driver) "
            "MATCH path = (driver)-[:CAUSES|CONTRIBUTES_TO|MEDIATES|AMPLIFIES*0..5]->(kpi:KPI {id: $kpi_id}) "
            "RETURN count(DISTINCT evidence) AS evidence_count",
            {"kpi_id": kpi_id},
        )
        result[kpi_id] = rows[0]["evidence_count"] if rows else 0
    return result


def run_validation(client: Neo4jClient, ontology_dir: Path) -> tuple[bool, list[str]]:
    failures: list[str] = []

    yaml_nodes = load_all_ontology_nodes(ontology_dir) + load_mock_nodes(ontology_dir)
    yaml_edges = load_all_ontology_edges(ontology_dir) + load_mock_edges(ontology_dir)
    has_mock_data = bool(load_mock_nodes(ontology_dir))

    node_counts = get_node_counts_by_label(client)
    rel_counts = get_relationship_counts_by_type(client)

    print("Node counts by label:")
    for label, count in sorted(node_counts.items()):
        print(f"  {label}: {count}")
    print("Relationship counts by type:")
    for rel_type, count in sorted(rel_counts.items()):
        print(f"  {rel_type}: {count}")

    if not node_counts:
        failures.append("No GraphNode-labeled nodes found — has the ontology been loaded?")

    # Compare against labels/relationship types actually used in the YAML
    # source, not the full APPROVED_* vocabulary — that set intentionally
    # includes forward/back-compat aliases (e.g. "CausalMediator" is only
    # ever a secondary Neo4j label, never a YAML `label` property value)
    # that legitimately never appear as their own group here.
    yaml_labels_used = {n.get("label") for n in yaml_nodes if n.get("label")}
    missing_labels = yaml_labels_used - set(node_counts)
    if missing_labels:
        failures.append(f"Labels present in the YAML source but missing from Neo4j: {sorted(missing_labels)}")

    yaml_rel_types_used = {e.get("type") for e in yaml_edges if e.get("type")}
    missing_rel_types = yaml_rel_types_used - set(rel_counts)
    if missing_rel_types:
        failures.append(f"Relationship types present in the YAML source but missing from Neo4j: {sorted(missing_rel_types)}")

    # Disconnected nodes are reported for visibility, not treated as a hard
    # failure: some ontology extension nodes (GoldTable, RiskNode, Carrier/
    # Port/TransportLane) are legitimately unconnected in the current YAML
    # source — lineage/amplification/topology edges for them are a known,
    # documented gap outside this milestone's scope, not a loading defect.
    disconnected = get_disconnected_nodes(client)
    if disconnected:
        sample = [d["id"] for d in disconnected[:10]]
        print(f"NOTE: {len(disconnected)} node(s) have no relationships at all (sample: {sample})")

    path_counts = check_kpi_causal_paths(client, CORE_KPI_IDS)
    print("Sample causal paths reaching core KPIs:")
    for kpi_id, count in path_counts.items():
        print(f"  {kpi_id}: {count} path(s)")
        if count == 0:
            failures.append(f"No causal path found reaching KPI '{kpi_id}'")

    if has_mock_data:
        evidence_counts = check_evidence_linked_chains(client, CORE_KPI_IDS)
        print("Evidence-linked causal chains reaching core KPIs:")
        for kpi_id, count in evidence_counts.items():
            print(f"  {kpi_id}: {count} evidence record(s)")
        if not any(v > 0 for v in evidence_counts.values()):
            failures.append(
                "No KPI has any evidence-linked causal chain "
                "(InstanceRecord -[:EVIDENCES]-> driver -...-> KPI) — mock data may not be loaded"
            )

    # Cross-check loaded counts against the YAML sources.
    yaml_node_count = len(yaml_nodes)
    yaml_edge_count = len(yaml_edges)
    # Nodes carry multiple labels (e.g. RiskNode + specific type + GraphNode),
    # so compare distinct node ids rather than summed per-label counts.
    distinct_id_rows = client.run_query(f"MATCH (n:{GRAPH_NODE_LABEL}) RETURN count(DISTINCT n.id) AS c", {})
    neo4j_distinct_nodes = distinct_id_rows[0]["c"] if distinct_id_rows else 0
    neo4j_edge_count = sum(rel_counts.get(rt, 0) for rt in APPROVED_RELATIONSHIP_TYPES)

    print(f"YAML source: {yaml_node_count} nodes, {yaml_edge_count} edges")
    print(f"Neo4j loaded: {neo4j_distinct_nodes} distinct nodes, {neo4j_edge_count} ontology edges")

    if neo4j_distinct_nodes != yaml_node_count:
        failures.append(
            f"Node count mismatch: YAML defines {yaml_node_count} nodes, "
            f"Neo4j has {neo4j_distinct_nodes} distinct GraphNode ids"
        )
    if neo4j_edge_count != yaml_edge_count:
        failures.append(
            f"Edge count mismatch: YAML defines {yaml_edge_count} edges, "
            f"Neo4j has {neo4j_edge_count} matching ontology relationships "
            f"(this is expected if some edges were skipped as dangling — check load_all output)"
        )

    return (len(failures) == 0), failures


def main() -> int:
    from config.settings import get_settings

    try:
        settings = get_settings()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to load settings from .env — {exc}", file=sys.stderr)
        return 1

    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / settings.ontology_dir

    client: Neo4jClient | None = None
    try:
        client = Neo4jClient(
            uri=settings.neo4j_uri,
            user=settings.neo4j_user,
            password=settings.neo4j_password.get_secret_value(),
            database=settings.neo4j_database,
            max_pool_size=settings.neo4j_max_pool_size,
        )
        if not client.health_check():
            print(
                f"ERROR: Neo4j health check failed for {settings.neo4j_uri} "
                f"(db={settings.neo4j_database}).",
                file=sys.stderr,
            )
            return 1

        passed, failures = run_validation(client, ontology_dir)
        if passed:
            print("\nNeo4j graph validation PASSED.")
            return 0
        print("\nNeo4j graph validation FAILED:", file=sys.stderr)
        for failure in failures:
            print(f"  - {failure}", file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    sys.exit(main())
