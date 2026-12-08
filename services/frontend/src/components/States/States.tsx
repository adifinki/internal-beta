import type { ReactNode } from "react";

/** Grey blocks in the shape of what is loading, with a label for screen readers. */
export function Skeleton({ label, blocks }: { label: string; blocks: string[] }) {
  return (
    <div role="status" aria-live="polite" className="space-y-4">
      <span className="sr-only">{label}</span>
      <p className="text-xs text-ink-3" aria-hidden="true">{label}</p>
      {blocks.map((cls, i) => (
        <div key={i} aria-hidden="true" className={`skeleton rounded-2xl ${cls}`} />
      ))}
    </div>
  );
}

/** A request failed: what failed, the server's reason, and a way to retry. */
export function ErrorNotice({
  title,
  error,
  hint,
  onRetry,
}: {
  title: string;
  error: unknown;
  hint?: ReactNode;
  onRetry?: () => void;
}) {
  const reason = error instanceof Error ? error.message : "Something went wrong.";
  return (
    <div role="alert" className="glass-card border-loss/30">
      <h2 className="text-[15px] font-semibold text-ink-1">{title}</h2>
      <p className="mt-1 text-sm text-ink-2">{reason}</p>
      {hint && <p className="mt-2 text-sm text-ink-3">{hint}</p>}
      {onRetry && (
        <button
          type="button"
          onClick={onRetry}
          className="mt-4 rounded-lg border border-line bg-surface-2 px-3 py-2 text-sm text-ink-1 transition-colors hover:bg-surface-3"
        >
          Try again
        </button>
      )}
    </div>
  );
}

/** Nothing to show yet: say what is needed and offer the action that provides it. */
export function EmptyState({
  title,
  body,
  action,
}: {
  title: string;
  body?: string;
  action?: { label: string; onClick: () => void };
}) {
  return (
    <div className="glass-card flex flex-col items-center px-6 py-12 text-center">
      <h2 className="text-[15px] font-semibold text-ink-1">{title}</h2>
      {body && <p className="mt-1 max-w-md text-sm text-ink-3">{body}</p>}
      {action && (
        <button
          type="button"
          onClick={action.onClick}
          className="mt-5 rounded-lg bg-accent px-4 py-2 text-sm font-medium text-surface-0 transition-colors hover:bg-accent/90"
        >
          {action.label}
        </button>
      )}
    </div>
  );
}
