"use client";

interface Props {
  text: string;
  className?: string;
  isStreaming?: boolean;
}

export function StreamingText({ text, className, isStreaming }: Props) {
  return (
    <div className={className}>
      <p className="whitespace-pre-wrap leading-relaxed text-sm text-gray-800">
        {text}
        {isStreaming && (
          <span className="ml-0.5 inline-block h-4 w-0.5 animate-pulse bg-blue-500" />
        )}
      </p>
    </div>
  );
}
