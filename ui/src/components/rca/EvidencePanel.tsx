import type { RootCause } from "@/lib/types";
import { ConfidenceBadge } from "@/components/shared/ConfidenceBadge";
import { TrendingDown, TrendingUp } from "lucide-react";

interface Props {
  rootCauses: RootCause[];
}

export function EvidencePanel({ rootCauses }: Props) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white divide-y divide-gray-50">
      <div className="px-4 py-3">
        <h3 className="text-sm font-semibold text-gray-700">Root Cause Evidence</h3>
      </div>
      {rootCauses.slice(0, 5).map((rc, i) => (
        <div key={`${rc.root_cause}-${i}`} className="px-4 py-3 space-y-2">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-gray-900">
              {rc.root_cause.replace(/_/g, " ")}
            </p>
            <ConfidenceBadge score={rc.evidence_score} />
          </div>

          {rc.causal_effect && (
            <div className="flex gap-3 text-xs">
              <div className="rounded bg-indigo-50 px-2 py-1">
                <span className="text-indigo-500 font-medium">ATE</span>{" "}
                <span className="text-indigo-800 font-bold tabular-nums">
                  {rc.causal_effect.estimate.toFixed(3)}
                </span>
              </div>
              <div className="rounded bg-gray-50 px-2 py-1 text-gray-500">
                CI [{rc.causal_effect.confidence_interval[0].toFixed(3)},{" "}
                {rc.causal_effect.confidence_interval[1].toFixed(3)}]
              </div>
              <div
                className={`rounded px-2 py-1 text-xs font-medium ${
                  rc.causal_effect.p_value < 0.05
                    ? "bg-green-50 text-green-700"
                    : "bg-yellow-50 text-yellow-700"
                }`}
              >
                p={rc.causal_effect.p_value.toFixed(3)}
              </div>
            </div>
          )}

          {/* Evidence bars */}
          <div className="space-y-1">
            {rc.metric_evidence.slice(0, 3).map((ev) => (
              <div key={ev.metric} className="flex items-center gap-2 text-xs">
                <span className="w-28 truncate text-gray-500">{ev.metric.replace(/_/g, " ")}</span>
                <div className="flex-1 h-1.5 bg-gray-100 rounded-full">
                  <div
                    className={`h-1.5 rounded-full ${ev.change > 0 ? "bg-red-400" : "bg-green-400"}`}
                    style={{
                      width: `${Math.min(100, Math.abs(ev.change / (Math.abs(ev.baseline) + 1e-6)) * 100)}%`,
                    }}
                  />
                </div>
                {ev.change > 0 ? (
                  <TrendingUp className="h-3 w-3 text-red-500" />
                ) : (
                  <TrendingDown className="h-3 w-3 text-green-500" />
                )}
                <span className={ev.change > 0 ? "text-red-600" : "text-green-600"}>
                  {ev.change > 0 ? "+" : ""}{ev.change.toFixed(2)}
                </span>
              </div>
            ))}
          </div>
        </div>
      ))}
    </div>
  );
}
