"""Neo4j ontology loader.

Reads YAML ontology files and upserts nodes and edges into Neo4j using
MERGE semantics so the operation is idempotent — running it twice does
not create duplicates.  Each node/edge carries an ``_ontology_version``
property for migration tracking.
"""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

import yaml

from .neo4j_client import Neo4jClient

logger = logging.getLogger(__name__)

# Map YAML label → additional Neo4j label applied alongside OntologyNode.
# This allows fine-grained indexes and label-based queries.
LABEL_HIERARCHY: dict[str, list[str]] = {
    "KPI": ["KPI", "OntologyNode"],
    "SKU": ["SKU", "OntologyNode"],
    "DistributionCenter": ["DistributionCenter", "OntologyNode"],
    "Supplier": ["Supplier", "OntologyNode"],
    "CausalDriver": ["CausalDriver", "OntologyNode"],
    "IntermediateFactor": ["CausalMediator", "OntologyNode"],
    "CausalMediator": ["CausalMediator", "OntologyNode"],
    "Intervention": ["Intervention", "OntologyNode"],
    "GoldTable": ["GoldTable", "OntologyNode"],
    "SupplierTier": ["SupplierTier", "OntologyNode"],
    "Carrier": ["Carrier", "OntologyNode"],
    "TransportLane": ["TransportLane", "OntologyNode"],
    "Port": ["Port", "OntologyNode"],
    "LeadTimeEventType": ["LeadTimeEventType", "OntologyNode"],
    "InventorySnapshotGrain": ["InventorySnapshotGrain", "OntologyNode"],
    "CalendarEvent": ["CalendarEvent", "OntologyNode"],
    "GeopoliticalRisk": ["GeopoliticalRisk", "RiskNode", "OntologyNode"],
    "SupplyRisk": ["SupplyRisk", "RiskNode", "OntologyNode"],
    "DemandRisk": ["DemandRisk", "RiskNode", "OntologyNode"],
    "LogisticsRisk": ["LogisticsRisk", "RiskNode", "OntologyNode"],
    "ComplianceRequirement": ["ComplianceRequirement", "OntologyNode"],
}


def _load_yaml(path: Path) -> list[dict[str, Any]]:
    data = yaml.safe_load(path.read_text(encoding="utf-8"))
    return data if isinstance(data, list) else []


def _merge_node_cypher(label: str) -> str:
    """Return a MERGE+SET Cypher statement for a given primary label."""
    return (
        f"MERGE (n:{label} {{id: $id}}) "
        "SET n += $props, n._ontology_version = $version"
    )


def _apply_extra_labels(client: Neo4jClient, node_id: str, labels: list[str]) -> None:
    """Apply additional labels to a node that was already MERGEd by id."""
    label_str = ":".join(labels)
    cypher = f"MATCH (n {{id: $id}}) SET n:{label_str}"
    client.run_write(cypher, {"id": node_id})


def load_nodes(
    client: Neo4jClient,
    nodes_file: Path,
    ontology_version: str = "2.0.0",
) -> int:
    """Upsert all nodes from nodes.yaml into Neo4j.

    Returns the number of nodes processed.
    """
    nodes = _load_yaml(nodes_file)
    statements: list[tuple[str, dict[str, Any]]] = []

    for node in nodes:
        node_id = node.get("id")
        label = node.get("label", "OntologyNode")
        if not node_id:
            logger.warning("Skipping node with no id: %s", node)
            continue

        props = {k: v for k, v in node.items() if k not in ("id", "label")}
        props["id"] = node_id
        props["label"] = label

        primary_label = label if label in LABEL_HIERARCHY else "OntologyNode"
        cypher = _merge_node_cypher(primary_label)
        statements.append((cypher, {"id": node_id, "props": props, "version": ontology_version}))

    client.run_write_batch(statements)

    # Apply secondary labels in a second pass
    for node in nodes:
        node_id = node.get("id")
        label = node.get("label", "OntologyNode")
        extra_labels = LABEL_HIERARCHY.get(label, ["OntologyNode"])
        if len(extra_labels) > 1:
            _apply_extra_labels(client, node_id, extra_labels)

    logger.info("Upserted %d nodes (ontology v%s)", len(nodes), ontology_version)
    return len(nodes)


def load_edges(
    client: Neo4jClient,
    edges_file: Path,
    ontology_version: str = "2.0.0",
) -> int:
    """Upsert all edges from edges.yaml into Neo4j.

    Uses MERGE on (source_id, target_id, type) as the natural key so
    re-running is idempotent.  Returns the number of edges processed.
    """
    edges = _load_yaml(edges_file)
    statements: list[tuple[str, dict[str, Any]]] = []

    for edge in edges:
        src = edge.get("source")
        tgt = edge.get("target")
        rel_type = edge.get("type", "RELATES_TO")
        if not src or not tgt:
            logger.warning("Skipping edge with missing source/target: %s", edge)
            continue

        props = {k: v for k, v in edge.items() if k not in ("source", "target", "type")}

        cypher = (
            "MATCH (a {id: $src}), (b {id: $tgt}) "
            f"MERGE (a)-[r:{rel_type}]->(b) "
            "SET r += $props, r._ontology_version = $version"
        )
        statements.append((cypher, {"src": src, "tgt": tgt, "props": props, "version": ontology_version}))

    client.run_write_batch(statements)
    logger.info("Upserted %d edges (ontology v%s)", len(edges), ontology_version)
    return len(edges)


def load_ontology(
    client: Neo4jClient,
    ontology_dir: Path,
    ontology_version: str = "2.0.0",
) -> dict[str, int]:
    """Full ontology load: schema + nodes + edges.

    Creates schema constraints first, then upserts nodes, then edges.
    Returns a summary dict with node_count and edge_count.
    """
    client.create_schema_constraints()

    node_files = [ontology_dir / "nodes.yaml"]
    edge_files = [ontology_dir / "edges.yaml"]

    # Load optional extension files if they exist
    for extra in ("risk_taxonomy.yaml", "logistics_network.yaml"):
        path = ontology_dir / extra
        if path.exists():
            node_files.append(path)

    node_count = sum(load_nodes(client, f, ontology_version) for f in node_files if f.exists())
    edge_count = sum(load_edges(client, f, ontology_version) for f in edge_files if f.exists())

    logger.info("Ontology load complete: %d nodes, %d edges", node_count, edge_count)
    return {"node_count": node_count, "edge_count": edge_count}


if __name__ == "__main__":
    import os
    from dotenv import load_dotenv  # type: ignore[import]

    load_dotenv()
    _client = Neo4jClient(
        uri=os.environ["NEO4J_URI"],
        user=os.environ["NEO4J_USER"],
        password=os.environ["NEO4J_PASSWORD"],
    )
    summary = load_ontology(_client, Path("ontology"))
    print(summary)
    _client.close()
