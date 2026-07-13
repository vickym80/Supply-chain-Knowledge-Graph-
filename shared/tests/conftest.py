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
