"use client";

import { useState } from "react";
import { LLMProviderToggle } from "@/components/settings/LLMProviderToggle";
import { OntologyVersionBadge } from "@/components/settings/OntologyVersionBadge";
import { Eye, EyeOff, CheckCircle } from "lucide-react";
import { toast } from "sonner";

export default function SettingsPage() {
  const [provider, setProvider] = useState<"openai" | "claude">("openai");
  const [openaiKey, setOpenaiKey] = useState("");
  const [claudeKey, setClaudeKey] = useState("");
  const [showKeys, setShowKeys] = useState(false);

  async function testConnection() {
    try {
      const res = await fetch("/api/v1/settings/llm-health");
      const data = await res.json();
      if (data.status === "ok") {
        toast.success(`Connected to ${data.model} (${data.latency_ms}ms)`);
      } else {
        toast.error(`Connection failed: ${data.error ?? "unknown error"}`);
      }
    } catch {
      toast.error("Could not reach API — is the FastAPI server running?");
    }
  }

  return (
    <div className="max-w-2xl space-y-6">
      <LLMProviderToggle selected={provider} onChange={setProvider} />

      {/* API key configuration */}
      <div className="rounded-xl border border-gray-200 bg-white p-5 space-y-4">
        <div className="flex items-center justify-between">
          <h3 className="text-sm font-semibold text-gray-900">API Keys</h3>
          <button
            onClick={() => setShowKeys((v) => !v)}
            className="flex items-center gap-1.5 text-xs text-gray-500 hover:text-gray-700"
          >
            {showKeys ? <EyeOff className="h-3.5 w-3.5" /> : <Eye className="h-3.5 w-3.5" />}
            {showKeys ? "Hide" : "Show"} keys
          </button>
        </div>

        <div className="space-y-3">
          <ApiKeyField
            label="OpenAI API Key"
            value={openaiKey}
            onChange={setOpenaiKey}
            show={showKeys}
            placeholder="sk-..."
          />
          <ApiKeyField
            label="Anthropic API Key"
            value={claudeKey}
            onChange={setClaudeKey}
            show={showKeys}
            placeholder="sk-ant-..."
          />
        </div>

        <p className="text-xs text-gray-400">
          API keys are stored in your .env file and never logged. Changes require a server restart.
        </p>

        <button
          onClick={testConnection}
          className="flex items-center gap-2 rounded-lg bg-blue-600 px-4 py-2 text-sm font-medium text-white hover:bg-blue-700 transition-colors"
        >
          <CheckCircle className="h-4 w-4" />
          Test Connection
        </button>
      </div>

      <OntologyVersionBadge />
    </div>
  );
}

function ApiKeyField({
  label,
  value,
  onChange,
  show,
  placeholder,
}: {
  label: string;
  value: string;
  onChange: (v: string) => void;
  show: boolean;
  placeholder: string;
}) {
  return (
    <div>
      <label className="mb-1 block text-xs font-medium text-gray-600">{label}</label>
      <input
        type={show ? "text" : "password"}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="w-full rounded-lg border border-gray-200 bg-gray-50 px-3 py-2 text-sm font-mono text-gray-900 placeholder:text-gray-400 focus:border-blue-500 focus:bg-white focus:outline-none"
      />
    </div>
  );
}
