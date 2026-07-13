/**
 * Typed fetch wrapper for all FastAPI /v1/ endpoints.
 * Requests go through the Next.js rewrite → FastAPI (avoids browser CORS).
 */

import type {
  DashboardResponse,
  DriverEvidenceRecord,
  EvidenceSummary,
  GraphResponse,
  LLMHealthResponse,
  OntologyInfo,
  PredictiveRCAResponse,
  RCAResponse,
} from "./types";

const BASE = "/api/v1";

async function apiFetch<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json", ...init?.headers },
    ...init,
  });
  if (!res.ok) {
    const text = await res.text().catch(() => res.statusText);
    throw new Error(`API ${res.status}: ${text}`);
  }
  return res.json() as Promise<T>;
}

// ── Dashboard ─────────────────────────────────────────────────────────────────

export const getDashboard = (): Promise<DashboardResponse> =>
  apiFetch("/dashboard/kpi-summary");

// ── RCA ───────────────────────────────────────────────────────────────────────

export const runRCA = (query: string): Promise<RCAResponse> =>
  apiFetch("/rca/query", {
    method: "POST",
    body: JSON.stringify({ query }),
  });

export function streamExplanation(
  rcaResponse: RCAResponse,
  onToken: (token: string) => void,
  onDone: () => void,
  onError: (err: Error) => void,
): () => void {
  const controller = new AbortController();
  fetch(`${BASE}/rca/explain/stream`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(rcaResponse),
    signal: controller.signal,
  })
    .then(async (res) => {
      if (!res.ok || !res.body) throw new Error(`Stream error: ${res.status}`);
      const reader = res.body.getReader();
      const decoder = new TextDecoder();
      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        const chunk = decoder.decode(value, { stream: true });
        // SSE format: "data: <token>\n\n"
        for (const line of chunk.split("\n")) {
          if (line.startsWith("data: ")) {
            const token = line.slice(6);
            if (token !== "[DONE]") onToken(token);
          }
        }
      }
      onDone();
    })
    .catch((err: Error) => {
      if (err.name !== "AbortError") onError(err);
    });

  return () => controller.abort();
}

export const runPredictiveRCA = (query: string): Promise<PredictiveRCAResponse> =>
  apiFetch("/rca/predict", {
    method: "POST",
    body: JSON.stringify({ query }),
  });

// ── Graph ─────────────────────────────────────────────────────────────────────

export const getGraph = (): Promise<GraphResponse> =>
  Promise.all([
    apiFetch<GraphResponse["nodes"]>("/graph/nodes"),
    apiFetch<GraphResponse["edges"]>("/graph/edges"),
  ]).then(([nodes, edges]) => ({ nodes, edges }));

export const getEvidenceSummary = (): Promise<EvidenceSummary> =>
  apiFetch("/graph/evidence-summary");

export const getDriverEvidence = (nodeId: string): Promise<DriverEvidenceRecord[]> =>
  apiFetch(`/graph/evidence/${encodeURIComponent(nodeId)}`);

// ── Settings ──────────────────────────────────────────────────────────────────

export const getLLMHealth = (): Promise<LLMHealthResponse> =>
  apiFetch("/settings/llm-health");

export const getOntologyInfo = (): Promise<OntologyInfo> =>
  apiFetch("/settings/ontology-info");
