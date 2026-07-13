"""Recommendation agent package.

Maps validated root causes to interventions defined in
``ontology/intervention_mapping.yaml`` and ranks them
(``recommendation_ranker.py``) on a 4-signal composite: causal evidence,
estimated impact, feasibility, and lead time.
"""