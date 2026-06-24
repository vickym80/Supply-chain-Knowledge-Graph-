"use client";

import { Search, Lightbulb } from "lucide-react";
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

// Planner-friendly display labels — the internal category keys remain unchanged
const LABELS: Record<string, string> = {
  KPI:                 "Business Metric (KPI)",
  CausalDriver:        "Root Cause Factor",
  Intervention:        "Recommended Action",
  IntermediateFactor:  "Chain Step",
  Supplier:            "Supplier",
  DistributionCenter:  "Distribution Center",
  SKU:                 "Product (SKU)",
  GoldTable:           "Data Source",
};

// Quick-focus presets for planners — show only the strategically relevant layers
const PRESETS = [
  {
    label: "Causal chain only",
    description: "Root causes → chain steps → KPIs",
    categories: ["KPI", "CausalDriver", "IntermediateFactor"],
  },
  {
    label: "Actions view",
    description: "What can we do about each driver?",
    categories: ["KPI", "CausalDriver", "Intervention"],
  },
  {
    label: "Full network",
    description: "All node types",
    categories: CATEGORIES,
  },
];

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

  function applyPreset(categories: string[]) {
    const preset = new Set(categories);
    CATEGORIES.forEach((c) => onCategoryToggle(c, preset.has(c)));
  }

  return (
    <div className="h-full flex flex-col p-3 gap-3 bg-white">
      {/* Search */}
      <div className="relative">
        <Search className="absolute left-2.5 top-2.5 h-3.5 w-3.5 text-gray-400 pointer-events-none" />
        <input
          value={search}
          onChange={(e) => onSearch(e.target.value)}
          placeholder="Search by name…"
          className="w-full rounded-lg border border-gray-200 bg-gray-50 pl-8 pr-3 py-1.5 text-xs focus:border-blue-500 focus:bg-white focus:outline-none transition-colors"
        />
      </div>

      {/* Quick-focus presets */}
      <div>
        <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-1.5">
          Quick Focus
        </p>
        <div className="space-y-1">
          {PRESETS.map((preset) => {
            const active =
              preset.categories.length === enabledCategories.size &&
              preset.categories.every((c) => enabledCategories.has(c));
            return (
              <button
                key={preset.label}
                onClick={() => applyPreset(preset.categories)}
                className={cn(
                  "w-full text-left rounded-md px-2.5 py-1.5 text-xs transition-colors border",
                  active
                    ? "bg-blue-50 border-blue-200 text-blue-700 font-medium"
                    : "bg-gray-50 border-gray-100 text-gray-600 hover:border-blue-100 hover:bg-blue-50/40",
                )}
              >
                <p className="font-medium leading-none mb-0.5">{preset.label}</p>
                <p className="text-[10px] text-gray-400 leading-none">{preset.description}</p>
              </button>
            );
          })}
        </div>
      </div>

      {/* Node type filters */}
      <div className="flex-1 overflow-y-auto min-h-0">
        <div className="flex items-center justify-between mb-2">
          <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400">
            Filter by Type
          </p>
          <button
            onClick={() => CATEGORIES.forEach((c) => onCategoryToggle(c, !allEnabled))}
            className="text-[9px] font-medium text-blue-500 hover:text-blue-700 transition-colors"
          >
            {allEnabled ? "Hide all" : "Show all"}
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
                {count > 0 && (
                  <span className="text-[10px] text-gray-400 font-medium tabular-nums">
                    {count}
                  </span>
                )}
              </label>
            );
          })}
        </div>
      </div>

      {/* Edge confidence legend */}
      <div className="border-t border-gray-100 pt-3 shrink-0">
        <p className="text-[10px] font-semibold uppercase tracking-wider text-gray-400 mb-2">
          Causal Strength
        </p>
        <div className="space-y-1.5 px-0.5">
          {[
            { color: "#16a34a", label: "Strong causal link (≥ 80%)" },
            { color: "#d97706", label: "Moderate link (50–80%)" },
            { color: "#ef4444", label: "Weak / uncertain (< 50%)" },
            { color: "#9ca3af", label: "Not yet validated", dash: "4 2" },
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

      {/* How to use — styled as a tip callout */}
      <div className="border-t border-gray-100 pt-3 shrink-0">
        <div className="rounded-lg bg-amber-50 border border-amber-100 p-2.5">
          <div className="flex items-center gap-1.5 mb-1.5">
            <Lightbulb className="h-3 w-3 text-amber-500 shrink-0" />
            <p className="text-[10px] font-semibold text-amber-700">How to explore</p>
          </div>
          <div className="space-y-1 text-[10px] text-amber-700 leading-relaxed">
            <p>1. Click an orange node to see what it affects</p>
            <p>2. In the right panel, click a path to highlight it on the map</p>
            <p>3. Hover an arrow to see causal strength</p>
            <p>4. Scroll to zoom · drag to pan</p>
          </div>
        </div>
      </div>
    </div>
  );
}
