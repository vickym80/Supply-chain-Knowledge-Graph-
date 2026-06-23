"use client";

import { Search } from "lucide-react";
import { cn } from "@/lib/utils";

const CATEGORIES = [
  "KPI",
  "CausalDriver",
  "Intervention",
  "IntermediateFactor",
  "Supplier",
  "DistributionCenter",
  "SKU",
  "GoldTable",
];

const COLORS: Record<string, string> = {
  KPI: "#3b82f6",
  CausalDriver: "#f97316",
  Intervention: "#16a34a",
  IntermediateFactor: "#eab308",
  Supplier: "#a855f7",
  DistributionCenter: "#06b6d4",
  SKU: "#ec4899",
  GoldTable: "#6b7280",
};

const LABELS: Record<string, string> = {
  KPI: "KPI",
  CausalDriver: "Causal Driver",
  Intervention: "Intervention",
  IntermediateFactor: "Intermediate",
  Supplier: "Supplier",
  DistributionCenter: "Distribution DC",
  SKU: "SKU",
  GoldTable: "Gold Table",
};

interface Props {
  search: string;
  onSearch: (q: string) => void;
  onCategoryToggle: (category: string, enabled: boolean) => void;
  enabledCategories: Set<string>;
  categoryCounts: Record<string, number>;
}

export function GraphFilter({
  search,
  onSearch,
  onCategoryToggle,
  enabledCategories,
  categoryCounts,
}: Props) {
  const allEnabled = CATEGORIES.every((c) => enabledCategories.has(c));

  function toggleAll() {
    if (allEnabled) {
      CATEGORIES.forEach((c) => onCategoryToggle(c, false));
    } else {
      CATEGORIES.forEach((c) => onCategoryToggle(c, true));
    }
  }

  return (
    <div className="h-full flex flex-col p-3 gap-3 bg-white">
      {/* Search */}
      <div className="relative">
        <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-gray-400 pointer-events-none" />
        <input
          value={search}
          onChange={(e) => onSearch(e.target.value)}
          placeholder="Search nodes…"
          className="w-full rounded-lg border border-gray-200 bg-gray-50 pl-8 pr-3 py-1.5 text-xs focus:border-blue-500 focus:bg-white focus:outline-none transition-colors"
        />
      </div>

      {/* Node type filters */}
      <div className="flex-1 overflow-y-auto min-h-0">
        <div className="flex items-center justify-between mb-2">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
            Node Types
          </p>
          <button
            onClick={toggleAll}
            className="text-[9px] font-medium text-blue-500 hover:text-blue-700 transition-colors"
          >
            {allEnabled ? "None" : "All"}
          </button>
        </div>
        <div className="space-y-0.5">
          {CATEGORIES.map((cat) => {
            const enabled = enabledCategories.has(cat);
            const count = categoryCounts[cat] ?? 0;
            return (
              <label
                key={cat}
                className={cn(
                  "flex items-center gap-2 cursor-pointer rounded-md px-2 py-1.5 transition-colors hover:bg-gray-50",
                  !enabled && "opacity-40",
                )}
              >
                <input
                  type="checkbox"
                  checked={enabled}
                  onChange={(e) => onCategoryToggle(cat, e.target.checked)}
                  className="sr-only"
                />
                {/* Color dot — filled when enabled, ring-only when disabled */}
                <span
                  className="h-2.5 w-2.5 rounded-full shrink-0 transition-colors"
                  style={{
                    backgroundColor: enabled ? COLORS[cat] : "transparent",
                    boxShadow: `0 0 0 2px ${COLORS[cat]}`,
                  }}
                />
                <span className="text-xs text-gray-700 flex-1 leading-none">
                  {LABELS[cat] ?? cat}
                </span>
                <span className="text-[10px] text-gray-400 font-medium tabular-nums">
                  {count}
                </span>
              </label>
            );
          })}
        </div>
      </div>

      {/* Edge confidence legend */}
      <div className="border-t border-gray-100 pt-3 shrink-0">
        <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-2">
          Edge Confidence
        </p>
        <div className="space-y-1.5 px-0.5">
          {[
            { color: "#16a34a", label: "High ≥ 0.8", dash: undefined },
            { color: "#d97706", label: "Medium ≥ 0.5", dash: undefined },
            { color: "#ef4444", label: "Low < 0.5", dash: undefined },
            { color: "#9ca3af", label: "Unvalidated", dash: "4 2" },
          ].map(({ color, label, dash }) => (
            <div key={label} className="flex items-center gap-2">
              <svg width="20" height="8" className="shrink-0">
                <line
                  x1="0"
                  y1="4"
                  x2="20"
                  y2="4"
                  stroke={color}
                  strokeWidth="2"
                  strokeDasharray={dash}
                />
              </svg>
              <span className="text-[10px] text-gray-500">{label}</span>
            </div>
          ))}
        </div>
      </div>

      {/* Interaction tips */}
      <div className="border-t border-gray-100 pt-3 shrink-0">
        <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-2">
          How to Use
        </p>
        <div className="space-y-1 text-[10px] text-gray-400 leading-relaxed">
          <p>· Click node → highlight connections</p>
          <p>· Hover edge → see relation + confidence</p>
          <p>· Click canvas → deselect</p>
          <p>· Scroll to zoom · drag to pan</p>
        </div>
      </div>
    </div>
  );
}
