import type { RootCause } from "@/lib/types";
import { CheckCircle, Clock, AlertCircle, TrendingUp, ShieldCheck } from "lucide-react";
import { cn } from "@/lib/utils";

interface InterventionRanking {
  id: string;
  composite_score: number;
  causal_evidence_weight: number;
  impact_score: number;
  feasibility_score: number;
  lead_time_score: number;
  approval_required: boolean;
  action_owner: string;
  estimated_impact_days: number;
  rationale: string;
}

interface Props {
  rootCauses: RootCause[];
}

const ACTION_LABELS: Record<string, string> = {
  expedite_po:                    "Expedite PO",
  activate_alternate_supplier:    "Alternate Supplier",
  air_freight_escalation:         "Air Freight",
  rebalance_inventory:            "Rebalance Inventory",
  increase_safety_stock:          "Increase Safety Stock",
  override_forecast:              "Override Forecast",
  adjust_replenishment_frequency: "Adjust Replenishment",
  port_diversion:                 "Port Diversion",
};

function scoreBar(value: number, color: string) {
  return (
    <div className="flex-1 h-1 rounded-full bg-gray-100 overflow-hidden">
      <div
        className={cn("h-full rounded-full", color)}
        style={{ width: `${Math.min(value, 1) * 100}%` }}
      />
    </div>
  );
}

function InterventionRow({
  ranking,
  rank,
}: {
  ranking: InterventionRanking;
  rank: number;
}) {
  const label = ACTION_LABELS[ranking.id] ?? ranking.id.replace(/_/g, " ");
  const scoreColor =
    ranking.composite_score >= 0.6
      ? "text-green-600"
      : ranking.composite_score >= 0.35
      ? "text-amber-600"
      : "text-gray-500";

  return (
    <div className="px-4 py-3 hover:bg-gray-50/60 transition-colors">
      <div className="flex items-start gap-3">
        {/* Rank badge */}
        <span className="mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full bg-blue-100 text-[10px] font-bold text-blue-700">
          {rank}
        </span>

        <div className="flex-1 min-w-0">
          {/* Name + score */}
          <div className="flex items-center gap-2">
            <CheckCircle className="h-3.5 w-3.5 text-blue-500 shrink-0" />
            <p className="text-sm font-medium text-gray-900 flex-1 truncate">{label}</p>
            <span className={cn("text-xs font-bold tabular-nums", scoreColor)}>
              {(ranking.composite_score * 100).toFixed(0)}
            </span>
          </div>

          {/* Rationale */}
          {ranking.rationale && (
            <p className="text-[10px] text-gray-500 mt-0.5 leading-snug">
              {ranking.rationale}
            </p>
          )}

          {/* 4-signal mini bars */}
          <div className="mt-1.5 space-y-1">
            <div className="flex items-center gap-1.5 text-[9px] text-gray-400">
              <span className="w-14 shrink-0">Causal</span>
              {scoreBar(ranking.causal_evidence_weight, "bg-purple-400")}
              <span className="w-6 tabular-nums text-right">
                {(ranking.causal_evidence_weight * 100).toFixed(0)}%
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-[9px] text-gray-400">
              <span className="w-14 shrink-0">Impact</span>
              {scoreBar(ranking.impact_score, "bg-blue-400")}
              <span className="w-6 tabular-nums text-right">
                {(ranking.impact_score * 100).toFixed(0)}%
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-[9px] text-gray-400">
              <span className="w-14 shrink-0">Feasibility</span>
              {scoreBar(ranking.feasibility_score, "bg-emerald-400")}
              <span className="w-6 tabular-nums text-right">
                {(ranking.feasibility_score * 100).toFixed(0)}%
              </span>
            </div>
            <div className="flex items-center gap-1.5 text-[9px] text-gray-400">
              <span className="w-14 shrink-0">Lead time</span>
              {scoreBar(ranking.lead_time_score, "bg-amber-400")}
              <span className="w-6 tabular-nums text-right">
                {(ranking.lead_time_score * 100).toFixed(0)}%
              </span>
            </div>
          </div>

          {/* Meta chips */}
          <div className="flex items-center gap-2 mt-1.5 flex-wrap">
            {ranking.estimated_impact_days > 0 && (
              <span className="flex items-center gap-1 text-[10px] text-gray-500">
                <Clock className="h-3 w-3" />
                {ranking.estimated_impact_days}d to impact
              </span>
            )}
            {ranking.action_owner && (
              <span className="flex items-center gap-1 text-[10px] text-gray-500">
                <TrendingUp className="h-3 w-3" />
                {ranking.action_owner}
              </span>
            )}
            {ranking.approval_required ? (
              <span className="flex items-center gap-1 text-[10px] text-amber-600">
                <AlertCircle className="h-3 w-3" />
                approval needed
              </span>
            ) : (
              <span className="flex items-center gap-1 text-[10px] text-green-600">
                <ShieldCheck className="h-3 w-3" />
                no approval
              </span>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}

export function InterventionList({ rootCauses }: Props) {
  // Collect ranked interventions — prefer intervention_rankings if present (H4 fix)
  const seen = new Set<string>();
  const rankedItems: InterventionRanking[] = [];

  for (const rc of rootCauses) {
    const rankings = (rc as unknown as { intervention_rankings?: InterventionRanking[] })
      .intervention_rankings;
    if (rankings?.length) {
      for (const r of rankings) {
        if (!seen.has(r.id)) {
          seen.add(r.id);
          rankedItems.push(r);
        }
      }
    } else {
      // Fallback: build synthetic ranking from action strings
      for (const a of rc.recommended_actions ?? []) {
        if (!seen.has(a)) {
          seen.add(a);
          rankedItems.push({
            id: a,
            composite_score: 0.5,
            causal_evidence_weight: rc.evidence_score,
            impact_score: 0.5,
            feasibility_score: 0.7,
            lead_time_score: 0.5,
            approval_required: false,
            action_owner: "",
            estimated_impact_days: 7,
            rationale: "",
          });
        }
      }
    }
  }

  if (!rankedItems.length) return null;

  // Re-sort by composite score in case items from multiple root causes are mixed
  rankedItems.sort((a, b) => b.composite_score - a.composite_score);

  return (
    <div className="rounded-xl border border-gray-200 bg-white divide-y divide-gray-50 overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 bg-white">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold text-gray-700">Recommended Interventions</h3>
          <span className="text-[10px] text-gray-400 ml-auto">ranked by 4-signal score</span>
        </div>
        {/* Legend */}
        <div className="flex gap-3 mt-1.5">
          {[
            { label: "Causal", color: "bg-purple-400" },
            { label: "Impact", color: "bg-blue-400" },
            { label: "Feasibility", color: "bg-emerald-400" },
            { label: "Lead time", color: "bg-amber-400" },
          ].map(({ label, color }) => (
            <span key={label} className="flex items-center gap-1 text-[9px] text-gray-400">
              <span className={cn("h-2 w-2 rounded-full", color)} />
              {label}
            </span>
          ))}
        </div>
      </div>

      {/* Rows */}
      {rankedItems.slice(0, 6).map((r, i) => (
        <InterventionRow key={r.id} ranking={r} rank={i + 1} />
      ))}
    </div>
  );
}
