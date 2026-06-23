import { useQuery } from "@tanstack/react-query";
import { getGraph } from "../api-client";
import type { GraphNode, GraphEdge } from "../types";
import type { Node, Edge } from "reactflow";

const NODE_COLORS: Record<string, string> = {
  KPI:                "#3b82f6",
  CausalDriver:       "#f97316",
  Intervention:       "#16a34a",
  IntermediateFactor: "#eab308",
  Supplier:           "#a855f7",
  DistributionCenter: "#06b6d4",
  SKU:                "#ec4899",
  GoldTable:          "#6b7280",
  Risk:               "#ef4444",
  Logistics:          "#14b8a6",
};

function toFlowNodes(nodes: GraphNode[]): Node[] {
  return nodes.map((n, i) => ({
    id: n.id,
    type: "custom",
    position: { x: (i % 8) * 200, y: Math.floor(i / 8) * 120 },
    data: {
      label: n.name,
      category: n.category,
      description: n.description,
      properties: n.properties,
      color: NODE_COLORS[n.category] ?? "#6b7280",
    },
  }));
}

function toFlowEdges(edges: GraphEdge[]): Edge[] {
  return edges.map((e) => ({
    id: e.id,
    source: e.source,
    target: e.target,
    type: "causal",
    animated: !e.is_validated,
    style: {
      stroke: e.confidence >= 0.8 ? "#16a34a" : e.confidence >= 0.5 ? "#d97706" : "#ef4444",
      strokeWidth: e.confidence >= 0.8 ? 2 : 1.5,
      strokeDasharray: e.is_validated ? undefined : "4 3",
    },
    markerEnd: {
      type: "arrowclosed" as never,
      color: e.confidence >= 0.8 ? "#16a34a" : e.confidence >= 0.5 ? "#d97706" : "#ef4444",
    },
    data: { ...e },
  }));
}

export function useOntologyGraph() {
  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ["ontology-graph"],
    queryFn: getGraph,
    staleTime: 5 * 60 * 1000,
  });

  return {
    flowNodes: data ? toFlowNodes(data.nodes) : [],
    flowEdges: data ? toFlowEdges(data.edges) : [],
    rawNodes: data?.nodes ?? [],
    rawEdges: data?.edges ?? [],
    isLoading,
    isError,
    error,
    refetch,
  };
}
