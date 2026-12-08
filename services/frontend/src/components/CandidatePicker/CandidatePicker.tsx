import { useEffect, useRef, useState } from "react";
import { useTickerSearch } from "../../hooks/useTickerSearch";

interface Props {
  /** The ticker under test (committed). */
  ticker: string;
  onTickerChange: (ticker: string) => void;
  shares: number | null;
  onSharesChange: (shares: number | null) => void;
}

/**
 * Choose the stock to test. Typing only searches; the (heavy) analysis runs when
 * a ticker is picked from the list, Enter is pressed or "Test" is clicked, so it
 * no longer fires for every keystroke (G, GO, GOO, ...).
 */
export default function CandidatePicker({ ticker, onTickerChange, shares, onSharesChange }: Props) {
  const [draft, setDraft] = useState(ticker);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const boxRef = useRef<HTMLDivElement>(null);
  const { results } = useTickerSearch(draft === ticker ? "" : draft);

  // A ticker set from outside (Find a stock's "Test") replaces the draft.
  useEffect(() => setDraft(ticker), [ticker]);

  useEffect(() => {
    setOpen(results.length > 0);
    setActive(0);
  }, [results]);

  useEffect(() => {
    function onDown(e: MouseEvent) {
      if (boxRef.current && !boxRef.current.contains(e.target as Node)) setOpen(false);
    }
    document.addEventListener("mousedown", onDown);
    return () => document.removeEventListener("mousedown", onDown);
  }, []);

  function commit(symbol: string) {
    const t = symbol.trim().toUpperCase();
    setDraft(t);
    setOpen(false);
    if (t && t !== ticker) onTickerChange(t);
  }

  function onKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (open && e.key === "ArrowDown") {
      e.preventDefault();
      setActive((i) => Math.min(i + 1, results.length - 1));
    } else if (open && e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      commit(open && results[active] ? results[active].symbol : draft);
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  }

  return (
    <div className="glass-card">
      <h2 className="section-title">Test a stock against your portfolio</h2>
      <form
        className="flex flex-col gap-3 sm:flex-row sm:items-end"
        onSubmit={(e) => { e.preventDefault(); commit(draft); }}
      >
        <div ref={boxRef} className="relative flex-1">
          <label htmlFor="candidate-ticker" className="metric-label mb-1.5 block">Ticker</label>
          <input
            id="candidate-ticker"
            type="text"
            role="combobox"
            aria-expanded={open}
            aria-controls="candidate-options"
            aria-autocomplete="list"
            autoComplete="off"
            value={draft}
            onChange={(e) => setDraft(e.target.value.toUpperCase())}
            onKeyDown={onKeyDown}
            placeholder="Search, e.g. GOOGL"
            className="w-full rounded-xl border border-line bg-surface-2 px-4 py-2.5 text-sm text-ink-1 placeholder-ink-3"
          />
          {open && (
            <ul
              id="candidate-options"
              role="listbox"
              className="absolute left-0 right-0 top-full z-30 mt-1 overflow-hidden rounded-xl border border-line bg-surface-3 shadow-xl"
            >
              {results.map((r, i) => (
                <li
                  key={r.symbol}
                  role="option"
                  aria-selected={i === active}
                  onMouseDown={(e) => { e.preventDefault(); commit(r.symbol); }}
                  onMouseEnter={() => setActive(i)}
                  className={`flex cursor-pointer items-center justify-between gap-3 px-3 py-2 ${i === active ? "bg-surface-2" : ""}`}
                >
                  <span className="font-mono text-sm font-semibold text-ink-1">{r.symbol}</span>
                  <span className="truncate text-xs text-ink-3">{r.name}, {r.exchange}</span>
                </li>
              ))}
            </ul>
          )}
        </div>
        <div className="flex gap-3">
          <div className="w-full sm:w-36">
            <label htmlFor="candidate-shares" className="metric-label mb-1.5 block">Shares to add</label>
            <input
              id="candidate-shares"
              type="number"
              inputMode="decimal"
              min={0}
              step="any"
              value={shares ?? ""}
              onChange={(e) => {
                const v = parseFloat(e.target.value);
                onSharesChange(isNaN(v) || v <= 0 ? null : v);
              }}
              placeholder="Auto"
              className="w-full rounded-xl border border-line bg-surface-2 px-4 py-2.5 font-mono text-sm text-ink-1 placeholder-ink-3"
            />
          </div>
          <button
            type="submit"
            disabled={!draft.trim()}
            className="self-end rounded-xl bg-accent px-5 py-2.5 text-sm font-medium text-surface-0 transition-colors hover:bg-accent/90 disabled:bg-surface-3 disabled:text-ink-4"
          >
            Test
          </button>
        </div>
      </form>
      <p className="mt-2 text-xs text-ink-3">Leave shares empty and the app suggests how many to add.</p>
    </div>
  );
}
