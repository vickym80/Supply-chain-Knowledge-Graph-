"use client";

import { CheckCircle2, Circle, Loader2, Zap } from "lucide-react";
import { cn } from "@/lib/utils";

export interface LifecycleStage {
  stage: string;
  method: string;
  duration_ms: number;
  streaming?: boolean;
  paths_found?: number;
  top_score?: number;
  root_causes_identified?: number;
  confidence?: number;
  entities?: { kpi?: string; sku_id?: string; dc_id?: string };
}

interface Props {
  lifecycle: LifecycleStage[];
  isStreaming?: boolean;
}

const STAGE_META: Record<
  string,
  { label: string; detail: (s: LifecycleStage) => string; color: string }
> = {
  entity_resolution: {
    label: "Entity Resolution",
    detail: (s) => {
      const e = s.entities;
      const parts = [e?.kpi, e?.sku_id, e?.dc_id].filter(Boolean);
      return parts.length ? parts.join(" · ") : "no entities";
    },
    color: "text-purple-600",
  },
  path_retrieval_and_scoring: {
    label: "Path Retrieval + Scoring",
    detail: (s) =>
      `${s.paths_found ?? 0} paths · top score ${((s.top_score ?? 0) * 100).toFixed(0)}%`,
    color: "text-blue-600",
  },
  causal_estimation: {
    label: "Causal Estimation",
    detail: (s) => `${s.root_causes_identified ?? 0} root causes · DoWhy backdoor`,
    color: "text-amber-600",
  },
  recommendation_ranking: {
    label: "Intervention Ranking",
    detail: () => "4-signal composite ranker",
    color: "text-emerald-600",
  },
  llm_explanation: {
    label: "LLM Explanation",
    detail: () => "GPT-4o-mini · streaming",
    color: "text-sky-600",
  },
};

function latencyBadge(ms: number, streaming?: boolean) {
  if (streaming) return null;
  const color = ms < 50 ? "text-green-600" : ms < 300 ? "text-amber-600" : "text-red-500";
  return (
    <span className={cn("text-[10px] tabular-nums font-mono", color)}>
      {ms}ms
    </span>
  );
}

export function LifecyclePipeline({ lifecycle, isStreaming }: Props) {
  if (!lifecycle.length) return null;

  const lastIdx = lifecycle.length - 1;

  return (
    <div className="rounded-xl border border-gray-200 bg-white overflow-hidden">
      {/* Header */}
      <div className="flex items-center gap-2 border-b border-gray-100 px-4 py-2.5">
        <Zap className="h-3.5 w-3.5 text-blue-500" />
        <span className="text-xs font-semibold text-gray-700">
          RCA Pipeline Lifecycle
        </span>
        <span className="ml-auto text-[10px] text-gray-400">
          Total:{" "}
          {lifecycle.reduce((s, l) => s + (l.streaming ? 0 : l.duration_ms), 0)}ms
          {isStreaming ? " + streaming" : ""}
        </span>
      </div>

      {/* Steps */}
      <div className="px-4 py-3">
        <ol className="relative">
          {lifecycle.map((stage, i) => {
            const meta = STAGE_META[stage.stage];
            if (!meta) return null;
            const isLast = i === lastIdx;
            const isStreamingStep = stage.streaming;
            const isDone = !isStreamingStep || !isStreaming;

            return (
              <li key={stage.stage} className="relative flex gap-3 pb-4 last:pb-0">
                {/* Connector line */}
                {!isLast && (
                  <div className="absolute left-[7px] top-5 bottom-0 w-px bg-gray-200" />
                )}

                {/* Status icon */}
                <div className="relative z-10 mt-0.5 shrink-0">
                  {isStreamingStep && isStreaming ? (
                    <Loader2 className="h-4 w-4 animate-spin text-sky-500" />
                  ) : isDone ? (
                    <CheckCircle2 className={cn("h-4 w-4", meta.color)} />
                  ) : (
                    <Circle className="h-4 w-4 text-gray-300" />
                  )}
                </div>

                {/* Content */}
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 flex-wrap">
                    <span className="text-[11px] font-semibold text-gray-800">
                      {meta.label}
                    </span>
                    {latencyBadge(stage.duration_ms, stage.streaming)}
                    {isStreamingStep && isStreaming && (
                      <span className="text-[10px] text-sky-500 font-medium">
                        streaming…
                      </span>
                    )}
                  </div>
                  <p className="text-[10px] text-gray-500 mt-0.5 truncate">
                    <span className="font-mono text-gray-400">{stage.method}</span>
                    {meta.detail(stage) && (
                      <>
                        {" · "}
                        <span className={cn("font-medium", meta.color)}>
                          {meta.detail(stage)}
                        </span>
                      </>
                    )}
                  </p>
                </div>
              </li>
            );
          })}
        </ol>
      </div>
    </div>
  );
}
