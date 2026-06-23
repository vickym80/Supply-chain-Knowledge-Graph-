"use client";

import { useState } from "react";
import { AlertTriangle, X, ArrowRight } from "lucide-react";
import { cn } from "@/lib/utils";
import type { Anomaly } from "@/lib/types";
import Link from "next/link";

interface Props {
  anomalies: Anomaly[];
}

const SEVERITY_STYLES = {
  high:   "bg-red-50 border-red-200 text-red-800",
  medium: "bg-yellow-50 border-yellow-200 text-yellow-800",
  low:    "bg-blue-50 border-blue-200 text-blue-800",
};

export function AlertBanner({ anomalies }: Props) {
  const [dismissed, setDismissed] = useState<Set<number>>(new Set());
  const visible = anomalies.filter((_, i) => !dismissed.has(i));
  if (!visible.length) return null;

  return (
    <div className="space-y-2">
      {visible.map((anomaly, idx) => (
        <div
          key={idx}
          className={cn(
            "flex items-center gap-3 rounded-lg border px-4 py-3 text-sm",
            SEVERITY_STYLES[anomaly.severity],
          )}
        >
          <AlertTriangle className="h-4 w-4 shrink-0" />
          <p className="flex-1">{anomaly.message}</p>
          <Link
            href={`/rca?sku=${anomaly.sku_id}&dc=${anomaly.dc_id}&kpi=${anomaly.kpi_id}`}
            className="flex items-center gap-1 font-medium underline-offset-2 hover:underline"
          >
            Investigate <ArrowRight className="h-3 w-3" />
          </Link>
          <button
            onClick={() => setDismissed((prev) => new Set([...prev, idx]))}
            className="ml-2 rounded p-0.5 hover:bg-black/10"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      ))}
    </div>
  );
}
