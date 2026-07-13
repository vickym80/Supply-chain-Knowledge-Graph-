"""End-to-end ontology graph load entrypoint.

Usage::

    python -m graph_loader.load_all --generate-cypher-only
    python -m graph_loader.load_all --execute
    python -m graph_loader.load_all --execute --strict
    python -m graph_loader.load_all --ontology-only --execute --strict

Modes:
    --generate-cypher-only  Write cypher/*.cypher from the current YAML and
                            exit. Touches no database.
    --execute               Perform the actual constraint + node + edge
                            loads against Neo4j.
    --ontology-only         Load only the ontology (concept) graph, skipping
                            the mock instance data step.
    --strict                Abort (non-zero exit) if YAML validation fails,
                            instead of only printing warnings.

By default (without --ontology-only), the ontology graph is loaded first,
then mock instance data from ontology/mock_data/ (if present — generate it
with `python -m graph_loader.mock_data_generator`), since mock relationship
edges reference ontology concept ids and must load after them.

With neither --generate-cypher-only nor --execute, the command validates
the YAML and reports what it *would* do without touching Neo4j or writing
any files — a safe dry run.
"""

from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .neo4j_client import Neo4jClient
from .neo4j_loader import load_ontology
from .yaml_utils import OntologyYamlError

logger = logging.getLogger(__name__)


def _parse_args(argv: list[str] | None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument(
        "--generate-cypher-only", action="store_true",
        help="Write cypher/*.cypher from the current YAML and exit; no database writes.",
    )
    parser.add_argument(
        "--execute", action="store_true",
        help="Perform the actual load against Neo4j.",
    )
    parser.add_argument(
        "--ontology-only", action="store_true",
        help="Load only the ontology graph (currently the only supported load).",
    )
    parser.add_argument(
        "--strict", action="store_true",
        help="Abort if YAML validation fails, instead of only warning.",
    )
    return parser.parse_args(argv)


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    args = _parse_args(argv)

    try:
        from config.settings import get_settings
        settings = get_settings()
    except Exception as exc:  # noqa: BLE001
        print(f"ERROR: could not load settings — check your .env file: {exc}", file=sys.stderr)
        return 1

    base_dir = Path(__file__).resolve().parent.parent
    ontology_dir = base_dir / settings.ontology_dir
    cypher_dir = base_dir / "cypher"

    # Always validate the YAML sources first — this is cheap and catches
    # most real errors before we ever touch Neo4j.
    from .validate_graph import main as validate_graph_main
    validation_exit_code = validate_graph_main()
    if validation_exit_code != 0:
        message = "YAML validation reported failures (see above)."
        if args.strict:
            print(f"ERROR: {message} Aborting because --strict was set.", file=sys.stderr)
            return 1
        print(f"WARNING: {message} Continuing because --strict was not set.", file=sys.stderr)

    if args.generate_cypher_only:
        from .generate_cypher import generate
        try:
            summary = generate(ontology_dir, cypher_dir, settings.ontology_version)
        except OntologyYamlError as exc:
            print(f"ERROR: {exc}", file=sys.stderr)
            return 1
        print(f"Generated Cypher scripts in {cypher_dir}: {summary}")
        return 0

    if not args.execute:
        print(
            "Dry run: no --execute or --generate-cypher-only flag given. "
            "YAML validated; no Cypher generated and no database writes performed.\n"
            "Use --generate-cypher-only to write cypher/*.cypher, or --execute to load Neo4j."
        )
        return 0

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
                f"(db={settings.neo4j_database}). Verify the instance is running and "
                f"NEO4J_URI/NEO4J_USER/NEO4J_PASSWORD in .env are correct.",
                file=sys.stderr,
            )
            return 1

        logger.info("Loading ontology graph (schema constraints + concept graph)")
        ontology_summary = load_ontology(client, ontology_dir, settings.ontology_version)
        logger.info("Ontology load summary: %s", ontology_summary)

        mock_summary = None
        if not args.ontology_only:
            mock_data_dir = ontology_dir / "mock_data"
            if (mock_data_dir / "instance_nodes.yaml").exists():
                from .mock_data_loader import load_mock_data
                logger.info("Loading mock instance data")
                mock_summary = load_mock_data(client, mock_data_dir, settings.ontology_version)
                logger.info("Mock data load summary: %s", mock_summary)
            else:
                logger.info(
                    "No mock data found at %s — skipping. "
                    "Run `python -m graph_loader.mock_data_generator` to create it, "
                    "or pass --ontology-only to silence this message.",
                    mock_data_dir,
                )

        print(f"Graph load complete: ontology={ontology_summary} mock_data={mock_summary}")
        return 0
    except OntologyYamlError as exc:
        print(f"ERROR: required ontology file missing or malformed — {exc}", file=sys.stderr)
        return 1
    except Exception as exc:  # noqa: BLE001
        logger.exception("Graph load failed")
        print(f"ERROR: graph load failed — {exc}", file=sys.stderr)
        return 1
    finally:
        if client is not None:
            client.close()


if __name__ == "__main__":
    sys.exit(main())
