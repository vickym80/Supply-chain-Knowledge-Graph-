"use client";

import { useState } from "react";
import { Search, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";

const EXAMPLES = [
  "Why did stockout rate increase for SKU_1001 in DC_EAST over the last 7 days?",
  "What is causing low fill rate for our beverage category in Q4?",
  "Why is OTIF declining for supplier SKU_2045 over the last 30 days?",
  "What drove inventory cover below 3 days for DC_WEST last week?",
];

interface Props {
  onSubmit: (query: string) => void;
  isLoading: boolean;
}

export function QueryInput({ onSubmit, isLoading }: Props) {
  const [query, setQuery] = useState("");

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    if (query.trim()) onSubmit(query.trim());
  }

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5">
      <form onSubmit={handleSubmit} className="space-y-4">
        <div className="relative">
          <Search className="absolute left-3 top-3.5 h-4 w-4 text-gray-400" />
          <textarea
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Describe the supply chain issue you want to investigate..."
            rows={3}
            className="w-full resize-none rounded-lg border border-gray-200 bg-gray-50 pl-10 pr-4 py-3 text-sm text-gray-900 placeholder:text-gray-400 focus:border-blue-500 focus:bg-white focus:outline-none focus:ring-1 focus:ring-blue-500"
            onKeyDown={(e) => {
              if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) handleSubmit(e as unknown as React.FormEvent);
            }}
          />
        </div>
        <div className="flex items-center justify-between">
          <div className="flex flex-wrap gap-2">
            {EXAMPLES.slice(0, 2).map((ex, i) => (
              <button
                key={i}
                type="button"
                onClick={() => setQuery(ex)}
                className="rounded-full border border-gray-200 bg-gray-50 px-3 py-1 text-xs text-gray-600 hover:border-blue-300 hover:bg-blue-50 hover:text-blue-700 transition-colors"
              >
                {ex.length > 50 ? ex.slice(0, 50) + "…" : ex}
              </button>
            ))}
          </div>
          <button
            type="submit"
            disabled={!query.trim() || isLoading}
            className={cn(
              "flex items-center gap-2 rounded-lg px-5 py-2.5 text-sm font-semibold text-white transition-colors",
              query.trim() && !isLoading
                ? "bg-blue-600 hover:bg-blue-700"
                : "bg-gray-300 cursor-not-allowed",
            )}
          >
            {isLoading ? (
              <>
                <span className="h-3 w-3 rounded-full border-2 border-white border-t-transparent animate-spin" />
                Analyzing…
              </>
            ) : (
              <>Analyze <ChevronRight className="h-4 w-4" /></>
            )}
          </button>
        </div>
      </form>
    </div>
  );
}
