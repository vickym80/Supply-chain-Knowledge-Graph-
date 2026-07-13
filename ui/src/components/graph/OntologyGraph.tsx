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
  useStore,
  ReactFlowProvider,
  EdgeTypes,
  BaseEdge,
  EdgeProps,
  getBezierPath,
  EdgeLabelRenderer,
  NodeProps,
  Handle,
  Position,
} from "reactflow";
import "reactflow/dist/style.css";
import { useEffect, useRef, useCallback, useState } from "react";
import {
  forceSimulation,
  forceManyBody,
  forceLink,
  forceCollide,
  forceCenter,
  SimulationNodeDatum,
} from "d3-force";

// Neo4j-Browser-style circular nodes: every node shares this diameter, so
// both the force layout's collision radius and the floating-edge boundary
// math below can rely on a single constant instead of per-node dimensions.
const NODE_DIAMETER = 72;

const HIDDEN_HANDLE_STYLE: React.CSSProperties = {
  opacity: 0,
  pointerEvents: "none",
  width: 1,
  height: 1,
};

// ── Types ─────────────────────────────────────────────────────────────────────

interface CustomNodeData {
  label: string;
  category: string;
  color: string;
  description?: string;
  dimmed?: boolean;
  highlighted?: boolean;
  inPath?: boolean;
  // Only populated by graph/page.tsx when Investigation Surface mode is on.
  evidenceCount?: number;
  evidenceDate?: string | null;
}

interface EdgeData {
  relation: string;
  confidence: number;
  is_validated: boolean;
  ate_estimate?: number;
  showLabels?: boolean;
}

// ── Custom Node (Neo4j-style circle) ────────────────────────────────────────────

function CustomNode({ data, selected }: NodeProps<CustomNodeData>) {
  let boxShadow: string | undefined;
  let scale = 1;

  if (data.inPath) {
    // Deliberately much stronger than plain selection/neighbor highlight —
    // this is the "prominent RCA-relevant node" treatment, only ever set
    // when arriving via the RCA page's "View in Graph Explorer" link.
    boxShadow = "0 0 0 4px #0ea5e9, 0 0 28px 6px #0ea5e970";
    scale = 1.18;
  } else if (selected) {
    boxShadow = `0 0 0 3px ${data.color}, 0 0 18px ${data.color}40`;
  } else if (data.highlighted) {
    boxShadow = `0 0 0 2px ${data.color}b0`;
  }

  return (
    <div
      title={`${data.category}: ${data.label}${data.description ? ` — ${data.description}` : ""}`}
      style={{
        width: NODE_DIAMETER,
        height: NODE_DIAMETER,
        backgroundColor: data.color,
        boxShadow,
        opacity: data.dimmed ? 0.06 : 1,
        transform: `scale(${scale})`,
        transition: "opacity 0.18s ease, box-shadow 0.15s ease, transform 0.2s ease",
      }}
      className="relative rounded-full flex items-center justify-center text-center cursor-pointer select-none"
    >
      {/* Hidden handles — required by React Flow for connection validity,
          not used for edge geometry (see CausalEdge's floating-edge math). */}
      <Handle type="target" position={Position.Top} style={HIDDEN_HANDLE_STYLE} isConnectable={false} />
      <Handle type="source" position={Position.Bottom} style={HIDDEN_HANDLE_STYLE} isConnectable={false} />

      {data.evidenceCount !== undefined && (
        <span
          title={
            data.evidenceCount > 0
              ? `${data.evidenceCount} evidence record${data.evidenceCount === 1 ? "" : "s"}${data.evidenceDate ? ` · latest ${data.evidenceDate}` : ""}`
              : "No supporting evidence records — theoretical link only"
          }
          className={`absolute -top-1.5 -right-1.5 rounded-full px-1.5 py-0.5 text-[8px] font-bold shadow-sm border z-10 ${
            data.evidenceCount > 0
              ? "bg-violet-600 text-white border-violet-700"
              : "bg-white text-gray-300 border-gray-200"
          }`}
        >
          {data.evidenceCount > 0 ? data.evidenceCount : "0"}
        </span>
      )}
      <p className="text-white font-semibold text-[9px] leading-tight line-clamp-2 px-1.5 drop-shadow-sm">
        {data.label}
      </p>
    </div>
  );
}

// ── Custom Edge (floating — connects at circle boundaries, Neo4j-style) ────────

