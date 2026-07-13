import { useState, useCallback } from "react";
import { runPredictiveRCA } from "../api-client";
import type { PredictiveRCAResponse } from "../types";

// Deliberately a separate hook from useRCAQuery — no SSE explanation stage
// (v1 is data-only), and no shared state, so a slow/failing predictive call
// can never affect the existing diagnose flow's phase.
export type PredictiveRCAState =
  | { phase: "idle" }
  | { phase: "loading" }
  | { phase: "done"; data: PredictiveRCAResponse }
  | { phase: "error"; message: string };

export function usePredictiveRCAQuery() {
  const [state, setState] = useState<PredictiveRCAState>({ phase: "idle" });

  const submit = useCallback(async (query: string) => {
    setState({ phase: "loading" });
    try {
      const data = await runPredictiveRCA(query);
      setState({ phase: "done", data });
    } catch (err) {
      setState({
        phase: "error",
        message: err instanceof Error ? err.message : "Unknown error",
      });
    }
  }, []);

  const reset = useCallback(() => setState({ phase: "idle" }), []);

  return { state, submit, reset };
}
