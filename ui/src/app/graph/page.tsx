"use client";

import { useState, useMemo, useEffect } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRouter, useSearchParams } from "next/navigation";
import { useOntologyGraph } from "@/lib/hooks/useOntologyGraph";
import { getDriverEvidence, getEvidenceSummary } from "@/lib/api-client";
import { OntologyGraph } from "@/components/graph/OntologyGraph";
import { NodeDetailDrawer } from "@/components/graph/NodeDetailDrawer";
import type { CausalPath } from "@/components/graph/NodeDetailDrawer";
import { GraphFilter } from "@/components/graph/GraphFilter";
import { LoadingSkeleton } from "@/components/shared/LoadingSkeleton";
import { cn } from "@/lib/utils";
import type { GraphEdge, GraphNode } from "@/lib/types";
import type { Node } from "reactflow";
import { Tag, Microscope, RotateCcw } from "lucide-react";

// Categories whose nodes can carry EVIDENCES relationships from mock
// instance data — the only ones Investigation Surface mode decorates.
const EVIDENCE_ELIGIBLE_CATEGORIES = new Set(["CausalDriver", "IntermediateFactor"]);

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
// BFS/DFS from selectedNodeId following outgoing edges until a KPI node is hit.
// Returns up to 6 paths ranked by geometric mean of edge confidences.

