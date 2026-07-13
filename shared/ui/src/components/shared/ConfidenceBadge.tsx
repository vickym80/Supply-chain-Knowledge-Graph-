import { cn } from "@/lib/utils";

interface Props {
  score: number; // 0–1
  className?: string;
}

export function ConfidenceBadge({ score, className }: Props) {
  const pct = Math.round(score * 100);
  const variant =
    score >= 0.75 ? "good" : score >= 0.5 ? "warning" : "danger";
  return (
    <span
      className={cn(
        "inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold",
        variant === "good" && "bg-green-100 text-green-800",
        variant === "warning" && "bg-yellow-100 text-yellow-800",
        variant === "danger" && "bg-red-100 text-red-800",
        className,
      )}
    >
      {pct}%
    </span>
  );
}
