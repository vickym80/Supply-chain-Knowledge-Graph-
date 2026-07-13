import { ProjectionBadge } from "@/components/shared/ProjectionBadge";
import type { PredictiveRCAResponse } from "@/lib/types";

interface Props {
  data: PredictiveRCAResponse;
}

export function PredictiveRiskPanel({ data }: Props) {
  const { resolved_context, predicted_risk_drivers, disclaimer, target_kpi } = data;

  if (!predicted_risk_drivers.length) return null;

  return (
    <div className="space-y-4">
      <div className="rounded-lg bg-violet-600 px-4 py-3 text-sm text-white font-medium">
        Projected {target_kpi.replace(/_/g, " ")} risk for {resolved_context.sku_id ?? "any SKU"} at{" "}
        {resolved_context.dc_id ?? "any DC"}, {resolved_context.horizon_days} days out
        {resolved_context.as_of_date && resolved_context.target_date
          ? ` (${resolved_context.as_of_date} → ${resolved_context.target_date})`
          : ""}
      </div>

      <div className="rounded-xl border border-dashed border-violet-200 bg-violet-50/40 p-3 text-xs text-violet-700">
        {disclaimer}
      </div>

      <div className="rounded-xl border border-gray-200 bg-white divide-y divide-gray-50">
        <div className="px-4 py-3">
          <h3 className="text-sm font-semibold text-gray-700">
            Predicted Risk Drivers ({predicted_risk_drivers.length})
          </h3>
        </div>
        {predicted_risk_drivers.map((driver) => (
          <div key={driver.driver_id} className="px-4 py-3 space-y-2">
            <div className="flex items-center justify-between gap-2">
              <span className="text-sm font-medium text-gray-800">
                {driver.driver_id.replace(/_/g, " ")}
              </span>
              <ProjectionBadge />
            </div>

            <p className="text-xs text-gray-500">{driver.causal_path.replace(/_/g, " ")}</p>

            <p className="text-xs text-gray-600">
              {driver.metric.replace(/_/g, " ")}: {driver.baseline_value} &rarr; {driver.projected_value}{" "}
              ({driver.projected_driver_delta_pct > 0 ? "+" : ""}
              {driver.projected_driver_delta_pct}%)
            </p>

            {driver.insufficient_ate_coverage ? (
              <p className="text-xs italic text-amber-600">
                Insufficient causal-confidence data along this path to project an impact on{" "}
                {target_kpi.replace(/_/g, " ")} — one or more hops lack an estimated effect size.
              </p>
            ) : (
              <p className="text-sm font-semibold text-gray-800">
                Projected impact on {target_kpi.replace(/_/g, " ")}:{" "}
                {driver.projected_kpi_delta !== null && driver.projected_kpi_delta > 0 ? "+" : ""}
                {driver.projected_kpi_delta}
              </p>
            )}

            <details className="text-xs text-gray-400">
              <summary className="cursor-pointer select-none">Hop-by-hop ATE chain</summary>
              <ul className="mt-1 space-y-0.5">
                {driver.hop_ate_chain.map((hop, i) => (
                  <li key={i}>
                    {hop.source.replace(/_/g, " ")} &rarr; {hop.target.replace(/_/g, " ")}:{" "}
                    {hop.ate_available ? hop.ate_estimate : "no ATE on record"}
                  </li>
                ))}
              </ul>
            </details>
          </div>
        ))}
      </div>
    </div>
  );
}
