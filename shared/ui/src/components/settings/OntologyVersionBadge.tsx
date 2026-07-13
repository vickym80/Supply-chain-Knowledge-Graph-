"use client";

import { useQuery } from "@tanstack/react-query";
import { getOntologyInfo } from "@/lib/api-client";
import { GitBranch, Database, Network } from "lucide-react";

export function OntologyVersionBadge() {
  const { data } = useQuery({
    queryKey: ["ontology-info"],
    queryFn: getOntologyInfo,
    staleTime: 5 * 60_000,
    retry: false,
  });

  return (
    <div className="rounded-xl border border-gray-200 bg-white p-5 space-y-3">
      <h3 className="text-sm font-semibold text-gray-900">Ontology</h3>
      {data ? (
        <div className="grid grid-cols-3 gap-3">
          <StatCard icon={GitBranch} label="Version" value={`v${data.version}`} />
          <StatCard icon={Database} label="Nodes" value={String(data.node_count)} />
          <StatCard icon={Network} label="Edges" value={String(data.edge_count)} />
        </div>
      ) : (
        <div className="text-xs text-gray-400">Loading ontology info…</div>
      )}
      {data && (
        <p className="text-xs text-gray-400">Last updated: {data.last_updated}</p>
      )}
    </div>
  );
}

function StatCard({
  icon: Icon,
  label,
  value,
}: {
  icon: React.ComponentType<{ className?: string }>;
  label: string;
  value: string;
}) {
  return (
    <div className="rounded-lg bg-gray-50 p-3 text-center">
      <Icon className="h-4 w-4 text-gray-400 mx-auto mb-1" />
      <p className="text-lg font-bold text-gray-900">{value}</p>
      <p className="text-xs text-gray-500">{label}</p>
    </div>
  );
}
