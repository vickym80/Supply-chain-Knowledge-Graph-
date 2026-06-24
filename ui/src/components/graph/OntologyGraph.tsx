"use client";

import ReactFlow, {
  Background,
  Controls,
  MiniMap,
  NodeTypes,
  Node,
  Edge,
  useNodesState,
  useEdgesState,
  useReactFlow,
  ReactFlowProvider,
  EdgeTypes,
  BaseEdge,
  EdgeProps,
  getBezierPath,
  EdgeLabelRenderer,
  NodeProps,
  Position,
} from "reactflow";
import "reactflow/dist/style.css";
import { useEffect, useRef, useCallback, useState } from "react";
import dagre from "dagre";

// ── Types ─────────────────────────────────────────────────────────────────────

interface CustomNodeData {
  label: string;
  category: string;
  color: string;
  description?: string;
  dimmed?: boolean;
  highlighted?: boolean;
  inPath?: boolean;
}

interface EdgeData {
  relation: string;
  confidence: number;
  is_validated: boolean;
  ate_estimate?: number;
  showLabels?: boolean;
}

// ── Planner-friendly category display names (canvas nodes) ────────────────────

const FRIENDLY_CATEGORY: Record<string, string> = {
  KPI: "Business Metric",
  CausalDriver: "Root Cause",
  Intervention: "Action",
  IntermediateFactor: "Chain Step",
  Supplier: "Supplier",
  DistributionCenter: "DC",
  SKU: "SKU",
  GoldTable: "Data Source",
  Risk: "Risk Factor",
  Logistics: "Logistics",
};

// ── Custom Node ───────────────────────────────────────────────────────────────

function CustomNode({ data, selected }: NodeProps<CustomNodeData>) {
  let borderColor = data.color;
  let boxShadow: string | undefined;

  if (data.inPath) {
    borderColor = "#0ea5e9";
    boxShadow = "0 0 0 2px #0ea5e9, 0 0 14px #0ea5e935";
  } else if (selected) {
    boxShadow = `0 0 0 2px ${data.color}, 0 0 16px ${data.color}30`;
  } else if (data.highlighted) {
    boxShadow = `0 0 0 1.5px ${data.color}90`;
  }

  return (
    <div
      title={data.description || undefined}
      style={{
        borderColor,
        backgroundColor: data.inPath
          ? `${data.color}20`
          : selected
            ? `${data.color}28`
            : `${data.color}12`,
        boxShadow,
        opacity: data.dimmed ? 0.12 : 1,
        transition: "opacity 0.18s ease, box-shadow 0.15s ease",
      }}
      className="rounded-lg border-2 px-3 py-2 text-xs font-medium w-40 text-center cursor-pointer select-none"
    >
      <p
        className="text-gray-800 truncate font-semibold text-[11px] leading-tight"
        title={data.label}
      >
        {data.label}
      </p>
      <p
        className="text-[9px] mt-0.5 truncate font-semibold uppercase tracking-wide"
        style={{ color: data.color, opacity: 0.8 }}
      >
        {FRIENDLY_CATEGORY[data.category] ?? data.category}
      </p>
    </div>
  );
}

// ── Custom Edge ───────────────────────────────────────────────────────────────

function CausalEdge({
  id,
  sourceX,
  sourceY,
  targetX,
  targetY,
  sourcePosition,
  targetPosition,
  data,
  markerEnd,
  style,
}: EdgeProps<EdgeData>) {
  const [hovered, setHovered] = useState(false);
  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    sourcePosition,
    targetX,
    targetY,
    targetPosition,
  });

  const showTooltip = hovered || data?.showLabels;
  const conf = data?.confidence ?? 0;
  const confLabel = conf >= 0.8 ? "High" : conf >= 0.5 ? "Med" : "Low";
  const confColor =
    conf >= 0.8 ? "#16a34a" : conf >= 0.5 ? "#d97706" : "#ef4444";

  return (
    <>
      {/* Wide transparent hit area for easy hover */}
      <path
        d={edgePath}
        fill="none"
        stroke="transparent"
        strokeWidth={14}
        onMouseEnter={() => setHovered(true)}
        onMouseLeave={() => setHovered(false)}
        style={{ cursor: "pointer" }}
      />
      <BaseEdge
        id={id}
        path={edgePath}
        markerEnd={markerEnd}
        style={{
          ...style,
          strokeWidth: hovered
            ? ((style?.strokeWidth as number) ?? 1.5) + 0.8
            : style?.strokeWidth,
        }}
      />
      {showTooltip && (data?.relation || data?.confidence !== undefined) && (
        <EdgeLabelRenderer>
          <div
            style={{
              position: "absolute",
              transform: `translate(-50%, -50%) translate(${labelX}px,${labelY}px)`,
              pointerEvents: "none",
              zIndex: 1000,
            }}
            className="flex items-center gap-1 rounded-full bg-gray-900/90 px-2 py-0.5 text-[9px] font-medium text-white shadow-lg backdrop-blur-sm whitespace-nowrap"
          >
            {data?.relation && (
              <span className="opacity-80">{data.relation}</span>
            )}
            {data?.relation && <span className="opacity-25">·</span>}
            <span style={{ color: confColor }}>
              {confLabel} {(conf * 100).toFixed(0)}%
            </span>
            {data?.is_validated && (
              <span className="ml-0.5 text-green-400 opacity-70">✓</span>
            )}
          </div>
        </EdgeLabelRenderer>
      )}
    </>
  );
}

