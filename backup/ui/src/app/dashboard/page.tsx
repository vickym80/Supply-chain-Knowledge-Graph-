"use client";

import { useQuery } from "@tanstack/react-query";
import { getDashboard } from "@/lib/api-client";
import { KPICard } from "@/components/dashboard/KPICard";
import { AlertBanner } from "@/components/dashboard/AlertBanner";
import { StockoutTrendChart } from "@/components/dashboard/StockoutTrendChart";
import { CardSkeleton, LoadingSkeleton } from "@/components/shared/LoadingSkeleton";
import Link from "next/link";

export default function DashboardPage() {
  const { data, isLoading, isError } = useQuery({
    queryKey: ["dashboard"],
    queryFn: getDashboard,
    refetchInterval: 60_000,
  });

  if (isLoading) {
    return (
      <div className="space-y-6">
        <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
          {[1, 2, 3, 4].map((i) => <CardSkeleton key={i} />)}
        </div>
        <LoadingSkeleton lines={6} className="rounded-xl border bg-white p-5" />
      </div>
    );
  }

  if (isError || !data) {
    return (
      <div className="rounded-xl border border-red-200 bg-red-50 p-6 text-red-700">
        Failed to load dashboard. Check that the API is running on port 9050.
      </div>
    );
  }

  const stockout = data.kpis.find((k) => k.kpi_id === "stockout_rate");
  const fillRate = data.kpis.find((k) => k.kpi_id === "fill_rate");

  return (
    <div className="space-y-6">
      {/* Anomaly alerts */}
      {data.anomalies.length > 0 && <AlertBanner anomalies={data.anomalies} />}

      {/* KPI grid */}
      <div className="grid grid-cols-2 gap-4 lg:grid-cols-4">
        {data.kpis.map((kpi) => (
          <KPICard key={kpi.kpi_id} kpi={kpi} />
        ))}
      </div>

      {/* Trend chart */}
      <StockoutTrendChart stockout={stockout} fillRate={fillRate} />

      {/* Recent RCA runs */}
      {data.recent_rca_runs.length > 0 && (
        <div className="rounded-xl border border-gray-200 bg-white">
          <div className="border-b border-gray-100 px-5 py-4">
            <h2 className="text-sm font-semibold text-gray-700">Recent RCA Runs</h2>
          </div>
          <div className="divide-y divide-gray-50">
            {data.recent_rca_runs.map((run, i) => (
              <div key={i} className="flex items-center gap-4 px-5 py-3 text-sm">
                <div className="flex-1 min-w-0">
                  <p className="truncate font-medium text-gray-900">{run.query}</p>
                  <p className="text-xs text-gray-500 mt-0.5">
                    Top cause: <span className="font-medium">{run.top_root_cause}</span>
                  </p>
                </div>
                <span className="text-xs text-gray-400 whitespace-nowrap">{run.run_at}</span>
                <span
                  className={`rounded-full px-2 py-0.5 text-xs font-medium ${
                    run.status === "complete"
                      ? "bg-green-100 text-green-700"
                      : run.status === "running"
                        ? "bg-blue-100 text-blue-700"
                        : "bg-red-100 text-red-700"
                  }`}
                >
                  {run.status}
                </span>
                <Link
                  href="/rca"
                  className="text-xs text-blue-600 hover:underline whitespace-nowrap"
                >
                  Re-run →
                </Link>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
