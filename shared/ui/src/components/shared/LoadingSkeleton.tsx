import { cn } from "@/lib/utils";

interface Props {
  className?: string;
  lines?: number;
}

export function LoadingSkeleton({ className, lines = 3 }: Props) {
  return (
    <div className={cn("animate-pulse space-y-2", className)}>
      {Array.from({ length: lines }).map((_, i) => (
        <div
          key={i}
          className="h-4 rounded bg-gray-200"
          style={{ width: i === lines - 1 ? "60%" : "100%" }}
        />
      ))}
    </div>
  );
}

export function CardSkeleton({ className }: { className?: string }) {
  return (
    <div className={cn("rounded-xl border border-gray-200 bg-white p-5", className)}>
      <div className="animate-pulse space-y-3">
        <div className="h-3 w-24 rounded bg-gray-200" />
        <div className="h-8 w-32 rounded bg-gray-300" />
        <div className="h-3 w-16 rounded bg-gray-200" />
      </div>
    </div>
  );
}
