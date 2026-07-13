"use client";

import type { GraphNode, GraphEdge, DriverEvidenceRecord } from "@/lib/types";
import { ArrowLeft, ArrowRight, X, Route, Microscope } from "lucide-react";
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
  // Only populated when the Graph Explorer's Investigation Surface mode is
  // on and this node is an evidence-eligible category.
  evidence?: DriverEvidenceRecord[];
}

function confColor(v: number) {
  return v >= 0.8 ? "#16a34a" : v >= 0.5 ? "#d97706" : "#ef4444";
}
function confLabel(v: number) {
  return v >= 0.8 ? "High" : v >= 0.5 ? "Med" : "Low";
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
  evidence,
}: Props) {
  if (!node) return null;

  const nodeMap = new Map(rawNodes.map((n) => [n.id, n]));
  const outgoing = rawEdges.filter((e) => e.source === node.id);
  const incoming = rawEdges.filter((e) => e.target === node.id);
  const color = CATEGORY_COLORS[node.category] ?? "#6b7280";

  return (
    <div className="h-full w-72 shrink-0 border-l border-gray-200 bg-white flex flex-col overflow-hidden">
      {/* Header */}
      <div className="flex items-start justify-between border-b border-gray-100 px-4 py-3 shrink-0">
        <div className="flex-1 min-w-0 pr-2">
          <span
            className="inline-block text-[10px] font-semibold px-2 py-0.5 rounded-full mb-1.5"
            style={{ backgroundColor: `${color}18`, color }}
          >
            {node.category}
          </span>
          <h3 className="text-sm font-semibold text-gray-900 leading-snug">
            {node.name}
          </h3>
        </div>
        <button
          onClick={onClose}
          className="rounded-md p-1 hover:bg-gray-100 transition-colors shrink-0"
          aria-label="Close"
        >
          <X className="h-4 w-4 text-gray-500" />
        </button>
      </div>

      {/* Scrollable body */}
      <div className="flex-1 overflow-y-auto divide-y divide-gray-100">
        {/* ── Description ──────────────────────────────────────────────── */}
        {node.description && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-1.5">
              Description
            </p>
            <p className="text-xs text-gray-600 leading-relaxed">
              {node.description}
            </p>
          </div>
        )}

        {/* ── Evidence (Investigation Surface mode only) ──────────────────── */}
        {evidence !== undefined && (
          <div className="p-4">
            <div className="flex items-center gap-1.5 mb-2.5">
              <Microscope className="h-3.5 w-3.5 text-violet-500" />
              <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                Evidence Records
              </p>
              <span className="ml-auto text-[10px] font-semibold text-violet-600">
                {evidence.length}
              </span>
            </div>
            {evidence.length === 0 ? (
              <p className="text-[11px] text-gray-400 italic">
                No supporting evidence records — this is a theoretical causal
                link with no dated instance data behind it yet.
              </p>
            ) : (
              <div className="space-y-1.5 max-h-56 overflow-y-auto">
                {evidence.slice(0, 10).map((ev) => (
                  <div
                    key={ev.evidence_id}
                    className="rounded-lg border border-violet-100 bg-violet-50/40 px-2.5 py-1.5"
                  >
                    <div className="flex items-center justify-between gap-2">
                      <span className="text-[10px] font-medium text-gray-700">
                        {ev.evidence_type.replace(/_/g, " ")}
                      </span>
                      <span className="text-[9px] text-gray-400 tabular-nums">
                        {ev.date}
                      </span>
                    </div>
                    <div className="mt-0.5 flex items-center gap-2 text-[9px] text-gray-500">
                      {ev.observed_value !== null && (
                        <span>
                          observed <b className="text-gray-700">{ev.observed_value}</b>
                          {ev.threshold_value !== null && (
                            <> / threshold {ev.threshold_value}</>
                          )}
                        </span>
                      )}
                      {ev.severity && (
                        <span
                          className={cn(
                            "rounded-full px-1.5 py-0.5 font-semibold",
                            ev.severity === "high"
                              ? "bg-red-100 text-red-600"
                              : ev.severity === "medium"
                                ? "bg-amber-100 text-amber-600"
                                : "bg-gray-100 text-gray-500",
                          )}
                        >
                          {ev.severity}
                        </span>
                      )}
                    </div>
                  </div>
                ))}
                {evidence.length > 10 && (
                  <p className="text-[9px] text-gray-400 text-center pt-0.5">
                    +{evidence.length - 10} more record{evidence.length - 10 === 1 ? "" : "s"}
                  </p>
                )}
              </div>
            )}
          </div>
        )}

        {/* ── Causal Paths to KPI ──────────────────────────────────────── */}
        {causalPaths.length > 0 && (
          <div className="p-4">
            <div className="flex items-center gap-1.5 mb-2.5">
              <Route className="h-3.5 w-3.5 text-blue-500" />
              <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                Causal Paths to KPI
              </p>
              <span className="text-[9px] text-gray-300 ml-auto">
                click to trace
              </span>
            </div>
            <div className="space-y-1.5">
              {causalPaths.map((path, i) => {
                const active = isPathActive(path.nodes, highlightedPath);
                return (
                  <button
                    key={i}
                    onClick={() =>
                      onPathSelect(active ? null : path.nodes)
                    }
                    className={cn(
                      "w-full text-left rounded-lg border p-2.5 transition-all",
                      active
                        ? "border-sky-300 bg-sky-50 shadow-sm ring-1 ring-sky-200"
                        : "border-gray-200 bg-gray-50 hover:border-blue-200 hover:bg-blue-50/50",
                    )}
                  >
                    {/* Path chain */}
                    <div className="flex flex-wrap items-center gap-1 mb-1.5">
                      {path.nodes.map((nodeId, j) => {
                        const n = nodeMap.get(nodeId);
                        const c = CATEGORY_COLORS[n?.category ?? ""] ?? "#6b7280";
                        const isKPI = n?.category === "KPI";
                        return (
                          <span key={j} className="flex items-center gap-1">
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

                    {/* Confidence bar */}
                    <div className="flex items-center gap-2 mt-0.5">
                      <div className="flex-1 h-1 rounded-full bg-gray-200 overflow-hidden">
                        <div
                          className="h-full rounded-full bg-sky-400 transition-all"
                          style={{ width: `${path.score * 100}%` }}
                        />
                      </div>
                      <span className="text-[9px] text-gray-500 tabular-nums shrink-0">
                        {(path.score * 100).toFixed(0)}% confidence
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

        {/* KPI node: no outgoing paths */}
        {node.category === "KPI" && (
          <div className="p-4">
            <div className="flex items-center gap-1.5 mb-2">
              <Route className="h-3.5 w-3.5 text-blue-400" />
              <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
                Causal Paths
              </p>
            </div>
            <p className="text-[11px] text-gray-400 italic">
              This is a KPI outcome node. Select a driver or intermediate node to trace paths leading to it.
            </p>
          </div>
        )}

        {/* ── Outgoing connections ──────────────────────────────────────── */}
        {outgoing.length > 0 && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-2">
              Causes / Influences
              <span className="ml-1.5 text-gray-300 font-normal normal-case">
                ({outgoing.length})
              </span>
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
                      style={{ color: `${color}70` }}
                    />
                    <div className="flex-1 min-w-0">
                      <p className="text-xs text-gray-800 font-medium truncate">
                        {target?.name ?? e.target}
                      </p>
                      <div className="flex items-center gap-1 mt-0.5 flex-wrap">
                        <span
                          className="text-[9px] font-medium"
                          style={{ color: tc }}
                        >
                          {target?.category ?? "Unknown"}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span className="text-[9px] text-gray-400 font-mono">
                          {e.relation}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span
                          className="text-[9px] font-semibold"
                          style={{ color: confColor(e.confidence) }}
                        >
                          {confLabel(e.confidence)}{" "}
                          {(e.confidence * 100).toFixed(0)}%
                        </span>
                        {e.is_validated && (
                          <span className="text-[9px] text-green-500">✓</span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* ── Incoming connections ──────────────────────────────────────── */}
        {incoming.length > 0 && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-2">
              Influenced By
              <span className="ml-1.5 text-gray-300 font-normal normal-case">
                ({incoming.length})
              </span>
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
                      <div className="flex items-center gap-1 mt-0.5 flex-wrap">
                        <span
                          className="text-[9px] font-medium"
                          style={{ color: sc }}
                        >
                          {source?.category ?? "Unknown"}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span className="text-[9px] text-gray-400 font-mono">
                          {e.relation}
                        </span>
                        <span className="text-gray-200">·</span>
                        <span
                          className="text-[9px] font-semibold"
                          style={{ color: confColor(e.confidence) }}
                        >
                          {confLabel(e.confidence)}{" "}
                          {(e.confidence * 100).toFixed(0)}%
                        </span>
                        {e.is_validated && (
                          <span className="text-[9px] text-green-500">✓</span>
                        )}
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        )}

        {/* ── Properties ───────────────────────────────────────────────── */}
        {Object.keys(node.properties).length > 0 && (
          <div className="p-4">
            <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-2">
              Properties
            </p>
            <div className="rounded-lg border border-gray-100 bg-gray-50 p-2.5 space-y-1.5">
              {Object.entries(node.properties).map(([k, v]) => (
                <div
                  key={k}
                  className="flex items-start justify-between gap-2 text-[11px]"
                >
                  <span className="text-gray-400 font-medium shrink-0 capitalize">
                    {k.replace(/_/g, " ")}
                  </span>
                  <span className="text-gray-700 text-right break-all font-mono text-[10px]">
                    {String(v)}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}

        {outgoing.length === 0 && incoming.length === 0 && causalPaths.length === 0 && (
          <div className="p-4">
            <p className="text-xs text-gray-400 italic">
              No connections in current view.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
