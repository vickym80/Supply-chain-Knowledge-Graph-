import { cn } from "@/lib/utils";

// Deliberately a new sibling to ConfidenceBadge, not a reuse of it —
// ConfidenceBadge's color logic encodes confidence-level semantics; this
// badge encodes a different fact entirely ("this number is a forward
// projection, not a diagnosed/measured value") and must never be confused
// with a real statistical estimate.
interface Props {
  className?: string;
}

export function ProjectionBadge({ className }: Props) {
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1 rounded-full border border-dashed border-violet-400 bg-violet-50 px-2 py-0.5 text-xs font-semibold text-violet-700",
        className,
      )}
      title="Projected from forecasted driver movement + existing causal ATE priors — not a new statistical fit"
    >
      PROJECTED
    </span>
  );
}