const NODE_TYPES: NodeTypes = { custom: CustomNode as never };
const EDGE_TYPES: EdgeTypes = { causal: CausalEdge as never };

// ── Dagre layout (LR direction, Left/Right handles) ───────────────────────────

function applyDagreLayout(nodes: Node[], edges: Edge[]): Node[] {
  const g = new dagre.graphlib.Graph();
  g.setGraph({ rankdir: "LR", nodesep: 55, ranksep: 130, marginx: 30, marginy: 30 });
  g.setDefaultEdgeLabel(() => ({}));
  nodes.forEach((n) => g.setNode(n.id, { width: 144, height: 56 }));
  edges.forEach((e) => {
    if (g.hasNode(e.source) && g.hasNode(e.target))
      g.setEdge(e.source, e.target);
  });
  dagre.layout(g);
  return nodes.map((n) => {
    const pos = g.node(n.id);
    return pos
      ? {
          ...n,
          position: { x: pos.x - 72, y: pos.y - 28 },
          sourcePosition: Position.Right,
          targetPosition: Position.Left,
        }
      : n;
  });
}

// ── Inner graph canvas ─────────────────────────────────────────────────────────

interface Props {
  initialNodes: Node[];
  initialEdges: Edge[];
  onNodeClick?: (node: Node) => void;
  onPaneClick?: () => void;
  showEdgeLabels?: boolean;
  highlightedPath?: string[] | null;
}

