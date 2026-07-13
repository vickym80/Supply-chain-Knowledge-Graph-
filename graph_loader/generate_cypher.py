"""Generate the committed, reviewable Cypher scripts under `cypher/`.

Usage::

    python -m graph_loader.generate_cypher

Reads the ontology YAML files, and writes deterministic, parameterless
Cypher text for constraints/indexes, ontology node loading, ontology
relationship loading, and validation queries. Regenerate this after any
change to `ontology/*.yaml` so the committed scripts stay authoritative —
they are derived output, not hand-maintained.
"""

from __future__ import annotations

import sys
from pathlib import Path

from .cypher_generator import (
    render_constraints_script,
    render_ontology_edges_script,
    render_ontology_nodes_script,
    render_validation_script,
)
from .yaml_utils import OntologyYamlError, load_yaml_list

ONTOLOGY_NODE_FILES = ["nodes.yaml", "risk_taxonomy.yaml", "logistics_network.yaml"]
ONTOLOGY_EDGE_FILES = ["edges.yaml"]
MOCK_DATA_SUBDIR = "mock_data"


def load_all_ontology_nodes(ontology_dir: Path) -> list[dict]:
    nodes: list[dict] = []
    # nodes.yaml is mandatory; the risk/logistics extension files are optional.
    for i, filename in enumerate(ONTOLOGY_NODE_FILES):
        nodes.extend(load_yaml_list(ontology_dir / filename, required=(i == 0)))
    return nodes


def load_all_ontology_edges(ontology_dir: Path) -> list[dict]:
    edges: list[dict] = []
    for filename in ONTOLOGY_EDGE_FILES:
        edges.extend(load_yaml_list(ontology_dir / filename, required=True))
    return edges


def load_mock_nodes(ontology_dir: Path) -> list[dict]:
    path = ontology_dir / MOCK_DATA_SUBDIR / "instance_nodes.yaml"
    return load_yaml_list(path, required=False)


def load_mock_edges(ontology_dir: Path) -> list[dict]:
    path = ontology_dir / MOCK_DATA_SUBDIR / "instance_edges.yaml"
    return load_yaml_list(path, required=False)


def generate(ontology_dir: Path, cypher_dir: Path, ontology_version: str) -> dict[str, int]:
    nodes = load_all_ontology_nodes(ontology_dir)
    edges = load_all_ontology_edges(ontology_dir)
    known_ids = {n["id"] for n in nodes if n.get("id")}

    cypher_dir.mkdir(parents=True, exist_ok=True)

    (cypher_dir / "00_constraints.cypher").write_text(render_constraints_script(), encoding="utf-8")
    (cypher_dir / "01_load_ontology_nodes.cypher").write_text(
        render_ontology_nodes_script(nodes, ontology_version), encoding="utf-8"
    )
    edges_script, skipped = render_ontology_edges_script(edges, known_ids, ontology_version)
    (cypher_dir / "02_load_ontology_edges.cypher").write_text(edges_script, encoding="utf-8")

    summary = {"node_count": len(nodes), "edge_count": len(edges) - len(skipped), "skipped_edge_count": len(skipped)}

    # Mock instance data (Milestone 2) — optional; only generated once
    # ontology/mock_data/instance_nodes.yaml exists.
    mock_nodes = load_mock_nodes(ontology_dir)
    if mock_nodes:
        mock_edges = load_mock_edges(ontology_dir)
        mock_known_ids = known_ids | {n["id"] for n in mock_nodes if n.get("id")}
        (cypher_dir / "03_load_mock_instance_nodes.cypher").write_text(
            render_ontology_nodes_script(mock_nodes, ontology_version, source_file="instance_nodes.yaml"),
            encoding="utf-8",
        )
        mock_edges_script, mock_skipped = render_ontology_edges_script(
            mock_edges, mock_known_ids, ontology_version, source_file="instance_edges.yaml"
        )
        (cypher_dir / "04_load_mock_instance_edges.cypher").write_text(mock_edges_script, encoding="utf-8")
        summary["mock_node_count"] = len(mock_nodes)
        summary["mock_edge_count"] = len(mock_edges) - len(mock_skipped)
        summary["mock_skipped_edge_count"] = len(mock_skipped)

    (cypher_dir / "05_validation_queries.cypher").write_text(render_validation_script(), encoding="utf-8")

    return summary


def main() -> int:
    from config.settings import get_settings

    try:
        settings = get_settings()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: failed to load settings from .env — {exc}", file=sys.stderr)
        return 1

    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / settings.ontology_dir
    cypher_dir = base_dir / "cypher"

    try:
        summary = generate(ontology_dir, cypher_dir, settings.ontology_version)
    except OntologyYamlError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    print(f"Generated Cypher scripts in {cypher_dir}: {summary}")
    if summary["skipped_edge_count"]:
        print(
            f"WARNING: {summary['skipped_edge_count']} edge(s) skipped due to dangling "
            f"source/target references — see the 'Skipped edges' section in "
            f"{cypher_dir / '02_load_ontology_edges.cypher'}",
            file=sys.stderr,
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
