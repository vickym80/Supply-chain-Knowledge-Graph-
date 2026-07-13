"use client";

import {
  AlertTriangle,
  ArrowRight,
  BarChart2,
  CheckCircle2,
  GitBranch,
  Loader2,
  Sparkles,
} from "lucide-react";
import { cn } from "@/lib/utils";
import type { LucideIcon } from "lucide-react";

interface Props {
  explanation: string;
  isStreaming: boolean;
  provider?: string;
}

interface ParsedSection {
  title: string;
  content: string;
  isActiveStream: boolean;
}

// ── Section configuration ─────────────────────────────────────────────────────

interface SectionMeta {
  Icon: LucideIcon;
  iconColor: string;
  bgColor: string;
  borderColor: string;
  headerBg: string;
  titleColor: string;
}

const SECTION_META: Record<string, SectionMeta> = {
  "Root Cause": {
    Icon: AlertTriangle,
    iconColor: "text-amber-600",
    bgColor: "bg-amber-50",
    borderColor: "border-amber-200",
    headerBg: "bg-amber-100/70",
    titleColor: "text-amber-800",
  },
  "Causal Chain": {
    Icon: GitBranch,
    iconColor: "text-blue-600",
    bgColor: "bg-blue-50",
    borderColor: "border-blue-200",
    headerBg: "bg-blue-100/70",
    titleColor: "text-blue-800",
  },
  "Supporting Evidence": {
    Icon: BarChart2,
    iconColor: "text-slate-600",
    bgColor: "bg-slate-50",
    borderColor: "border-slate-200",
    headerBg: "bg-slate-100/70",
    titleColor: "text-slate-800",
  },
  "Recommended Actions": {
    Icon: CheckCircle2,
    iconColor: "text-emerald-600",
    bgColor: "bg-emerald-50",
    borderColor: "border-emerald-200",
    headerBg: "bg-emerald-100/70",
    titleColor: "text-emerald-800",
  },
};

const DEFAULT_META: SectionMeta = {
  Icon: Sparkles,
  iconColor: "text-gray-500",
  bgColor: "bg-gray-50",
  borderColor: "border-gray-200",
  headerBg: "bg-gray-100/70",
  titleColor: "text-gray-700",
};

// ── Markdown parser ───────────────────────────────────────────────────────────

