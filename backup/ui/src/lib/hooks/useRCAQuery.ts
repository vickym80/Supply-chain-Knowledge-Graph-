import { useState, useCallback } from "react";
import { runRCA, streamExplanation } from "../api-client";
import type { RCAResponse } from "../types";

export type RCAState =
  | { phase: "idle" }
  | { phase: "loading" }
  | { phase: "streaming"; data: RCAResponse; explanation: string }
  | { phase: "done"; data: RCAResponse; explanation: string }
  | { phase: "error"; message: string };

export function useRCAQuery() {
  const [state, setState] = useState<RCAState>({ phase: "idle" });

  const submit = useCallback(async (query: string) => {
    setState({ phase: "loading" });
    try {
      const data = await runRCA(query);
      setState({ phase: "streaming", data, explanation: "" });

      streamExplanation(
        data,
        (token) =>
          setState((prev) =>
            prev.phase === "streaming"
              ? { ...prev, explanation: prev.explanation + token }
              : prev,
          ),
        () =>
          setState((prev) =>
            prev.phase === "streaming"
              ? { phase: "done", data: prev.data, explanation: prev.explanation }
              : prev,
          ),
        (err) => setState({ phase: "error", message: err.message }),
      );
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
