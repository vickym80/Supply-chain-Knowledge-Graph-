// TypeScript types mirroring the FastAPI Pydantic schemas

export type LLMProvider = "openai" | "claude";

export interface KPISummary {
  kpi_id: string;
  display_name: string;
  current_value: number;
  baseline_value: number;
  delta: number;
  delta_pct: number;
  unit: string;
  direction: "higher_is_better" | "lower_is_better";
  status: "good" | "warning" | "danger";
  trend: Array<{ date: string; value: number }>;
}

export interface DashboardResponse {
  kpis: KPISummary[];
  anomalies: Anomaly[];
  recent_rca_runs: RecentRCAEntry[];
}

export interface Anomaly {
  kpi_id: string;
  sku_id: string;
  dc_id: string;
  severity: "low" | "medium" | "high";
  message: string;
  detected_at: string;
}

export interface RecentRCAEntry {
  query: string;
  top_root_cause: string;
  run_at: string;
  status: "complete" | "running" | "failed";
}

// ── RCA types ────────────────────────────────────────────────────────────────

export interface ResolvedContext {
  intent: string;
  target_kpi: string;
  sku_id?: string;
  dc_id?: string;
  time_window: string;
  confidence: number;
}

export interface MetricEvidence {
  metric: string;
  baseline: number;
  current: number;
  change: number;
}

export interface CausalEffect {
  estimate: number;
  p_value: number;
  confidence_interval: [number, number];
}

export interface RootCause {
  root_cause: string;
  evidence_score: number;
  causal_path: string;
  metric_evidence: MetricEvidence[];
  causal_effect?: CausalEffect;
  recommended_actions: string[];
}

export interface LifecycleStage {
  stage: string;
  method: string;
  duration_ms: number;
  streaming?: boolean;
  paths_found?: number;
  top_score?: number;
  root_causes_identified?: number;
  confidence?: number;
  entities?: { kpi?: string; sku_id?: string; dc_id?: string };
}

export interface PathDepthAnalysis {
  path_id: string;
  hops: number;
  root_cause: string;
  target_kpi: string;
  confidence_per_hop: number[];
  geometric_mean_confidence: number;
  cumulative_lag_days: number;
  data_coverage_pct: number;
  simplicity_score: number;
  method_recommendation: string;
  depth_rationale: string;
  shorter_path_exists: boolean;
  shorter_path_reason: string;
  longer_path_exists: boolean;
  longer_path_reason: string;
  score_breakdown: ScoreBreakdown & { composite: number };
}

export interface RCAResponse {
  target_kpi: string;
  query?: string;
  rca_summary: string;
  ranked_root_causes: RootCause[];
  overall_confidence: number;
  resolved_context: ResolvedContext;
  candidate_paths: CandidatePath[];
  path_depth_analyses?: PathDepthAnalysis[];
  lifecycle?: LifecycleStage[];
}

export interface CandidatePath {
  path_id: string;
  nodes: string[];
  edges: PathEdge[];
  score: number;
  score_breakdown: ScoreBreakdown;
  candidate_treatments: string[];
  candidate_confounders: string[];
  recommended_causal_methods: string[];
}

export interface PathEdge {
  source: string;
  target: string;
  relation: string;
  confidence: number;
  ate_estimate?: number;
}

export interface ScoreBreakdown {
  entity_match: number;
  causal_confidence: number;
  data_recency: number;
  kpi_relevance: number;
  data_availability: number;
  path_simplicity: number;
}

// ── Predictive RCA types (future-dates projection — see POST /rca/predict) ────
// Deliberately standalone: this is a projection layer over existing causal
// ATE priors, not a new causal estimate, so it does not reuse RootCause /
// CausalEffect (which represent a real DoWhy/EconML fit).

export interface HopAte {
  source: string;
  target: string;
  ate_estimate: number | null;
  ate_available: boolean;
}

export interface PredictedRiskDriver {
  driver_id: string;
  metric: string;
  causal_path: string;
  as_of_date: string;
  target_date: string;
  forecast_method: string;
  baseline_value: number;
  projected_value: number;
  projected_driver_delta: number;
  projected_driver_delta_pct: number;
  hop_ate_chain: HopAte[];
  projected_kpi_delta: number | null;
  is_projection: true;
  insufficient_ate_coverage: boolean;
  based_on_ate_valid_from: string | null;
}

export interface PredictiveResolvedContext {
  sku_id: string | null;
  dc_id: string | null;
  horizon_days: number;
  as_of_date: string | null;
  target_date: string | null;
}

export interface PredictiveRCAResponse {
  query: string;
  target_kpi: string;
  resolved_context: PredictiveResolvedContext;
  predicted_risk_drivers: PredictedRiskDriver[];
  is_projection: true;
  disclaimer: string;
  lifecycle: LifecycleStage[];
}

// ── Graph types ───────────────────────────────────────────────────────────────

export interface GraphNode {
  id: string;
  label: string;
  name: string;
  description?: string;
  category: string;
  properties: Record<string, unknown>;
}

export interface GraphEdge {
  id: string;
  source: string;
  target: string;
  relation: string;
  confidence: number;
  ate_estimate?: number;
  ate_ci_lower?: number;
  ate_ci_upper?: number;
  is_validated: boolean;
}

export interface GraphResponse {
  nodes: GraphNode[];
  edges: GraphEdge[];
}

// ── Investigation Surface (evidence) types ──────────────────────────────────

export interface EvidenceSummaryEntry {
  count: number;
  latest_date: string | null;
}

export type EvidenceSummary = Record<string, EvidenceSummaryEntry>;

export interface DriverEvidenceRecord {
  evidence_id: string;
  evidence_labels: string[];
  evidence_type: string;
  observed_value: number | null;
  threshold_value: number | null;
  severity: string | null;
  confidence: number | null;
  date: string;
}

// ── Settings types ────────────────────────────────────────────────────────────

export interface LLMHealthResponse {
  provider: LLMProvider;
  model: string;
  status: "ok" | "error";
  latency_ms: number;
  error?: string;
}

export interface OntologyInfo {
  version: string;
  node_count: number;
  edge_count: number;
  last_updated: string;
}