function GraphCanvas({
  initialNodes,
  initialEdges,
  onNodeClick,
  onPaneClick,
  showEdgeLabels,
  highlightedPath,
}: Props) {
  const [nodes, setNodes, onNodesChange] = useNodesState<CustomNodeData>([]);
  const [edges, setEdges, onEdgesChange] = useEdgesState([]);
  const { fitView } = useReactFlow();

  const layoutApplied = useRef(false);
  const prevNodeCount = useRef(0);
  // Base edges without any dimming — used as source of truth for restoring styles
  const baseEdgesRef = useRef<Edge[]>([]);
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null);

  // ── Effect 1: layout + filter visibility ──────────────────────────────────

  useEffect(() => {
    if (!initialNodes.length) return;

    const shouldRelayout =
      !layoutApplied.current || initialNodes.length !== prevNodeCount.current;

    const baseEdges = initialEdges.map((e) => ({
      ...e,
      data: { ...e.data, showLabels: showEdgeLabels ?? false },
    }));
    baseEdgesRef.current = baseEdges;

    if (shouldRelayout) {
      const laid = applyDagreLayout(initialNodes, initialEdges);
      setNodes(
        laid.map((n) => ({
          ...n,
          data: { ...n.data, dimmed: false, highlighted: false, inPath: false },
        })),
      );
      setEdges(baseEdges);
      prevNodeCount.current = initialNodes.length;
      layoutApplied.current = true;
      setSelectedNodeId(null);
      setTimeout(() => fitView({ padding: 0.15, duration: 600 }), 100);
    } else {
      // Filter change: toggle visibility only, preserve positions
      setEdges(baseEdges);
      setNodes((prev) => {
        const visibleIds = new Set(initialNodes.map((n) => n.id));
        return prev.map((n) => ({
          ...n,
          hidden: !visibleIds.has(n.id),
          data: { ...n.data, dimmed: false, highlighted: false, inPath: false },
        }));
      });
    }
  }, [initialNodes, initialEdges]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Effect 2: edge labels toggle ──────────────────────────────────────────

  useEffect(() => {
    const updater = (e: Edge) => ({
      ...e,
      data: { ...e.data, showLabels: showEdgeLabels ?? false },
    });
    setEdges((prev) => prev.map(updater));
    baseEdgesRef.current = baseEdgesRef.current.map(updater);
  }, [showEdgeLabels]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Effect 3: combined visual state (path mode → neighbor mode → clear) ───

  useEffect(() => {
    const baseMap = new Map(baseEdgesRef.current.map((e) => [e.id, e]));

    // PATH MODE: a specific causal chain is selected from the drawer
    if (highlightedPath && highlightedPath.length > 0) {
      const pathSet = new Set(highlightedPath);

      setNodes((prev) =>
        prev.map((n) => ({
          ...n,
          data: {
            ...n.data,
            dimmed: !pathSet.has(n.id),
            highlighted: false,
            inPath: pathSet.has(n.id),
          },
        })),
      );

      setEdges((prev) =>
        prev.map((e) => {
          const base = baseMap.get(e.id);
          let inPath = false;
          for (let i = 0; i < highlightedPath.length - 1; i++) {
            if (
              e.source === highlightedPath[i] &&
              e.target === highlightedPath[i + 1]
            ) {
              inPath = true;
              break;
            }
          }
          return {
            ...e,
            style: {
              ...(base?.style ?? e.style),
              stroke: inPath ? "#0ea5e9" : base?.style?.stroke ?? e.style?.stroke,
              strokeWidth: inPath ? 3 : base?.style?.strokeWidth ?? e.style?.strokeWidth,
              opacity: inPath ? 1 : 0.05,
            },
            markerEnd: inPath
              ? { type: "arrowclosed" as never, color: "#0ea5e9", width: 12, height: 12 }
              : (base?.markerEnd ?? e.markerEnd),
          };
        }),
      );
      return;
    }

    // NEIGHBOR MODE: a node is selected, highlight direct connections
    if (selectedNodeId) {
      const neighborIds = new Set<string>();
      baseEdgesRef.current.forEach((e) => {
        if (e.source === selectedNodeId) neighborIds.add(e.target);
        if (e.target === selectedNodeId) neighborIds.add(e.source);
      });

      setNodes((prev) =>
        prev.map((n) => ({
          ...n,
          data: {
            ...n.data,
            dimmed: n.id !== selectedNodeId && !neighborIds.has(n.id),
            highlighted: neighborIds.has(n.id),
            inPath: false,
          },
        })),
      );

      setEdges((prev) =>
        prev.map((e) => {
          const base = baseMap.get(e.id);
          const isConnected =
            e.source === selectedNodeId || e.target === selectedNodeId;
          return {
            ...e,
            style: {
              ...(base?.style ?? e.style),
              opacity: isConnected ? 1 : 0.07,
            },
            markerEnd: base?.markerEnd ?? e.markerEnd,
          };
        }),
      );
      return;
    }

    // CLEAR: restore full visibility
    setNodes((prev) =>
      prev.map((n) => ({
        ...n,
        data: { ...n.data, dimmed: false, highlighted: false, inPath: false },
      })),
    );
    setEdges((prev) =>
      prev.map((e) => {
        const base = baseMap.get(e.id);
        return {
          ...e,
          style: base?.style ? { ...base.style, opacity: 1 } : { ...e.style, opacity: 1 },
          markerEnd: base?.markerEnd ?? e.markerEnd,
        };
      }),
    );
  }, [selectedNodeId, highlightedPath]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Handlers ──────────────────────────────────────────────────────────────

  const handleNodeClick = useCallback(
    (_: React.MouseEvent, node: Node) => {
      setSelectedNodeId((prev) => (prev === node.id ? null : node.id));
      onNodeClick?.(node);
    },
    [onNodeClick],
  );

  const handlePaneClick = useCallback(() => {
    setSelectedNodeId(null);
    onPaneClick?.();
  }, [onPaneClick]);

  return (
    <ReactFlow
      nodes={nodes}
      edges={edges}
      onNodesChange={onNodesChange}
      onEdgesChange={onEdgesChange}
      nodeTypes={NODE_TYPES}
      edgeTypes={EDGE_TYPES}
      onNodeClick={handleNodeClick}
      onPaneClick={handlePaneClick}
      fitView
      minZoom={0.05}
      maxZoom={3}
      deleteKeyCode={null}
      className="bg-gray-50/60"
      defaultEdgeOptions={{
        type: "causal",
        animated: false,
        markerEnd: { type: "arrowclosed" as never, width: 10, height: 10 },
      }}
    >
      <Background color="#e5e7eb" gap={28} size={1} />
      <Controls showInteractive={false} className="shadow-sm" />
      <MiniMap
        nodeColor={(n) => (n.data as CustomNodeData).color ?? "#6b7280"}
        maskColor="rgba(0,0,0,0.03)"
        style={{ border: "1px solid #e5e7eb", borderRadius: "8px" }}
        zoomable
        pannable
      />
    </ReactFlow>
  );
}

// ── Public export ──────────────────────────────────────────────────────────────

export function OntologyGraph(props: Props) {
  return (
    <ReactFlowProvider>
      <GraphCanvas {...props} />
    </ReactFlowProvider>
  );
}
