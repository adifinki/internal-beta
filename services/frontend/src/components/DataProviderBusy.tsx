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
      className={`glass-card flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-amber-300 ${compact ? "py-2" : ""}`}
    >
      <span>{DATA_PROVIDER_BUSY_MESSAGE}</span>
      {retrying ? (
        <span className="text-xs text-slate-500">Retrying automatically…</span>
      ) : (
        onRetry && (
          <button
            type="button"
            onClick={onRetry}
            className="rounded-lg border border-white/[0.06] bg-white/[0.03] px-2.5 py-1 text-[11px] text-slate-400 transition-colors hover:text-slate-200"
          >
            Try again
          </button>
        )
      )}
    </div>
  );
}