function CausalEdge({
  id,
  source,
  target,
  data,
  markerEnd,
  style,
}: EdgeProps<EdgeData>) {
  const [hovered, setHovered] = useState(false);

  const sourceNode = useStore(
    useCallback((s) => s.nodeInternals.get(source), [source]),
  );
  const targetNode = useStore(
    useCallback((s) => s.nodeInternals.get(target), [target]),
  );

  if (!sourceNode?.positionAbsolute || !targetNode?.positionAbsolute) return null;

  const r = NODE_DIAMETER / 2;
  const c1 = {
    x: sourceNode.positionAbsolute.x + r,
    y: sourceNode.positionAbsolute.y + r,
  };
  const c2 = {
    x: targetNode.positionAbsolute.x + r,
    y: targetNode.positionAbsolute.y + r,
  };
  const dx = c2.x - c1.x;
  const dy = c2.y - c1.y;
  const dist = Math.sqrt(dx * dx + dy * dy) || 1;
  const ux = dx / dist;
  const uy = dy / dist;

  // Boundary point on each circle facing the other node — the essence of
  // a "floating edge": since both circles share the same radius, this is
  // just a point projected along the line between the two centers.
  const sourceX = c1.x + ux * r;
  const sourceY = c1.y + uy * r;
  const targetX = c2.x - ux * r;
  const targetY = c2.y - uy * r;

  const [edgePath, labelX, labelY] = getBezierPath({
    sourceX,
    sourceY,
    targetX,
    targetY,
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

// ── Force-directed layout (Neo4j-Browser-style organic clustering) ─────────────

interface SimNode extends SimulationNodeDatum {
  id: string;
}

function applyForceLayout(nodes: Node[], edges: Edge[]): Node[] {
  const nodeIds = new Set(nodes.map((n) => n.id));
  const simNodes: SimNode[] = nodes.map((n) => ({ id: n.id }));
  const simLinks = edges
    .filter((e) => nodeIds.has(e.source) && nodeIds.has(e.target))
    .map((e) => ({ source: e.source, target: e.target }));

  // Run synchronously to convergence rather than an animated live
  // simulation — a one-shot layout-then-render pass, same pattern the
  // previous dagre layout used. d3-force's default node initialization
  // (a deterministic golden-angle spiral when x/y are unset) keeps this
  // reproducible across reloads for the same node/edge set.
  const simulation = forceSimulation(simNodes)
    .force("charge", forceManyBody().strength(-400))
    .force(
      "link",
      forceLink<SimNode, { source: string; target: string }>(simLinks)
        .id((d) => d.id)
        .distance(130),
    )
    .force("collide", forceCollide(NODE_DIAMETER / 2 + 12))
    .force("center", forceCenter(0, 0))
    .stop();

  for (let i = 0; i < 300; i++) simulation.tick();

  const posById = new Map(simNodes.map((n) => [n.id, { x: n.x ?? 0, y: n.y ?? 0 }]));
  return nodes.map((n) => {
    const pos = posById.get(n.id);
    return pos
      ? { ...n, position: { x: pos.x - NODE_DIAMETER / 2, y: pos.y - NODE_DIAMETER / 2 } }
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
      const laid = applyForceLayout(initialNodes, initialEdges);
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
      // Filter change or data-only update (e.g. Investigation Surface
      // evidence badges): toggle visibility, preserve positions, and merge
      // in the latest `data` from `initialNodes` — this used to re-copy
      // each node's stale previous `data`, silently dropping any new
      // fields (like evidenceCount) the parent attached without changing
      // the node count.
      setEdges(baseEdges);
      setNodes((prev) => {
        const latestById = new Map(initialNodes.map((n) => [n.id, n]));
        return prev.map((n) => {
          const latest = latestById.get(n.id);
          return {
            ...n,
            hidden: !latest,
            data: { ...(latest?.data ?? n.data), dimmed: false, highlighted: false, inPath: false },
          };
        });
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

    // PATH MODE: a specific causal chain is selected from the drawer, or
    // arrived via the RCA page's "View in Graph Explorer" deep link.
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
              strokeWidth: inPath ? 4 : base?.style?.strokeWidth ?? e.style?.strokeWidth,
              opacity: inPath ? 1 : 0.05,
            },
            markerEnd: inPath
              ? { type: "arrowclosed" as never, color: "#0ea5e9", width: 14, height: 14 }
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
    // Re-run whenever `initialNodes` changes too (not just selection/path):
    // Effect 1 unconditionally resets dimmed/highlighted/inPath to false on
    // every data-only update (e.g. Investigation Surface evidence badges
    // arriving after a path is already highlighted) — this re-derives the
    // correct highlight state afterward instead of leaving it cleared.
  }, [selectedNodeId, highlightedPath, initialNodes]); // eslint-disable-line react-hooks/exhaustive-deps

  // ── Effect 4: zoom to the highlighted path (prominence for RCA deep-links) ─
  // Deliberately depends only on `highlightedPath` (not `initialNodes`), so
  // it fires once when a path is highlighted/cleared and doesn't re-zoom on
  // every unrelated data refresh (e.g. evidence badges loading in).

  useEffect(() => {
    if (highlightedPath && highlightedPath.length > 0) {
      fitView({
        nodes: highlightedPath.map((id) => ({ id })),
        padding: 0.4,
        duration: 600,
      });
    }
  }, [highlightedPath]); // eslint-disable-line react-hooks/exhaustive-deps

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
