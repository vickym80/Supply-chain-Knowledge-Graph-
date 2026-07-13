"use client";

import { ArrowRight, GitBranch, Info, TrendingDown } from "lucide-react";
import { cn } from "@/lib/utils";

export interface PathDepthAnalysis {
  path_id: string;
  hops: number;
  root_cause: string;
  target_kpi: string;
  confidence_per_hop: number[];
  geometric_mean_confidence: number;
  cumulative_lag_days: number;
  data_coverage_pct: number;
  simplicity_score: number;
  method_recommendation: string;
  depth_rationale: string;
  shorter_path_exists: boolean;
  shorter_path_reason: string;
  longer_path_exists: boolean;
  longer_path_reason: string;
  score_breakdown: {
    entity_match: number;
    causal_confidence: number;
    data_recency: number;
    kpi_relevance: number;
    data_availability: number;
    path_simplicity: number;
    composite: number;
  };
}

interface Props {
  analyses: PathDepthAnalysis[];
}

const HOP_COLORS: Record<number, { bg: string; border: string; text: string; badge: string }> = {
  1: { bg: "bg-emerald-50", border: "border-emerald-200", text: "text-emerald-700", badge: "bg-emerald-100 text-emerald-800" },
  2: { bg: "bg-blue-50",    border: "border-blue-200",    text: "text-blue-700",    badge: "bg-blue-100 text-blue-800"    },
  3: { bg: "bg-amber-50",   border: "border-amber-200",   text: "text-amber-700",   badge: "bg-amber-100 text-amber-800"  },
  4: { bg: "bg-orange-50",  border: "border-orange-200",  text: "text-orange-700",  badge: "bg-orange-100 text-orange-800"},
};
const DEFAULT_HOP_COLOR = { bg: "bg-gray-50", border: "border-gray-200", text: "text-gray-700", badge: "bg-gray-100 text-gray-800" };

function ConfidenceHops({ confs }: { confs: number[] }) {
  return (
    <div className="flex items-center gap-1 flex-wrap">
      {confs.map((c, i) => {
        const color = c >= 0.8 ? "text-green-600" : c >= 0.6 ? "text-amber-600" : "text-red-500";
        return (
          <span key={i} className="flex items-center gap-1">
            <span className={cn("text-[10px] font-mono font-semibold", color)}>
              {(c * 100).toFixed(0)}%
            </span>
            {i < confs.length - 1 && (
              <TrendingDown className="h-2.5 w-2.5 text-gray-300" />
            )}
          </span>
        );
      })}
    </div>
  );
}

function ScoreBar({ label, value, weight }: { label: string; value: number; weight: number }) {
  const color = value >= 0.7 ? "bg-green-400" : value >= 0.4 ? "bg-amber-400" : "bg-red-400";
  return (
    <div className="flex items-center gap-2">
      <span className="text-[9px] text-gray-500 w-20 shrink-0 truncate">{label}</span>
      <div className="flex-1 h-1.5 rounded-full bg-gray-100 overflow-hidden">
        <div className={cn("h-full rounded-full", color)} style={{ width: `${value * 100}%` }} />
      </div>
      <span className="text-[9px] text-gray-500 w-8 text-right tabular-nums">
        {(value * 100).toFixed(0)}%
      </span>
      <span className="text-[9px] text-gray-300 w-8 text-right tabular-nums">
        ×{weight}
      </span>
    </div>
  );
}

