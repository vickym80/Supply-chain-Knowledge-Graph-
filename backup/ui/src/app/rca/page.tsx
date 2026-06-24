"use client";

import { useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { useRCAQuery } from "@/lib/hooks/useRCAQuery";
import { getLLMHealth } from "@/lib/api-client";
import { QueryInput } from "@/components/rca/QueryInput";
import { ResolvedContextPanel } from "@/components/rca/ResolvedContext";
import { CausalPathList } from "@/components/rca/CausalPathList";
import { EvidencePanel } from "@/components/rca/EvidencePanel";
import { InterventionList } from "@/components/rca/InterventionList";
import { ExplanationStream } from "@/components/rca/ExplanationStream";
import { LifecyclePipeline } from "@/components/rca/LifecyclePipeline";
import { HopDepthCard } from "@/components/rca/HopDepthCard";
import { LoadingSkeleton } from "@/components/shared/LoadingSkeleton";

export default function RCAPage() {
  const { state, submit, reset } = useRCAQuery();
  const [selectedPathId, setSelectedPathId] = useState<string | undefined>();
  const [showHopDepth, setShowHopDepth] = useState(false);

  const { data: llmHealth } = useQuery({
    queryKey: ["llm-health"],
    queryFn: getLLMHealth,
    staleTime: 60_000,
  });

  const isLoading = state.phase === "loading";
  const hasResults = state.phase === "streaming" || state.phase === "done";
  const isStreaming = state.phase === "streaming";

  const stateData = hasResults
    ? (state as unknown as { data: import("@/lib/types").RCAResponse }).data
    : null;

  const lifecycle = stateData?.lifecycle;
  const pathDepthAnalyses = stateData?.path_depth_analyses;

  return (
    <div className="space-y-4">
      <QueryInput onSubmit={submit} isLoading={isLoading} />

      {state.phase === "error" && (
        <div className="rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-700">
          {state.message}{" "}
          <button onClick={reset} className="underline font-medium">Try again</button>
        </div>
      )}

      {isLoading && (
        <div className="grid grid-cols-3 gap-4">
          <LoadingSkeleton lines={8} className="col-span-1 rounded-xl border bg-white p-4" />
          <LoadingSkeleton lines={12} className="col-span-1 rounded-xl border bg-white p-4" />
          <LoadingSkeleton lines={10} className="col-span-1 rounded-xl border bg-white p-4" />
        </div>
      )}

      {hasResults && (
        <>
          {/* Summary badge */}
          <div className="rounded-lg bg-blue-600 px-4 py-3 text-sm text-white font-medium">
            {state.data.rca_summary}
          </div>

          {/* ── Lifecycle pipeline (full-width, always visible) ── */}
          {lifecycle && lifecycle.length > 0 && (
            <LifecyclePipeline lifecycle={lifecycle} isStreaming={isStreaming} />
          )}

          {/* 3-column layout */}
          <div className="grid grid-cols-3 gap-4 items-start">
            {/* Left: Resolved context + Evidence */}
            <div className="space-y-4">
              <ResolvedContextPanel context={state.data.resolved_context} />
              <EvidencePanel rootCauses={state.data.ranked_root_causes} />
            </div>

            {/* Center: Causal paths + Hop depth toggle */}
            <div className="space-y-3">
              <CausalPathList
                paths={state.data.candidate_paths}
                selectedPathId={selectedPathId}
                onSelect={setSelectedPathId}
              />

              {/* Hop depth toggle button */}
              {pathDepthAnalyses && pathDepthAnalyses.length > 0 && (
                <button
                  onClick={() => setShowHopDepth((v) => !v)}
                  className="w-full rounded-lg border border-dashed border-blue-300 bg-blue-50/40 py-2 text-xs font-medium text-blue-600 hover:bg-blue-50 transition-colors"
                >
                  {showHopDepth ? "Hide" : "Show"} hop depth analysis
                </button>
              )}
            </div>

            {/* Right: LLM explanation + Interventions */}
            <div className="space-y-4">
              <ExplanationStream
                explanation={state.explanation}
                isStreaming={isStreaming}
                provider={llmHealth?.provider}
              />
              <InterventionList rootCauses={state.data.ranked_root_causes} />
            </div>
          </div>

          {/* ── Hop depth analysis (full-width, revealed on toggle) ── */}
          {showHopDepth && pathDepthAnalyses && pathDepthAnalyses.length > 0 && (
            <HopDepthCard analyses={pathDepthAnalyses} />
          )}
        </>
      )}
    </div>
  );
}
