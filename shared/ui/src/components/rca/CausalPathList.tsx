"use client";

import { useState } from "react";
import { ChevronDown, ChevronRight } from "lucide-react";
import type { CandidatePath } from "@/lib/types";
import { ConfidenceBadge } from "@/components/shared/ConfidenceBadge";
import { cn } from "@/lib/utils";

interface Props {
  paths: CandidatePath[];
  selectedPathId?: string;
  onSelect: (pathId: string) => void;
}

export function CausalPathList({ paths, selectedPathId, onSelect }: Props) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white divide-y divide-gray-50">
      <div className="px-4 py-3">
        <h3 className="text-sm font-semibold text-gray-700">
          Causal Paths ({paths.length})
        </h3>
      </div>
      {paths.map((path) => (
        <PathRow
          key={path.path_id}
          path={path}
          selected={path.path_id === selectedPathId}
          onSelect={() => onSelect(path.path_id)}
        />
      ))}
    </div>
  );
}

function PathRow({
  path,
  selected,
  onSelect,
}: {
  path: CandidatePath;
  selected: boolean;
  onSelect: () => void;
}) {
  const [expanded, setExpanded] = useState(false);

  return (
    <div
      className={cn(
        "px-4 py-3 cursor-pointer transition-colors",
        selected ? "bg-blue-50" : "hover:bg-gray-50",
      )}
      onClick={onSelect}
    >
      {/* Path chain */}
      <div className="flex items-center gap-1 flex-wrap text-xs">
        {path.nodes.map((node, i) => (
          <span key={i} className="flex items-center gap-1">
            <span
              className={cn(
                "rounded px-2 py-0.5 font-medium",
                i === 0
                  ? "bg-orange-100 text-orange-800"
                  : i === path.nodes.length - 1
                    ? "bg-blue-100 text-blue-800"
                    : "bg-gray-100 text-gray-700",
              )}
            >
              {node.replace(/_/g, " ")}
            </span>
            {i < path.nodes.length - 1 && (
              <ChevronRight className="h-3 w-3 text-gray-400 shrink-0" />
            )}
          </span>
        ))}
      </div>

      {/* Score bar */}
      <div className="mt-2 flex items-center gap-3">
        <div className="flex-1 h-1.5 rounded-full bg-gray-100">
          <div
            className="h-1.5 rounded-full bg-blue-500 transition-all"
            style={{ width: `${path.score * 100}%` }}
          />
        </div>
        <ConfidenceBadge score={path.score} />
        <button
          onClick={(e) => { e.stopPropagation(); setExpanded((p) => !p); }}
          className="text-gray-400 hover:text-gray-600"
        >
          {expanded ? <ChevronDown className="h-3.5 w-3.5" /> : <ChevronRight className="h-3.5 w-3.5" />}
        </button>
      </div>

      {/* Expanded breakdown */}
      {expanded && (
        <div className="mt-3 grid grid-cols-3 gap-2 text-xs">
          {Object.entries(path.score_breakdown).map(([signal, val]) => (
            <div key={signal} className="rounded bg-gray-50 px-2 py-1.5">
              <p className="text-gray-400 capitalize">{signal.replace(/_/g, " ")}</p>
              <p className="font-semibold text-gray-800">{(val * 100).toFixed(0)}%</p>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
