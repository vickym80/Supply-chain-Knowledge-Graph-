"use client";

import { useQuery } from "@tanstack/react-query";
import { getLLMHealth } from "@/lib/api-client";
import { cn } from "@/lib/utils";
import { CheckCircle, XCircle, Loader2 } from "lucide-react";

interface Props {
  selected: "openai" | "claude";
  onChange: (provider: "openai" | "claude") => void;
}

export function LLMProviderToggle({ selected, onChange }: Props) {
  const { data: health, isLoading, refetch } = useQuery({
    queryKey: ["llm-health"],
    queryFn: getLLMHealth,
    staleTime: 30_000,
    retry: false,
  });

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 space-y-4">
      <div className="flex items-center justify-between">
        <h3 className="text-sm font-semibold text-gray-900">LLM Provider</h3>
        {isLoading ? (
          <Loader2 className="h-4 w-4 animate-spin text-gray-400" />
        ) : health?.status === "ok" ? (
          <div className="flex items-center gap-1.5 text-xs text-green-700">
            <CheckCircle className="h-3.5 w-3.5" /> Connected
          </div>
        ) : (
          <div className="flex items-center gap-1.5 text-xs text-red-600">
            <XCircle className="h-3.5 w-3.5" /> Connection failed
          </div>
        )}
      </div>

      <div className="grid grid-cols-2 gap-3">
        {(["openai", "claude"] as const).map((provider) => (
          <button
            key={provider}
            onClick={() => { onChange(provider); refetch(); }}
            className={cn(
              "rounded-lg border-2 p-4 text-left transition-all",
              selected === provider
                ? "border-blue-500 bg-blue-50"
                : "border-gray-200 bg-white hover:border-gray-300",
            )}
          >
            <p className={cn(
              "font-semibold text-sm",
              selected === provider ? "text-blue-700" : "text-gray-800",
            )}>
              {provider === "openai" ? "OpenAI" : "Anthropic Claude"}
            </p>
            <p className="text-xs text-gray-500 mt-1">
              {provider === "openai"
                ? "gpt-4o · function calling"
                : "claude-sonnet-4-6 · tool use"}
            </p>
          </button>
        ))}
      </div>

      {health && (
        <div className="rounded-lg bg-gray-50 px-3 py-2 text-xs text-gray-600 flex items-center gap-2">
          <span>Active model:</span>
          <span className="font-medium text-gray-900">{health.model}</span>
          {health.latency_ms > 0 && (
            <span className="ml-auto text-gray-400">{health.latency_ms}ms</span>
          )}
        </div>
      )}
    </div>
  );
}
