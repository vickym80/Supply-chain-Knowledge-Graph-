"use client";

import type { ResolvedContext } from "@/lib/types";
import { ConfidenceBadge } from "@/components/shared/ConfidenceBadge";
import { cn, kpiLabel } from "@/lib/utils";

interface Props {
  context: ResolvedContext;
}

export function ResolvedContextPanel({ context }: Props) {
  return (
    <div className="rounded-xl border border-gray-200 bg-white p-4 space-y-3">
      <div className="flex items-center justify-between">
        <h3 className="text-xs font-semibold uppercase tracking-wide text-gray-500">
          Resolved Context
        </h3>
        <ConfidenceBadge score={context.confidence} />
      </div>

      <div className="space-y-2 text-sm">
        <Row label="Intent" value={context.intent} chip chipColor="blue" />
        <Row label="KPI" value={kpiLabel(context.target_kpi)} chip chipColor="indigo" />
        {context.sku_id && <Row label="SKU" value={context.sku_id} chip chipColor="purple" />}
        {context.dc_id && <Row label="DC" value={context.dc_id} chip chipColor="cyan" />}
        <Row label="Window" value={context.time_window.replace(/_/g, " ")} />
      </div>
    </div>
  );
}

const CHIP_STYLES: Record<string, string> = {
  blue:   "bg-blue-50   text-blue-700   border-blue-200",
  indigo: "bg-indigo-50 text-indigo-700 border-indigo-200",
  purple: "bg-purple-50 text-purple-700 border-purple-200",
  cyan:   "bg-cyan-50   text-cyan-700   border-cyan-200",
};

function Row({
  label,
  value,
  chip,
  chipColor,
}: {
  label: string;
  value: string;
  chip?: boolean;
  chipColor?: string;
}) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="text-gray-500 text-xs shrink-0">{label}</span>
      {chip ? (
        <span
          className={cn(
            "rounded-full px-2.5 py-0.5 text-xs font-medium border",
            CHIP_STYLES[chipColor ?? "blue"] ?? CHIP_STYLES.blue,
          )}
        >
          {value}
        </span>
      ) : (
        <span className="text-gray-900 text-xs font-medium">{value}</span>
      )}
    </div>
  );
}
