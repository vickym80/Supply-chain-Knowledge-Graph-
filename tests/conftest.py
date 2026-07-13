"""Shared pytest fixtures and configuration."""

import os
import pathlib
import sys

import pytest

# Ensure project root is on sys.path so imports work without installing the package
ROOT = pathlib.Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

# Set test environment so auth bypass is active (dev mode)
os.environ.setdefault("ENVIRONMENT", "development")
os.environ.setdefault("LLM_PROVIDER", "openai")


@pytest.fixture(scope="session")
def ontology_dir() -> pathlib.Path:
    return ROOT / "ontology"


@pytest.fixture(scope="session")
def networkx_graph():
    from graph_loader.networkx_loader import build_graph
    return build_graph(ROOT / "ontology" / "nodes.yaml", ROOT / "ontology" / "edges.yaml")


@pytest.fixture(scope="session")
def neo4j_client():
    """A real Neo4jClient built from .env settings, skipped if unreachable."""
    from config.settings import get_settings
    from graph_loader.neo4j_client import Neo4jClient

    settings = get_settings()
    client = Neo4jClient(
        uri=settings.neo4j_uri,
        user=settings.neo4j_user,
        password=settings.neo4j_password.get_secret_value(),
        database=settings.neo4j_database,
    )
    if not client.health_check():
        client.close()
        pytest.skip("Neo4j is not reachable; skipping Neo4j-dependent tests")
    yield client
    client.close()
