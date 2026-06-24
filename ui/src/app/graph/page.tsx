"use client";

import { useState, useMemo } from "react";
import { useOntologyGraph } from "@/lib/hooks/useOntologyGraph";
import { OntologyGraph } from "@/components/graph/OntologyGraph";
import { NodeDetailDrawer } from "@/components/graph/NodeDetailDrawer";
import type { CausalPath } from "@/components/graph/NodeDetailDrawer";
import { GraphFilter } from "@/components/graph/GraphFilter";
import { LoadingSkeleton } from "@/components/shared/LoadingSkeleton";
import { cn } from "@/lib/utils";
import type { GraphEdge, GraphNode } from "@/lib/types";
import type { Node } from "reactflow";
import { Tag, MousePointerClick, Network, TrendingDown, Zap } from "lucide-react";

const ALL_CATEGORIES = new Set([
  "KPI",
  "CausalDriver",
  "Intervention",
  "IntermediateFactor",
  "Supplier",
  "DistributionCenter",
  "SKU",
  "GoldTable",
]);

// ── Client-side causal path finding ──────────────────────────────────────────

function findPathsToKPI(
  startId: string,
  edges: GraphEdge[],
  nodes: GraphNode[],
): CausalPath[] {
  const kpiIds = new Set(
    nodes.filter((n) => n.category === "KPI").map((n) => n.id),
  );
  if (kpiIds.has(startId)) return [];

  const adj = new Map<string, Array<{ target: string; confidence: number }>>();
  edges.forEach((e) => {
    if (!adj.has(e.source)) adj.set(e.source, []);
    adj.get(e.source)!.push({ target: e.target, confidence: e.confidence });
  });

  const results: CausalPath[] = [];
  const visited = new Set<string>([startId]);

  function dfs(current: string, path: string[], confs: number[]) {
    if (results.length >= 6 || path.length > 6) return;
    if (kpiIds.has(current) && path.length > 1) {
      const score = confs.length
        ? Math.pow(confs.reduce((a, b) => a * b, 1), 1 / confs.length)
        : 0;
      results.push({ nodes: [...path], score });
      return;
    }
    for (const { target, confidence } of adj.get(current) ?? []) {
      if (!visited.has(target)) {
        visited.add(target);
        dfs(target, [...path, target], [...confs, confidence]);
        visited.delete(target);
      }
    }
  }

  dfs(startId, [startId], []);
  return results.sort((a, b) => b.score - a.score);
}

// ── Page ─────────────────────────────────────────────────────────────────────

