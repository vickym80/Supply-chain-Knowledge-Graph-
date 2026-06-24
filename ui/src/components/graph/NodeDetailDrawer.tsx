"use client";

import type { GraphNode, GraphEdge } from "@/lib/types";
import { ArrowLeft, ArrowRight, X, Route, TrendingDown, Zap, Clock } from "lucide-react";
import { cn } from "@/lib/utils";

const CATEGORY_COLORS: Record<string, string> = {
  KPI: "#3b82f6",
  CausalDriver: "#f97316",
  Intervention: "#16a34a",
  IntermediateFactor: "#eab308",
  Supplier: "#a855f7",
  DistributionCenter: "#06b6d4",
  SKU: "#ec4899",
  GoldTable: "#6b7280",
};

// Planner-friendly category display names
const CATEGORY_LABELS: Record<string, string> = {
  KPI: "Business Metric",
  CausalDriver: "Root Cause Factor",
  Intervention: "Recommended Action",
  IntermediateFactor: "Chain Step",
  Supplier: "Supplier",
  DistributionCenter: "Distribution Center",
  SKU: "Product (SKU)",
  GoldTable: "Data Source",
};

// Plain-English descriptions for each node type
const CATEGORY_HINTS: Record<string, string> = {
  KPI: "This is a business outcome you track. Select a root cause factor to trace what drives it.",
  CausalDriver: "This is a root cause that directly impacts business metrics. Click a path below to see its full impact chain.",
  IntermediateFactor: "This is an intermediate step in a causal chain — affected by upstream drivers and in turn affecting downstream KPIs.",
  Intervention: "This is an action your team can take to address a root cause and improve a KPI.",
  Supplier: "A supplier node representing a vendor in your supply chain.",
  DistributionCenter: "A distribution center that stores and ships products to customers.",
  SKU: "A product SKU tracked across your supply chain.",
  GoldTable: "A data source used to observe and measure this part of the supply chain.",
};

// Human-readable relation labels
function plainRelation(rel: string): string {
  const MAP: Record<string, string> = {
    CAUSES: "directly causes",
    CONTRIBUTES_TO: "contributes to",
    MEDIATES: "mediates",
    AMPLIFIES: "amplifies risk of",
    MITIGATES: "helps reduce",
    SUPPLIES_TO: "supplies to",
    SHIPS_TO: "ships to",
    STORED_AT: "stored at",
    SUPPLIED_BY: "supplied by",
    RELATES_TO: "related to",
  };
  return MAP[rel] ?? rel.toLowerCase().replace(/_/g, " ");
}

