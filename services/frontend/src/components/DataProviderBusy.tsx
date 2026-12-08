import { DATA_PROVIDER_BUSY_MESSAGE } from "../api/client";

interface Props {
  /** True while the automatic retry is still pending. */
  retrying: boolean;
  /** Shown once the retry has also failed, so the user can try again by hand. */
  onRetry?: () => void;
  compact?: boolean;
}

/** Notice for a transient Yahoo Finance rate limit (backend answered 503). */
export default function DataProviderBusy({ retrying, onRetry, compact = false }: Props) {
  return (
    <div
      role="status"
      className={`flex flex-wrap items-center gap-x-3 gap-y-2 rounded-2xl border border-caution/30 bg-caution/5 text-sm ${compact ? "px-4 py-2.5" : "px-5 py-4"}`}
    >
      <svg width="16" height="16" viewBox="0 0 16 16" fill="none" aria-hidden="true" className="shrink-0 text-caution">
        <circle cx="8" cy="8" r="6.5" stroke="currentColor" strokeWidth="1.3" />
        <path d="M8 4.5V8l2.2 1.6" stroke="currentColor" strokeWidth="1.3" strokeLinecap="round" />
      </svg>
      <span className="text-ink-1">{DATA_PROVIDER_BUSY_MESSAGE}</span>
      {retrying ? (
        <span className="text-xs text-ink-3">Trying again automatically…</span>
      ) : (
        onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="rounded-lg border border-line bg-surface-2 px-3 py-1.5 text-xs text-ink-1 transition-colors hover:bg-surface-3"
          >
            Try again
          </button>
        )
      )}
    </div>
  );
}