export default function GraphPage() {
  const { flowNodes, flowEdges, rawNodes, rawEdges, isLoading, isError } =
    useOntologyGraph();

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [highlightedPath, setHighlightedPath] = useState<string[] | null>(null);
  const [search, setSearch] = useState("");
  const [enabledCategories, setEnabledCategories] = useState(
    new Set(ALL_CATEGORIES),
  );
  const [showEdgeLabels, setShowEdgeLabels] = useState(false);

  const selectedNode: GraphNode | null = useMemo(
    () =>
      selectedNodeId
        ? (rawNodes.find((n) => n.id === selectedNodeId) ?? null)
        : null,
    [selectedNodeId, rawNodes],
  );

  const causalPaths = useMemo(() => {
    if (!selectedNodeId || !rawEdges.length || !rawNodes.length) return [];
    return findPathsToKPI(selectedNodeId, rawEdges, rawNodes);
  }, [selectedNodeId, rawEdges, rawNodes]);

  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    rawNodes.forEach((n) => {
      counts[n.category] = (counts[n.category] ?? 0) + 1;
    });
    return counts;
  }, [rawNodes]);

  // Key stats shown in the page header for planners
  const headerStats = useMemo(() => [
    {
      label: "Root Cause Factors",
      value: categoryCounts["CausalDriver"] ?? 0,
      color: "#f97316",
      icon: TrendingDown,
    },
    {
      label: "Business Metrics",
      value: categoryCounts["KPI"] ?? 0,
      color: "#3b82f6",
      icon: Network,
    },
    {
      label: "Recommended Actions",
      value: categoryCounts["Intervention"] ?? 0,
      color: "#16a34a",
      icon: Zap,
    },
  ], [categoryCounts]);

  const filteredNodes = useMemo(
    () =>
      flowNodes.filter((n) => {
        const data = n.data as { category: string; label: string };
        return (
          enabledCategories.has(data.category) &&
          (!search || data.label.toLowerCase().includes(search.toLowerCase()))
        );
      }),
    [flowNodes, search, enabledCategories],
  );

  const filteredNodeIds = useMemo(
    () => new Set(filteredNodes.map((n) => n.id)),
    [filteredNodes],
  );

  const filteredEdges = useMemo(
    () =>
      flowEdges.filter(
        (e) => filteredNodeIds.has(e.source) && filteredNodeIds.has(e.target),
      ),
    [flowEdges, filteredNodeIds],
  );

  function handleCategoryToggle(category: string, enabled: boolean) {
    setEnabledCategories((prev) => {
      const next = new Set(prev);
      enabled ? next.add(category) : next.delete(category);
      return next;
    });
  }

  function handleNodeClick(node: Node) {
    setSelectedNodeId((prev) => (prev === node.id ? null : node.id));
    setHighlightedPath(null);
  }

  function handlePaneClick() {
    setSelectedNodeId(null);
    setHighlightedPath(null);
  }

  function handlePathSelect(path: string[] | null) {
    if (!path) {
      setHighlightedPath(null);
      return;
    }
    setHighlightedPath((prev) => {
      if (
        prev &&
        prev.length === path.length &&
        prev.every((id, i) => id === path[i])
      ) {
        return null;
      }
      return path;
    });
  }

  if (isLoading) {
    return (
      <div className="space-y-4">
        <div className="h-20 rounded-xl border border-gray-100 bg-white p-5">
          <LoadingSkeleton lines={2} />
        </div>
        <div className="h-[calc(100vh-14rem)] rounded-xl border border-gray-200 bg-white p-8">
          <LoadingSkeleton lines={10} />
        </div>
      </div>
    );
  }

  if (isError) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700">
        Failed to load the causal map. Make sure the API server is running on port 9050.
      </div>
    );
  }

  return (
    <div className="flex flex-col gap-3 h-[calc(100vh-5rem)]">

      {/* ── Page header: persona-oriented title + stat chips ─────────── */}
      <div className="rounded-xl border border-gray-100 bg-white px-5 py-3.5 flex items-center justify-between shrink-0">
        <div>
          <h1 className="text-sm font-semibold text-gray-900">Causal Knowledge Map</h1>
          <p className="text-xs text-gray-500 mt-0.5">
            Explore how supply chain factors connect and drive business metrics. Click any node to trace its impact.
          </p>
        </div>
        <div className="flex items-center gap-4">
          {headerStats.map((stat) => (
            <div key={stat.label} className="flex items-center gap-2 text-right">
              <div
                className="h-7 w-7 rounded-lg flex items-center justify-center shrink-0"
                style={{ backgroundColor: `${stat.color}15` }}
              >
                <stat.icon className="h-3.5 w-3.5" style={{ color: stat.color }} />
              </div>
              <div>
                <p className="text-sm font-bold text-gray-900 leading-none">{stat.value}</p>
                <p className="text-[9px] text-gray-400 leading-tight mt-0.5">{stat.label}</p>
              </div>
            </div>
          ))}
        </div>
      </div>

      {/* ── Main graph area ──────────────────────────────────────────────── */}
      <div className="flex-1 min-h-0 rounded-xl border border-gray-200 bg-white overflow-hidden flex flex-col">
        {/* Toolbar */}
        <div className="flex items-center justify-between border-b border-gray-100 px-4 py-2 shrink-0">
          <div className="flex items-center gap-3">
            <span className="text-xs text-gray-400">
              {filteredNodes.length} nodes · {filteredEdges.length} connections
            </span>
            {highlightedPath && (
              <span className="flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-[10px] font-medium text-sky-700 border border-sky-200">
                Tracing path · {highlightedPath.length} nodes
              </span>
            )}
          </div>
          <div className="flex items-center gap-2">
            {!selectedNodeId && (
              <span className="flex items-center gap-1 text-[10px] text-gray-400">
                <MousePointerClick className="h-3 w-3" />
                Click a node to explore
              </span>
            )}
            <button
              onClick={() => setShowEdgeLabels((v) => !v)}
              className={cn(
                "flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
                showEdgeLabels
                  ? "border-blue-200 bg-blue-50 text-blue-700"
                  : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50",
              )}
            >
              <Tag className="h-3.5 w-3.5" />
              Show Relation Labels
            </button>
          </div>
        </div>

        {/* Body: filter | graph | drawer */}
        <div className="flex flex-1 min-h-0">
          {/* Left: filter sidebar */}
          <div className="w-56 shrink-0 border-r border-gray-100 overflow-hidden">
            <GraphFilter
              search={search}
              onSearch={setSearch}
              onCategoryToggle={handleCategoryToggle}
              enabledCategories={enabledCategories}
              categoryCounts={categoryCounts}
            />
          </div>

          {/* Center: graph canvas */}
          <div className="flex-1 min-w-0 relative">
            <OntologyGraph
              initialNodes={filteredNodes}
              initialEdges={filteredEdges}
              onNodeClick={handleNodeClick}
              onPaneClick={handlePaneClick}
              showEdgeLabels={showEdgeLabels}
              highlightedPath={highlightedPath}
            />

            {/* Empty-state overlay — shown when nothing selected and no highlight */}
            {!selectedNodeId && !highlightedPath && rawNodes.length > 0 && (
              <div className="absolute bottom-16 left-1/2 -translate-x-1/2 pointer-events-none">
                <div className="flex items-center gap-2 rounded-full bg-white/90 border border-gray-200 shadow-sm px-4 py-2 text-xs text-gray-500 backdrop-blur-sm">
                  <MousePointerClick className="h-3.5 w-3.5 text-orange-400 shrink-0" />
                  Click an orange <strong className="text-orange-500">Root Cause Factor</strong> to trace its impact on business metrics
                </div>
              </div>
            )}
          </div>

          {/* Right: node detail drawer */}
          {selectedNode && (
            <NodeDetailDrawer
              node={selectedNode}
              rawEdges={rawEdges}
              rawNodes={rawNodes}
              causalPaths={causalPaths}
              highlightedPath={highlightedPath}
              onPathSelect={handlePathSelect}
              onClose={() => {
                setSelectedNodeId(null);
                setHighlightedPath(null);
              }}
            />
          )}
        </div>
      </div>
    </div>
  );
}