// Human-readable property labels
function friendlyKey(k: string): string {
  const MAP: Record<string, string> = {
    ate_estimate: "Avg. Treatment Effect",
    ate_ci_lower: "Effect range (low)",
    ate_ci_upper: "Effect range (high)",
    lag_days_min: "Min lag to observe (days)",
    lag_days_max: "Max lag to observe (days)",
    confidence: "Causal confidence",
    is_validated: "Validated by historical data",
    evidence_type: "Evidence type",
    domain: "Supply chain domain",
    rca_relevance: "RCA relevance",
    formula: "Calculation formula",
    directionality: "Metric direction",
    outcome_column: "Measurement column",
    provenance: "Data source / validation",
  };
  return MAP[k] ?? k.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

function friendlyValue(k: string, v: unknown): string {
  if (typeof v === "boolean") return v ? "Yes" : "No";
  if (k === "ate_estimate" || k === "ate_ci_lower" || k === "ate_ci_upper") {
    const n = Number(v);
    return isNaN(n) ? String(v) : `${n >= 0 ? "+" : ""}${n.toFixed(3)}`;
  }
  if (k === "confidence") {
    const n = Number(v);
    return isNaN(n) ? String(v) : `${(n * 100).toFixed(0)}%`;
  }
  return String(v);
}

export interface CausalPath {
  nodes: string[];
  score: number;
}

interface Props {
  node: GraphNode | null;
  rawEdges: GraphEdge[];
  rawNodes: GraphNode[];
  causalPaths: CausalPath[];
  highlightedPath: string[] | null;
  onPathSelect: (path: string[] | null) => void;
  onClose: () => void;
}

function confColor(v: number) {
  return v >= 0.8 ? "#16a34a" : v >= 0.5 ? "#d97706" : "#ef4444";
}
function confLabel(v: number) {
  return v >= 0.8 ? "Strong" : v >= 0.5 ? "Moderate" : "Weak";
}

function isPathActive(path: string[], highlightedPath: string[] | null): boolean {
  if (!highlightedPath || highlightedPath.length !== path.length) return false;
  return path.every((id, i) => id === highlightedPath[i]);
}

export function NodeDetailDrawer({
  node,
  rawEdges,
  rawNodes,
  causalPaths,
  highlightedPath,
  onPathSelect,
  onClose,
}: Props) {
  if (!node) return null;

  const nodeMap = new Map(rawNodes.map((n) => [n.id, n]));
  const outgoing = rawEdges.filter(
    (e) => e.source === node.id && ["CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES", "MITIGATES"].includes(e.relation),
  );
  const incoming = rawEdges.filter(
    (e) => e.target === node.id && ["CAUSES", "CONTRIBUTES_TO", "MEDIATES", "AMPLIFIES"].includes(e.relation),
  );
  const color = CATEGORY_COLORS[node.category] ?? "#6b7280";
  const categoryLabel = CATEGORY_LABELS[node.category] ?? node.category;
  const categoryHint = CATEGORY_HINTS[node.category];

  // Filter out uninformative properties (internal / redundant)
  const displayProperties = Object.entries(node.properties).filter(
    ([k]) => !["label", "name", "category", "description"].includes(k),
  );

  return (
    <div className="h-full w-80 shrink-0 border-l border-gray-200 bg-white flex flex-col overflow-hidden">
      {/* Header */}
      <div
        className="flex items-start justify-between px-4 py-3 shrink-0 border-b"
        style={{ borderColor: `${color}30`, backgroundColor: `${color}08` }}
      >
        <div className="flex-1 min-w-0 pr-2">
          <span
            className="inline-block text-[10px] font-semibold px-2 py-0.5 rounded-full mb-1.5"
            style={{ backgroundColor: `${color}20`, color }}
          >
            {categoryLabel}
          </span>
          <h3 className="text-sm font-semibold text-gray-900 leading-snug">
            {node.name}
          </h3>
        </div>
        <button
          onClick={onClose}
          className="rounded-md p-1 hover:bg-white/60 transition-colors shrink-0"
          aria-label="Close"
        >
          <X className="h-4 w-4 text-gray-500" />
        </button>
      </div>

      {/* Scrollable body */}
      <div className="flex-1 overflow-y-auto divide-y divide-gray-100">

        {/* ── Context hint for this node type ──────────────────────────── */}
        {categoryHint && (
          <div className="px-4 py-3 bg-gray-50/60">
            <p className="text-[11px] text-gray-500 leading-relaxed">{categoryHint}</p>
          </div>
        )}

        {/* ── Description ──────────────────────────────────────────────── */}
        {node.description && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-1.5">
              What is this?
            </p>
            <p className="text-xs text-gray-600 leading-relaxed">{node.description}</p>
          </div>
        )}

        {/* ── Causal Paths to KPI ──────────────────────────────────────── */}
        {causalPaths.length > 0 && (
          <div className="p-4">
            <div className="flex items-center gap-1.5 mb-1">
              <Route className="h-3.5 w-3.5 text-blue-500" />
              <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-500">
                Impact Paths to Business Metrics
              </p>
            </div>
            <p className="text-[10px] text-gray-400 mb-2.5 leading-relaxed">
              Each path shows how this factor cascades into a KPI. Click a path to highlight it on the map.
            </p>
            <div className="space-y-2">
              {causalPaths.map((path, i) => {
                const active = isPathActive(path.nodes, highlightedPath);
                const hops = path.nodes.length - 1;
                return (
                  <button
                    key={i}
                    onClick={() => onPathSelect(active ? null : path.nodes)}
                    className={cn(
                      "w-full text-left rounded-lg border p-2.5 transition-all",
                      active
                        ? "border-sky-300 bg-sky-50 shadow-sm ring-1 ring-sky-200"
                        : "border-gray-200 bg-white hover:border-blue-200 hover:bg-blue-50/40",
                    )}
                  >
                    {/* Path chain */}
                    <div className="flex flex-wrap items-center gap-1 mb-2">
                      {path.nodes.map((nodeId, j) => {
                        const n = nodeMap.get(nodeId);
                        const c = CATEGORY_COLORS[n?.category ?? ""] ?? "#6b7280";
                        const isKPI = n?.category === "KPI";
                        return (
                          <span key={j} className="flex items-center gap-0.5">
                            <span
                              className="rounded px-1.5 py-0.5 text-[9px] font-medium"
                              style={{
                                backgroundColor: `${c}18`,
                                color: c,
                                border: `1px solid ${c}40`,
                                fontWeight: isKPI ? 700 : 500,
                              }}
                            >
                              {n?.name ?? nodeId}
                            </span>
                            {j < path.nodes.length - 1 && (
                              <ArrowRight className="h-2.5 w-2.5 text-gray-300 shrink-0" />
                            )}
                          </span>
                        );
                      })}
                    </div>

                    {/* Metadata row */}
                    <div className="flex items-center gap-3">
                      <div className="flex items-center gap-1">
                        <Clock className="h-2.5 w-2.5 text-gray-300" />
                        <span className="text-[9px] text-gray-400">{hops} {hops === 1 ? "step" : "steps"}</span>
                      </div>
                      <div className="flex-1 h-1.5 rounded-full bg-gray-100 overflow-hidden">
                        <div
                          className="h-full rounded-full transition-all"
                          style={{
                            width: `${path.score * 100}%`,
                            backgroundColor: path.score >= 0.7 ? "#16a34a" : path.score >= 0.5 ? "#d97706" : "#ef4444",
                          }}
                        />
                      </div>
                      <span className="text-[9px] text-gray-500 tabular-nums shrink-0">
                        {(path.score * 100).toFixed(0)}% causal strength
                      </span>
                    </div>
                  </button>
                );
              })}
            </div>

            {highlightedPath && (
              <button
                onClick={() => onPathSelect(null)}
                className="mt-2 text-[10px] text-blue-500 hover:text-blue-700 underline"
              >
                Clear path highlight
              </button>
            )}
          </div>
        )}

        {/* KPI node: explain how to use */}
        {node.category === "KPI" && causalPaths.length === 0 && (
          <div className="p-4">
            <div className="flex items-center gap-1.5 mb-2">
              <TrendingDown className="h-3.5 w-3.5 text-blue-400" />
              <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                What drives this metric?
              </p>
            </div>
            <p className="text-[11px] text-gray-500 leading-relaxed">
              Select an orange Root Cause Factor or yellow Chain Step node to trace which upstream drivers lead to this KPI.
            </p>
          </div>
        )}

        {/* ── Downstream effects (outgoing causal edges) ────────────────── */}
        {outgoing.length > 0 && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-0.5">
              Downstream Effects
              <span className="ml-1.5 text-gray-300 font-normal normal-case">
                ({outgoing.length})
              </span>
            </p>
            <p className="text-[10px] text-gray-400 mb-2">
              What does this factor lead to?
            </p>
            <div className="space-y-1">
              {outgoing.map((e) => {
                const target = nodeMap.get(e.target);
                const tc = CATEGORY_COLORS[target?.category ?? ""] ?? "#6b7280";
                return (
                  <div
                    key={e.id}
                    className="flex items-start gap-2 py-1.5 px-2 rounded-md hover:bg-gray-50 transition-colors"
                  >
                    <ArrowRight
                      className="h-3 w-3 mt-0.5 shrink-0"
                      style={{ color: `${color}80` }}
                    />
                    <div className="flex-1 min-w-0">
                      <p className="text-xs text-gray-800 font-medium truncate">
                        {target?.name ?? e.target}
                      </p>
                      <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
                        <span className="text-[9px] font-medium" style={{ color: tc }}>
                          {CATEGORY_LABELS[target?.category ?? ""] ?? target?.category}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span className="text-[9px] text-gray-500 italic">
                          {plainRelation(e.relation)}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span className="text-[9px] font-semibold" style={{ color: confColor(e.confidence) }}>
                          {confLabel(e.confidence)} ({(e.confidence * 100).toFixed(0)}%)
                        </span>
                        {e.is_validated && (
                          <span className="text-[9px] text-green-500 font-medium">✓ validated</span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* ── Upstream causes (incoming causal edges) ──────────────────── */}
        {incoming.length > 0 && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-0.5">
              Upstream Causes
              <span className="ml-1.5 text-gray-300 font-normal normal-case">
                ({incoming.length})
              </span>
            </p>
            <p className="text-[10px] text-gray-400 mb-2">
              What causes or amplifies this factor?
            </p>
            <div className="space-y-1">
              {incoming.map((e) => {
                const source = nodeMap.get(e.source);
                const sc = CATEGORY_COLORS[source?.category ?? ""] ?? "#6b7280";
                return (
                  <div
                    key={e.id}
                    className="flex items-start gap-2 py-1.5 px-2 rounded-md hover:bg-gray-50 transition-colors"
                  >
                    <ArrowLeft className="h-3 w-3 text-gray-300 mt-0.5 shrink-0" />
                    <div className="flex-1 min-w-0">
                      <p className="text-xs text-gray-800 font-medium truncate">
                        {source?.name ?? e.source}
                      </p>
                      <div className="flex items-center gap-1.5 mt-0.5 flex-wrap">
                        <span className="text-[9px] font-medium" style={{ color: sc }}>
                          {CATEGORY_LABELS[source?.category ?? ""] ?? source?.category}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span className="text-[9px] text-gray-500 italic">
                          {plainRelation(e.relation)}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span className="text-[9px] font-semibold" style={{ color: confColor(e.confidence) }}>
                          {confLabel(e.confidence)} ({(e.confidence * 100).toFixed(0)}%)
                        </span>
                        {e.is_validated && (
                          <span className="text-[9px] text-green-500 font-medium">✓ validated</span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* ── Recommended Actions (Intervention nodes only) ─────────────── */}
        {node.category === "Intervention" && (
          <div className="p-4">
            <div className="flex items-center gap-1.5 mb-2">
              <Zap className="h-3.5 w-3.5 text-green-500" />
              <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                About This Action
              </p>
            </div>
            <p className="text-[11px] text-gray-500 leading-relaxed">
              This action is linked to root cause factors that precede it. Running an RCA from the RCA Workspace will rank this action by expected impact and feasibility for your specific SKU and distribution center.
            </p>
          </div>
        )}

        {/* ── Properties (analyst-readable) ────────────────────────────── */}
        {displayProperties.length > 0 && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-2">
              Details
            </p>
            <div className="rounded-lg border border-gray-100 bg-gray-50/80 p-2.5 space-y-2">
              {displayProperties.map(([k, v]) => (
                <div key={k} className="flex items-start justify-between gap-3">
                  <span className="text-[10px] text-gray-500 font-medium shrink-0">
                    {friendlyKey(k)}
                  </span>
                  <span className="text-[10px] text-gray-700 text-right font-medium">
                    {friendlyValue(k, v)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {outgoing.length === 0 && incoming.length === 0 && causalPaths.length === 0 && node.category !== "KPI" && node.category !== "Intervention" && (
          <div className="p-4">
            <p className="text-xs text-gray-400 italic">
              No causal connections visible in current filter. Try enabling more node types in the left panel.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
