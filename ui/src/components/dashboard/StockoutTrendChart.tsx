"use client";

import {
  ResponsiveContainer,
  ComposedChart,
  Line,
  XAxis,
  YAxis,
  CartesianGrid,
  Tooltip,
  Legend,
  Brush,
} from "recharts";
import type { KPISummary } from "@/lib/types";

interface Props {
  stockout?: KPISummary;
  fillRate?: KPISummary;
}

function toChartData(a?: KPISummary, b?: KPISummary) {
  const dates = new Set([
    ...(a?.trend.map((t) => t.date) ?? []),
    ...(b?.trend.map((t) => t.date) ?? []),
  ]);
  return Array.from(dates)
    .sort()
    .map((date) => ({
      date,
      stockout_rate: a?.trend.find((t) => t.date === date)?.value,
      fill_rate:     b?.trend.find((t) => t.date === date)?.value,
    }));
}

export function StockoutTrendChart({ stockout, fillRate }: Props) {
  const data = toChartData(stockout, fillRate);
  if (!data.length) return null;

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5">
      <h2 className="mb-4 text-sm font-semibold text-gray-700">
        Stockout Rate vs Fill Rate — 30d Trend
      </h2>
      <ResponsiveContainer width="100%" height={260}>
        <ComposedChart data={data}>
          <CartesianGrid strokeDasharray="3 3" stroke="#f0f0f0" />
          <XAxis
            dataKey="date"
            tick={{ fontSize: 11 }}
            tickFormatter={(v: string) => v.slice(5)}
          />
          <YAxis
            yAxisId="left"
            tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`}
            tick={{ fontSize: 11 }}
            domain={[0, 0.3]}
          />
          <YAxis
            yAxisId="right"
            orientation="right"
            tickFormatter={(v: number) => `${(v * 100).toFixed(0)}%`}
            tick={{ fontSize: 11 }}
            domain={[0.7, 1]}
          />
          <Tooltip
            formatter={(value: number, name: string) => [
              `${(value * 100).toFixed(1)}%`,
              name === "stockout_rate" ? "Stockout Rate" : "Fill Rate",
            ]}
          />
          <Legend
            formatter={(value) =>
              value === "stockout_rate" ? "Stockout Rate" : "Fill Rate"
            }
          />
          <Line
            yAxisId="left"
            type="monotone"
            dataKey="stockout_rate"
            stroke="#dc2626"
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 4 }}
          />
          <Line
            yAxisId="right"
            type="monotone"
            dataKey="fill_rate"
            stroke="#16a34a"
            strokeWidth={2}
            dot={false}
            activeDot={{ r: 4 }}
          />
          <Brush dataKey="date" height={20} stroke="#d1d5db" travellerWidth={6} />
        </ComposedChart>
      </ResponsiveContainer>
    </div>
  );
}