function findPathsToKPI(
  startId: string,
  edges: GraphEdge[],
  nodes: GraphNode[],
): CausalPath[] {
  const kpiIds = new Set(
    nodes.filter((n) => n.category === "KPI").map((n) => n.id),
  );
  if (kpiIds.has(startId)) return []; // selected IS a KPI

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
        ? Math.pow(
            confs.reduce((a, b) => a * b, 1),
            1 / confs.length,
          )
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
  const router = useRouter();
  const searchParams = useSearchParams();

  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);
  const [highlightedPath, setHighlightedPath] = useState<string[] | null>(null);
  const [search, setSearch] = useState("");
  const [enabledCategories, setEnabledCategories] = useState(
    new Set(ALL_CATEGORIES),
  );
  const [showEdgeLabels, setShowEdgeLabels] = useState(false);
  const [investigationMode, setInvestigationMode] = useState(false);

  // Deep-link entry from an RCA result: /graph?path=id1,id2,id3&kpi=...
  // Force every category on so no filter can hide a node the path needs,
  // then highlight it and auto-enter Investigation Surface mode.
  useEffect(() => {
    const pathParam = searchParams.get("path");
    if (!pathParam) return;
    setEnabledCategories(new Set(ALL_CATEGORIES));
    setHighlightedPath(pathParam.split(","));
    setInvestigationMode(true);
  }, [searchParams]);

  // Evidence-record counts per driver — only fetched in Investigation
  // Surface mode, so the default ontology-audit view costs nothing extra.
  const { data: evidenceSummary } = useQuery({
    queryKey: ["evidence-summary"],
    queryFn: getEvidenceSummary,
    enabled: investigationMode,
    staleTime: 5 * 60 * 1000,
  });

  // Derive selected node object
  const selectedNode: GraphNode | null = useMemo(
    () =>
      selectedNodeId
        ? (rawNodes.find((n) => n.id === selectedNodeId) ?? null)
        : null,
    [selectedNodeId, rawNodes],
  );

  // Dated evidence for the selected node, when it's an evidence-eligible
  // category and Investigation Surface mode is on.
  const { data: selectedNodeEvidence } = useQuery({
    queryKey: ["driver-evidence", selectedNodeId],
    queryFn: () => getDriverEvidence(selectedNodeId as string),
    enabled:
      investigationMode &&
      !!selectedNodeId &&
      EVIDENCE_ELIGIBLE_CATEGORIES.has(selectedNode?.category ?? ""),
  });

  // Compute causal paths from selected node to any KPI node
  const causalPaths = useMemo(() => {
    if (!selectedNodeId || !rawEdges.length || !rawNodes.length) return [];
    return findPathsToKPI(selectedNodeId, rawEdges, rawNodes);
  }, [selectedNodeId, rawEdges, rawNodes]);

  // Category counts for the sidebar
  const categoryCounts = useMemo(() => {
    const counts: Record<string, number> = {};
    rawNodes.forEach((n) => {
      counts[n.category] = (counts[n.category] ?? 0) + 1;
    });
    return counts;
  }, [rawNodes]);

  // Filtered nodes based on active categories + search
  const filteredNodes = useMemo(
    () =>
      flowNodes.filter((n) => {
        const data = n.data as { category: string; label: string };
        return (
          enabledCategories.has(data.category) &&
          (!search ||
            data.label.toLowerCase().includes(search.toLowerCase()))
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
        (e) =>
          filteredNodeIds.has(e.source) && filteredNodeIds.has(e.target),
      ),
    [flowEdges, filteredNodeIds],
  );

  // Decorate with live evidence counts only in Investigation Surface mode —
  // the plain ontology-audit view (investigationMode === false) is untouched.
  // Evidence-eligible nodes with no matching summary entry get an explicit
  // 0 badge (surfaces "purely theoretical, no supporting data" links); other
  // categories (KPI/SKU/etc.) never carry EVIDENCES edges, so they're left
  // undecorated rather than badged with a meaningless 0.
  const canvasNodes = useMemo(() => {
    if (!investigationMode || !evidenceSummary) return filteredNodes;
    return filteredNodes.map((n) => {
      const data = n.data as { category: string };
      if (!EVIDENCE_ELIGIBLE_CATEGORIES.has(data.category)) return n;
      const evidence = evidenceSummary[n.id];
      return {
        ...n,
        data: {
          ...n.data,
          evidenceCount: evidence?.count ?? 0,
          evidenceDate: evidence?.latest_date ?? null,
        },
      };
    });
  }, [filteredNodes, investigationMode, evidenceSummary]);

  // ── Handlers ───────────────────────────────────────────────────────────────

  function handleCategoryToggle(category: string, enabled: boolean) {
    setEnabledCategories((prev) => {
      const next = new Set(prev);
      enabled ? next.add(category) : next.delete(category);
      return next;
    });
  }

  function handleNodeClick(node: Node) {
    // Toggle selection; always clear any path highlight on node change
    setSelectedNodeId((prev) => (prev === node.id ? null : node.id));
    setHighlightedPath(null);
  }

  function handlePaneClick() {
    setSelectedNodeId(null);
    setHighlightedPath(null);
  }

  function handleEnterInvestigationMode() {
    setInvestigationMode(true);
  }

  function handleReset() {
    setInvestigationMode(false);
    setHighlightedPath(null);
    setSelectedNodeId(null);
    setEnabledCategories(new Set(ALL_CATEGORIES));
    setSearch("");
    router.replace("/graph");
  }

  function handlePathSelect(path: string[] | null) {
    if (!path) {
      setHighlightedPath(null);
      return;
    }
    // Toggle: clicking the same path again clears it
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

  // ── Render ─────────────────────────────────────────────────────────────────

  if (isLoading) {
    return (
      <div className="h-[calc(100vh-8rem)] rounded-xl border border-gray-200 bg-white p-8">
        <LoadingSkeleton lines={12} />
      </div>
    );
  }

  if (isError) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-sm text-red-700">
        Failed to load graph. Make sure the API server is running on port 9050.
      </div>
    );
  }

  return (
    <div className="h-[calc(100vh-8rem)] rounded-xl border border-gray-200 bg-white overflow-hidden flex flex-col">
      {/* ── Header ─────────────────────────────────────────────────────────── */}
      <div className="flex items-center justify-between border-b border-gray-100 px-4 py-2.5 shrink-0">
        <div className="flex items-center gap-3">
          <h2 className="text-sm font-semibold text-gray-800">
            Ontology Graph
          </h2>
          <span className="text-[11px] text-gray-400">
            {filteredNodes.length} nodes · {filteredEdges.length} edges
          </span>
          {highlightedPath && (
            <span className="flex items-center gap-1 rounded-full bg-sky-100 px-2.5 py-0.5 text-[10px] font-medium text-sky-700 border border-sky-200">
              Tracing path · {highlightedPath.length} nodes
            </span>
          )}
          {investigationMode && (
            <span className="flex items-center gap-1 rounded-full bg-violet-100 px-2.5 py-0.5 text-[10px] font-medium text-violet-700 border border-violet-200">
              <Microscope className="h-3 w-3" />
              Investigation Surface
            </span>
          )}
        </div>
        <div className="flex items-center gap-2">
          <button
            onClick={handleEnterInvestigationMode}
            disabled={investigationMode}
            className={cn(
              "flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
              investigationMode
                ? "border-gray-100 bg-gray-50 text-gray-300 cursor-not-allowed"
                : "border-violet-200 bg-violet-50 text-violet-700 hover:bg-violet-100",
            )}
          >
            <Microscope className="h-3.5 w-3.5" />
            Investigation Surface
          </button>
          <button
            onClick={handleReset}
            disabled={!investigationMode && !highlightedPath}
            className={cn(
              "flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors",
              !investigationMode && !highlightedPath
                ? "border-gray-100 bg-gray-50 text-gray-300 cursor-not-allowed"
                : "border-gray-200 bg-white text-gray-600 hover:bg-gray-50",
            )}
          >
            <RotateCcw className="h-3.5 w-3.5" />
            Reset
          </button>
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
            Edge Labels
          </button>
        </div>
      </div>

      {/* ── Body: filter | graph | drawer ──────────────────────────────────── */}
      <div className="flex flex-1 min-h-0">
        {/* Left: filter sidebar */}
        <div className="w-52 shrink-0 border-r border-gray-100 overflow-hidden">
          <GraphFilter
            search={search}
            onSearch={setSearch}
            onCategoryToggle={handleCategoryToggle}
            enabledCategories={enabledCategories}
            categoryCounts={categoryCounts}
          />
        </div>

        {/* Center: graph canvas */}
        <div className="flex-1 min-w-0">
          <OntologyGraph
            initialNodes={canvasNodes}
            initialEdges={filteredEdges}
            onNodeClick={handleNodeClick}
            onPaneClick={handlePaneClick}
            showEdgeLabels={showEdgeLabels}
            highlightedPath={highlightedPath}
          />
        </div>

        {/* Right: node detail drawer — only when a node is selected */}
        {selectedNode && (
          <NodeDetailDrawer
            node={selectedNode}
            rawEdges={rawEdges}
            rawNodes={rawNodes}
            causalPaths={causalPaths}
            highlightedPath={highlightedPath}
            onPathSelect={handlePathSelect}
            evidence={investigationMode ? selectedNodeEvidence : undefined}
            onClose={() => {
              setSelectedNodeId(null);
              setHighlightedPath(null);
            }}
          />
        )}
      </div>
    </div>
  );
}
