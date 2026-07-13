import { clsx, type ClassValue } from "clsx";
import { twMerge } from "tailwind-merge";

export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs));
}

export function formatPct(value: number, decimals = 1): string {
  return `${(value * 100).toFixed(decimals)}%`;
}

export function formatDelta(delta: number, pct: number): string {
  const sign = delta >= 0 ? "+" : "";
  return `${sign}${(pct * 100).toFixed(1)}%`;
}

export function formatNumber(n: number, decimals = 2): string {
  return n.toLocaleString("en-US", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  });
}

export function kpiLabel(id: string): string {
  const labels: Record<string, string> = {
    stockout_rate:       "Stockout Rate",
    fill_rate:           "Fill Rate",
    otif:                "OTIF",
    otifd:               "OTIF-D",
    days_of_supply:      "Days of Supply",
    perfect_order_rate:  "Perfect Order Rate",
    supplier_otd:        "Supplier OTD",
    inventory_cover_days:"Inventory Cover",
  };
  return labels[id] ?? id.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
