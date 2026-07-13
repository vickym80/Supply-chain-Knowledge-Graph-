# Causal Re-estimation Design: Per-Request vs. Batch

This document records the reasoning behind how this system keeps causal
estimates current as new data arrives, since it's the design decision in the
live-data productionization work most likely to be second-guessed later
without a written rationale.

## Two different statistical objects

`POST /v1/rca/query` and the weekly batch job (`rca_agent/batch_reestimation.py`)
both produce ATE estimates, but they answer different questions and update
different things:

| | Per-request (`causal_rca.py`) | Batch (`batch_reestimation.py`) |
|---|---|---|
| Question | "What was the effect of *this* treatment on *this* outcome for *this specific incident* (one SKU/DC, a ~30-day window)?" | "Given all data accumulated since the last review, has our belief about this edge's *population-level* ATE robustly changed?" |
| Sample | Single SKU/DC, one rolling window | Pooled across every representative SKU/DC context |
| Refutation | Not run (too slow for interactive latency — DoWhy's refuters are ~4x the base fit cost per test) | Always run (`refutation_suite.py`); estimate is discarded, not written back, if not robust |
| Writes to | Nothing — returned in the API response only, tagged `data_source_degraded` if the live source failed | `ontology/edges.yaml`'s live equivalent in Neo4j (`ate_estimate`/`confidence`/`provenance`), versioned via `graph_loader/ate_writeback.py` |
| Cadence | Every API call | Weekly (`Settings.ate_reestimation_cron`) |

**The per-request estimate is never used to update the canonical prior.** A
single incident's estimate updating a global prior is exactly the failure
mode this design avoids — one noisy SKU-week could poison every future RCA
that touches that edge. Only the batch job, which pools a much larger
sample and is gated by refutation, is authorized to write back.

## Why not true online/incremental causal inference

An obvious next question: why not update the ATE continuously as new data
lands, the way an online model would? Because unlike predictive ML, there
is no widely-accepted incremental/streaming analogue to DoWhy's backdoor
adjustment or EconML's double-ML estimators — both are batch estimators
over a fixed dataset. Approximating "online" behavior with something like a
running average of successive point estimates would silently discard the
confounder-adjustment and refutation-testing rigor that makes these
estimates trustworthy in the first place — a regression in correctness in
exchange for freshness that isn't actually needed here (RCA is an
investigative, human-in-the-loop workflow, not a real-time control loop).

A scheduled batch job with a large pooled sample, gated by refutation, is
the realistic middle ground: fresher than a one-time hand-authored prior,
without pretending to be real-time.

## Why weekly, not daily or hourly

ATE estimates need enough new accumulated data between runs to move
meaningfully. Re-running on nearly-identical rolling windows adds compute
cost and estimate churn/noise without adding information. Weekly
(`ate_reestimation_cron`, default `0 3 * * 0`) is the starting default;
revisit if a specific edge's underlying process is known to shift faster.

## Versioning, not overwriting

`ate_writeback.py` never overwrites an edge in place. It closes the current
version (`valid_to = now()`) and creates a new one (`valid_from = now()`)
carrying the new estimate — reusing the `valid_from`/`valid_to`/`provenance`
fields `ontology/edges.yaml` already defined but that nothing wrote to
before this. History is preserved and auditable; `ONTOLOGY_GRAPH_EDGES_QUERY`
and `build_causal_path_query` (`graphrag_service/cypher_templates.py`) both
filter to the live (`valid_to IS NULL`) version so a superseded estimate
never leaks into a live RCA query.

## What's explicitly out of scope

Only edge-level ATE **values** are eligible for automated batch write-back.
Adding or removing a causal relationship (a new node, a new edge type) stays
a human-reviewed `nodes.yaml`/`edges.yaml` change loaded via
`graph_loader.load_all` — auto-syncing graph *structure* from a pipeline
would remove human review from the one thing this system's value proposition
depends on: auditable causal reasoning.
