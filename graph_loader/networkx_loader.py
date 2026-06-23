"""NetworkX graph loader.

This script reads the ontology YAML files from the ``ontology`` directory and
constructs a directed graph using ``networkx.DiGraph``.  Nodes and edges
are annotated with their properties.  The resulting graph can be used for
exploratory development, unit tests or as input to the GraphRAG service.

Usage::

    python -m graph_loader.networkx_loader

This will load the default YAML files and print a summary of the graph.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List

import yaml
import networkx as nx


def load_yaml(path: Path) -> List[Dict[str, Any]]:
    """Load a YAML file and return a list or dictionary.

    Args:
        path: Path to the YAML file.

    Returns:
        Parsed YAML content.
    """
    with path.open("r", encoding="utf-8") as f:
        data = yaml.safe_load(f)
    return data


def build_graph(
    nodes_file: Path,
    edges_file: Path,
    node_key: str = "id",
    default_edge_type: str | None = None,
) -> nx.DiGraph:
    """Build a directed graph from node and edge YAML files.

    Args:
        nodes_file: Path to ``nodes.yaml``.
        edges_file: Path to ``edges.yaml``.
        node_key: Attribute name used as node identifier in the node definitions.
        default_edge_type: If provided, sets a default ``type`` on edges that do not specify one.

    Returns:
        A ``networkx.DiGraph`` with nodes and edges loaded from the YAML files.
    """
    nodes_data = load_yaml(nodes_file)
    edges_data = load_yaml(edges_file)

    G: nx.DiGraph = nx.DiGraph()

    # Add nodes with attributes
    for node in nodes_data:
        node_id = node.get(node_key)
        if node_id is None:
            raise ValueError(f"Node entry missing '{node_key}': {node}")
        attrs = {k: v for k, v in node.items() if k != node_key}
        G.add_node(node_id, **attrs)

    # Add edges with attributes
    for edge in edges_data:
        src = edge.get("source")
        tgt = edge.get("target")
        if src is None or tgt is None:
            raise ValueError(f"Edge entry missing 'source' or 'target': {edge}")
        rel_type = edge.get("type", default_edge_type)
        attrs = {k: v for k, v in edge.items() if k not in {"source", "target"}}
        # Ensure relationship type is recorded
        if rel_type is not None:
            attrs.setdefault("type", rel_type)
        G.add_edge(src, tgt, **attrs)

    return G


def main() -> None:
    """Entry point for loading the graph and printing a summary."""
    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / "ontology"
    nodes_file = ontology_dir / "nodes.yaml"
    edges_file = ontology_dir / "edges.yaml"

    G = build_graph(nodes_file, edges_file)

    print(f"Loaded graph with {G.number_of_nodes()} nodes and {G.number_of_edges()} edges.")
    print("Node types:")
    labels = {}
    for node, data in G.nodes(data=True):
        label = data.get("label", "<unknown>")
        labels.setdefault(label, 0)
        labels[label] += 1
    for label, count in sorted(labels.items()):
        print(f"  {label}: {count}")

    # Print a sample causal path if possible
    try:
        sample_path = nx.shortest_path(G, source="supplier_lead_time_delay", target="stockout_rate")
        path_str = " -> ".join(sample_path)
        print(f"Sample path from supplier_lead_time_delay to stockout_rate: {path_str}")
    except nx.NetworkXNoPath:
        print("No path exists from supplier_lead_time_delay to stockout_rate in the current graph.")


if __name__ == "__main__":
    main()