function HopDepthItem({ analysis }: { analysis: PathDepthAnalysis }) {
  const cols = HOP_COLORS[analysis.hops] ?? DEFAULT_HOP_COLOR;

  return (
    <div className={cn("rounded-xl border p-3", cols.bg, cols.border)}>
      {/* Row 1: path_id + hop badge + gmean confidence */}
      <div className="flex items-center gap-2 mb-2">
        <GitBranch className={cn("h-3.5 w-3.5 shrink-0", cols.text)} />
        <span className="text-[11px] font-semibold text-gray-800 flex-1 truncate">
          {analysis.root_cause.replace(/_/g, " ")}
          <ArrowRight className="inline h-3 w-3 mx-1 text-gray-400" />
          <span className="text-gray-500">{analysis.target_kpi.replace(/_/g, " ")}</span>
        </span>
        {/* Hop badge */}
        <span className={cn("rounded-full px-2 py-0.5 text-[10px] font-bold", cols.badge)}>
          {analysis.hops} hop{analysis.hops !== 1 ? "s" : ""}
        </span>
      </div>

      {/* Row 2: per-hop confidence decay */}
      <div className="mb-2">
        <p className="text-[9px] text-gray-400 mb-1">Confidence decay per hop</p>
        <ConfidenceHops confs={analysis.confidence_per_hop} />
      </div>

      {/* Row 3: key metrics */}
      <div className="flex gap-3 mb-2.5 flex-wrap">
        <div className="text-center">
          <p className="text-[9px] text-gray-400">Geo. mean</p>
          <p className={cn("text-[11px] font-bold", cols.text)}>
            {(analysis.geometric_mean_confidence * 100).toFixed(0)}%
          </p>
        </div>
        <div className="text-center">
          <p className="text-[9px] text-gray-400">Lag (max)</p>
          <p className="text-[11px] font-bold text-gray-700">{analysis.cumulative_lag_days}d</p>
        </div>
        <div className="text-center">
          <p className="text-[9px] text-gray-400">Data cover</p>
          <p className="text-[11px] font-bold text-gray-700">
            {(analysis.data_coverage_pct * 100).toFixed(0)}%
          </p>
        </div>
        <div className="text-center">
          <p className="text-[9px] text-gray-400">Composite</p>
          <p className="text-[11px] font-bold text-gray-700">
            {(analysis.score_breakdown.composite * 100).toFixed(0)}%
          </p>
        </div>
      </div>

      {/* Row 4: 6-signal score bars */}
      <div className="space-y-1 mb-2.5 border-t border-white/60 pt-2">
        <ScoreBar label="Entity match"    value={analysis.score_breakdown.entity_match}    weight={0.30} />
        <ScoreBar label="Causal conf."    value={analysis.score_breakdown.causal_confidence} weight={0.25} />
        <ScoreBar label="Data recency"    value={analysis.score_breakdown.data_recency}    weight={0.15} />
        <ScoreBar label="KPI relevance"   value={analysis.score_breakdown.kpi_relevance}   weight={0.15} />
        <ScoreBar label="Data avail."     value={analysis.score_breakdown.data_availability} weight={0.10} />
        <ScoreBar label="Simplicity"      value={analysis.score_breakdown.path_simplicity} weight={0.05} />
      </div>

      {/* Row 5: causal method */}
      <div className="rounded-md bg-white/70 px-2.5 py-1.5 mb-2">
        <p className="text-[9px] font-semibold text-gray-500 uppercase tracking-wider mb-0.5">
          Causal method
        </p>
        <p className="text-[10px] text-gray-700 leading-snug">{analysis.method_recommendation}</p>
      </div>

      {/* Row 6: depth rationale */}
      <div className="rounded-md bg-white/70 px-2.5 py-1.5 mb-2">
        <p className="text-[9px] font-semibold text-gray-500 uppercase tracking-wider mb-0.5">
          Why this depth?
        </p>
        <p className="text-[10px] text-gray-700 leading-relaxed">{analysis.depth_rationale}</p>
      </div>

      {/* Row 7: shorter / longer */}
      {(analysis.shorter_path_exists || analysis.longer_path_exists) && (
        <div className="space-y-1.5">
          {analysis.shorter_path_exists && (
            <div className="flex items-start gap-1.5">
              <Info className="h-3 w-3 text-gray-400 mt-0.5 shrink-0" />
              <p className="text-[9px] text-gray-500 leading-relaxed">
                <span className="font-semibold">Shorter path exists —</span>{" "}
                {analysis.shorter_path_reason}
              </p>
            </div>
          )}
          {analysis.longer_path_exists && (
            <div className="flex items-start gap-1.5">
              <Info className="h-3 w-3 text-gray-400 mt-0.5 shrink-0" />
              <p className="text-[9px] text-gray-500 leading-relaxed">
                <span className="font-semibold">Longer path exists —</span>{" "}
                {analysis.longer_path_reason}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

export function HopDepthCard({ analyses }: Props) {
  if (!analyses.length) return null;

  return (
    <div className="rounded-xl border border-gray-200 bg-white overflow-hidden">
      {/* Header */}
      <div className="flex items-center gap-2 border-b border-gray-100 px-4 py-2.5">
        <GitBranch className="h-3.5 w-3.5 text-blue-500" />
        <span className="text-xs font-semibold text-gray-700">
          Causal Path Depth Analysis
        </span>
        <span className="ml-auto text-[10px] text-gray-400">
          How hop count is decided
        </span>
      </div>

      {/* Legend */}
      <div className="px-4 py-2 border-b border-gray-100 bg-gray-50/50">
        <p className="text-[10px] text-gray-500 leading-relaxed">
          Hop count is set by the ontology graph structure (what paths exist), then ranked by
          a 6-signal composite score that penalises chains with high cumulative lag, low
          geometric-mean confidence, or missing gold-table features.
        </p>
      </div>

      <div className="p-3 space-y-2">
        {analyses.map((a) => (
          <HopDepthItem key={a.path_id} analysis={a} />
        ))}
      </div>
    </div>
  );
}
