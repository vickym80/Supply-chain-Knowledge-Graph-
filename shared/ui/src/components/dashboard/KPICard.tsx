"use client";

import { cn, formatNumber, formatDelta, kpiLabel } from "@/lib/utils";
import type { KPISummary } from "@/lib/types";
import { TrendingUp, TrendingDown, Minus } from "lucide-react";
import { ResponsiveContainer, LineChart, Line } from "recharts";

interface Props {
  kpi: KPISummary;
}

const STATUS_STYLES = {
  good:    "border-green-200 bg-green-50",
  warning: "border-yellow-200 bg-yellow-50",
  danger:  "border-red-200 bg-red-50",
};

const VALUE_STYLES = {
  good:    "text-green-700",
  warning: "text-yellow-700",
  danger:  "text-red-700",
};

export function KPICard({ kpi }: Props) {
  const improving =
    kpi.direction === "higher_is_better" ? kpi.delta > 0 : kpi.delta < 0;
  const neutral = kpi.delta === 0;

  const TrendIcon = neutral ? Minus : improving ? TrendingUp : TrendingDown;
  const trendColor = neutral
    ? "text-gray-400"
    : improving
      ? "text-green-600"
      : "text-red-600";

  return (
    <div
      className={cn(
        "rounded-xl border p-5 flex flex-col gap-3",
        STATUS_STYLES[kpi.status],
      )}
    >
      <div className="flex items-start justify-between">
        <p className="text-xs font-medium text-gray-500 uppercase tracking-wide">
          {kpiLabel(kpi.kpi_id)}
        </p>
        <TrendIcon className={cn("h-4 w-4", trendColor)} />
      </div>

      <div>
        <p className={cn("text-3xl font-bold tabular-nums", VALUE_STYLES[kpi.status])}>
          {kpi.unit === "%" ? `${(kpi.current_value * 100).toFixed(1)}%` : formatNumber(kpi.current_value)}
        </p>
        <p className={cn("mt-0.5 text-xs font-medium", trendColor)}>
          {formatDelta(kpi.delta, kpi.delta_pct)} vs prior period
        </p>
      </div>

      {kpi.trend.length > 1 && (
        <div className="h-12">
          <ResponsiveContainer width="100%" height="100%">
            <LineChart data={kpi.trend}>
              <Line
                type="monotone"
                dataKey="value"
                stroke={kpi.status === "good" ? "#16a34a" : kpi.status === "warning" ? "#d97706" : "#dc2626"}
                strokeWidth={1.5}
                dot={false}
              />
            </LineChart>
          </ResponsiveContainer>
        </div>
      )}
    </div>
  );
}
