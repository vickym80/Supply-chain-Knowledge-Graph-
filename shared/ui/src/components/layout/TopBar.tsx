"use client";

import { usePathname } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import { getLLMHealth } from "@/lib/api-client";
import { cn } from "@/lib/utils";

const BREADCRUMBS: Record<string, string> = {
  "/dashboard": "Dashboard",
  "/rca":       "RCA Workspace",
  "/graph":     "Ontology Graph Explorer",
  "/settings":  "Settings",
};

export function TopBar() {
  const pathname = usePathname();
  const page = BREADCRUMBS[pathname] ?? "Supply Chain GraphRAG";

  const { data: health } = useQuery({
    queryKey: ["llm-health"],
    queryFn: getLLMHealth,
    staleTime: 60_000,
    retry: false,
  });

  return (
    <header className="flex h-14 items-center justify-between border-b border-gray-200 bg-white px-6">
      <h1 className="text-sm font-semibold text-gray-900">{page}</h1>
      <div className="flex items-center gap-4">
        {health && (
          <div className="flex items-center gap-1.5 rounded-full bg-gray-50 px-3 py-1 text-xs font-medium text-gray-600 border border-gray-200">
            <span
              className={cn(
                "h-2 w-2 rounded-full",
                health.status === "ok" ? "bg-green-500" : "bg-red-500",
              )}
            />
            {health.provider === "openai" ? "OpenAI" : "Claude"} · {health.model}
          </div>
        )}
        <div className="h-8 w-8 rounded-full bg-blue-600 flex items-center justify-center text-xs font-bold text-white">
          SC
        </div>
      </div>
    </header>
  );
}