function parseSections(text: string, isStreaming: boolean): ParsedSection[] {
  const normalized = "\n" + text;
  const chunks = normalized.split(/\n## /);
  const sections: ParsedSection[] = [];

  for (let i = 1; i < chunks.length; i++) {
    const chunk = chunks[i];
    const newlineIdx = chunk.indexOf("\n");
    const isLast = i === chunks.length - 1;

    if (newlineIdx === -1) {
      sections.push({ title: chunk.trim(), content: "", isActiveStream: false });
    } else {
      sections.push({
        title: chunk.slice(0, newlineIdx).trim(),
        content: chunk.slice(newlineIdx + 1).trim(),
        isActiveStream: isLast && isStreaming,
      });
    }
  }

  return sections.filter((s) => s.title.length > 0);
}

// ── Inline bold renderer (safe — no dangerouslySetInnerHTML) ──────────────────

function InlineBold({ text }: { text: string }) {
  const parts = text.split(/(\*\*.+?\*\*)/g);
  return (
    <>
      {parts.map((part, i) =>
        part.startsWith("**") && part.endsWith("**") ? (
          <strong key={i} className="font-semibold text-gray-900">
            {part.slice(2, -2)}
          </strong>
        ) : (
          part
        ),
      )}
    </>
  );
}

// ── Content renderer ──────────────────────────────────────────────────────────

function SectionContent({
  content,
  isActiveStream,
}: {
  content: string;
  isActiveStream: boolean;
}) {
  const lines = content.split("\n").filter((l) => l.trim());

  return (
    <div className="space-y-2">
      {lines.map((line, i) => {
        // Arrow chain: "a → b → c"
        if (line.includes(" → ")) {
          const nodes = line.split(" → ");
          return (
            <div key={i} className="flex flex-wrap items-center gap-1.5 py-0.5">
              {nodes.map((node, j) => (
                <span key={j} className="flex items-center gap-1.5">
                  <code className="rounded-md border border-gray-200 bg-white px-2 py-0.5 text-[11px] font-mono text-gray-800 shadow-sm">
                    {node.trim()}
                  </code>
                  {j < nodes.length - 1 && (
                    <ArrowRight className="h-3 w-3 text-blue-400 shrink-0" />
                  )}
                </span>
              ))}
            </div>
          );
        }

        // Bullet: "- text" or "* text"
        if (/^[-*]\s/.test(line)) {
          const text = line.slice(2).trim();
          return (
            <div key={i} className="flex items-start gap-2">
              <span className="mt-2 h-1.5 w-1.5 rounded-full bg-gray-400 shrink-0" />
              <span className="text-xs text-gray-700 leading-relaxed">
                <InlineBold text={text} />
              </span>
            </div>
          );
        }

        // Numbered: "1. text"
        const numMatch = line.match(/^(\d+)\.\s+(.+)/);
        if (numMatch) {
          return (
            <div key={i} className="flex items-start gap-2.5">
              <span className="mt-0.5 text-xs font-bold text-gray-400 shrink-0 w-4 text-right">
                {numMatch[1]}.
              </span>
              <span className="text-xs text-gray-700 leading-relaxed">
                <InlineBold text={numMatch[2]} />
              </span>
            </div>
          );
        }

        // Paragraph
        return (
          <p key={i} className="text-xs text-gray-700 leading-relaxed">
            <InlineBold text={line} />
          </p>
        );
      })}

      {/* Streaming cursor on the last rendered line */}
      {isActiveStream && (
        <span className="inline-block h-3.5 w-0.5 translate-y-0.5 animate-pulse bg-blue-500" />
      )}
    </div>
  );
}

// ── Public component ──────────────────────────────────────────────────────────

export function ExplanationStream({ explanation, isStreaming, provider }: Props) {
  if (!explanation && !isStreaming) return null;

  const sections = parseSections(explanation, isStreaming);
  const isWaiting = isStreaming && sections.length === 0;
  const providerLabel =
    provider === "openai"
      ? "GPT-4o-mini"
      : provider === "claude"
        ? "Claude"
        : (provider ?? "AI");

  return (
    <div className="space-y-2">
      {/* Header row */}
      <div className="flex items-center gap-2 px-0.5">
        <Sparkles className="h-3.5 w-3.5 text-blue-500 shrink-0" />
        <span className="text-xs font-semibold text-gray-700">AI Analysis</span>
        {provider && (
          <span className="rounded-full border border-gray-200 bg-white px-2 py-0.5 text-[10px] font-medium text-gray-500">
            {providerLabel}
          </span>
        )}
        {isStreaming && (
          <span className="ml-auto flex items-center gap-1 text-[10px] text-blue-400">
            <Loader2 className="h-3 w-3 animate-spin" />
            Generating
          </span>
        )}
      </div>

      {/* Waiting state: first section not yet started */}
      {isWaiting && (
        <div className="flex items-center gap-2.5 rounded-xl border border-gray-200 bg-gray-50 px-4 py-5">
          <Loader2 className="h-4 w-4 animate-spin text-blue-400 shrink-0" />
          <span className="text-xs text-gray-500">Analyzing causal evidence…</span>
        </div>
      )}

      {/* Section cards */}
      {sections.map((section) => {
        const meta = SECTION_META[section.title] ?? DEFAULT_META;
        const { Icon } = meta;

        return (
          <div
            key={section.title}
            className={cn(
              "overflow-hidden rounded-xl border",
              meta.bgColor,
              meta.borderColor,
            )}
          >
            {/* Section header */}
            <div className={cn("flex items-center gap-2 px-3 py-2", meta.headerBg)}>
              <Icon className={cn("h-3.5 w-3.5 shrink-0", meta.iconColor)} />
              <span className={cn("text-xs font-semibold", meta.titleColor)}>
                {section.title}
              </span>
            </div>

            {/* Section content */}
            {section.content && (
              <div className="px-3 pb-3 pt-2">
                <SectionContent
                  content={section.content}
                  isActiveStream={section.isActiveStream}
                />
              </div>
            )}

            {/* Placeholder while this section's content is being written */}
            {!section.content && section.isActiveStream && (
              <div className="px-3 pb-3 pt-1">
                <span className="inline-block h-3.5 w-0.5 translate-y-0.5 animate-pulse bg-blue-500" />
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
