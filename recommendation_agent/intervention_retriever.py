"""Intervention retrieval utility.

This module looks up interventions for a given root cause (driver) using
the intervention mapping defined in ``ontology/intervention_mapping.yaml``.
"""

from __future__ import annotations

from pathlib import Path
from typing import List

import yaml


class InterventionRetriever:
    def __init__(self) -> None:
        base_dir = Path(__file__).resolve().parent.parent
        ontology_dir = base_dir / "ontology"
        self.driver_to_interventions = {}
        mapping = yaml.safe_load((ontology_dir / "intervention_mapping.yaml").read_text())
        for entry in mapping:
            driver_id = entry.get("driver_id")
            interventions = [i["id"] for i in entry.get("interventions", [])]
            self.driver_to_interventions[driver_id] = interventions

    def get_interventions(self, driver_id: str) -> List[str]:
        return self.driver_to_interventions.get(driver_id, [])