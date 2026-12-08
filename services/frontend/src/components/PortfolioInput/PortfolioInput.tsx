import { useEffect, useRef, useState } from "react";
import type { Holding } from "../../api/client";
import { useTickerSearch } from "../../hooks/useTickerSearch";

interface PortfolioInputProps {
  holdings: Holding[];
  onChange: (holdings: Holding[]) => void;
  /** Start folded to a one-line summary (used outside the My portfolio tab). */
  collapsed?: boolean;
  /** Positions added from savings funds (Savings funds tab), counted toward analysis. */
  fundPositions?: number;
}

export default function PortfolioInput({ holdings, onChange, collapsed = false, fundPositions = 0 }: PortfolioInputProps) {
  const [query, setQuery] = useState("");
  const [selectedTicker, setSelectedTicker] = useState("");
  const [shares, setShares] = useState(0);
  const [expanded, setExpanded] = useState(!collapsed);
  useEffect(() => setExpanded(!collapsed), [collapsed]);
  const [activeIndex, setActiveIndex] = useState(0);
  const [dropdownOpen, setDropdownOpen] = useState(false);

  const searchRef = useRef<HTMLInputElement>(null);
  const qtyRef = useRef<HTMLInputElement>(null);
  const buttonRef = useRef<HTMLButtonElement>(null);
  const dropdownRef = useRef<HTMLDivElement>(null);

  const { results } = useTickerSearch(query);

  useEffect(() => {
    if (selectedTicker) return;
    if (results.length > 0) {
      setDropdownOpen(true);
      setActiveIndex(0);
    } else {
      setDropdownOpen(false);
    }
  }, [results, selectedTicker]);

  function selectResult(symbol: string) {
    setSelectedTicker(symbol);
    setQuery(symbol);
    setDropdownOpen(false);
    qtyRef.current?.focus();
  }

  function addHolding() {
    const t = selectedTicker.trim();
    if (!t || shares <= 0) return;
    if (holdings.some((h) => h.ticker === t)) return;
    onChange([...holdings, { ticker: t, shares }]);
    setQuery("");
    setSelectedTicker("");
    setShares(0);
    searchRef.current?.focus();
  }

  function removeHolding(t: string) {
    onChange(holdings.filter((h) => h.ticker !== t));
  }

  function updateShares(t: string, newShares: number) {
    if (newShares <= 0) return;
    onChange(holdings.map((h) => (h.ticker === t ? { ...h, shares: newShares } : h)));
  }

  function handleSearchKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!dropdownOpen) {
      if (e.key === "Enter") {
        e.preventDefault();
        addHolding();
      }
      return;
    }
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setActiveIndex((i) => Math.min(i + 1, results.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setActiveIndex((i) => Math.max(i - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      if (results[activeIndex]) selectResult(results[activeIndex].symbol);
    } else if (e.key === "Escape") {
      setDropdownOpen(false);
    } else if (e.key === "Tab") {
      if (results[activeIndex]) {
        e.preventDefault();
        selectResult(results[activeIndex].symbol);
      }
    }
  }

  function handleQtyKeyDown(e: React.KeyboardEvent<HTMLInputElement>) {
    if (e.key === "Enter") {
      e.preventDefault();
      addHolding();
    }
  }

  useEffect(() => {
    function handleClick(e: MouseEvent) {
      if (
        dropdownRef.current &&
        !dropdownRef.current.contains(e.target as Node) &&
        searchRef.current &&
        !searchRef.current.contains(e.target as Node)
      ) {
        setDropdownOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, []);

  const canAdd = !!selectedTicker && shares > 0 && !holdings.some((h) => h.ticker === selectedTicker);

  return (
    <div className="glass-card">
      <div className={`flex items-center justify-between gap-3 ${expanded || holdings.length === 0 ? "mb-3" : ""}`}>
        <div className="flex min-w-0 items-baseline gap-3">
          <h2 className="section-title mb-0 shrink-0">Your holdings</h2>
          {!expanded && holdings.length > 0 && (
            <p className="truncate font-mono text-xs text-ink-3">
              {holdings.map((h) => `${h.ticker} ${h.shares}`).join(", ")}
            </p>
          )}
        </div>
        <div className="flex shrink-0 items-center gap-3">
          {fundPositions > 0 && (
            <span className="text-xs text-ink-3">+{fundPositions} via funds</span>
          )}
          {holdings.length + fundPositions < 2 && (
            <span className="text-xs text-ink-3">Add at least 2 to analyze</span>
          )}
          {holdings.length > 0 && (
            <button
              onClick={() => setExpanded((v) => !v)}
              aria-expanded={expanded}
              className="flex items-center gap-1 rounded-lg border border-line bg-surface-2 px-3 py-1.5 text-xs text-ink-2 transition-colors hover:text-ink-1"
            >
              {expanded ? "Done" : "Edit"}
              <svg
                width="12"
                height="12"
                viewBox="0 0 12 12"
                fill="none"
                aria-hidden="true"
                className={`transition-transform duration-200 ${expanded ? "rotate-180" : ""}`}
              >
                <path d="M3 4.5l3 3 3-3" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" />
              </svg>
            </button>
          )}
        </div>
      </div>

      {expanded && holdings.length > 0 && (
        <div className="mb-3 flex flex-wrap items-center gap-2">
          {holdings.map((h) => (
            <div
              key={h.ticker}
              className="flex items-center gap-1 rounded-lg border border-line bg-surface-2 pl-3 pr-1 py-1"
            >
              <span className="font-mono text-xs font-semibold text-ink-1">{h.ticker}</span>
              <input
                type="number"
                min={1}
                value={h.shares}
                aria-label={`${h.ticker} shares`}
                onChange={(e) => updateShares(h.ticker, Number(e.target.value))}
                className="w-10 bg-transparent text-center font-mono text-xs text-ink-2 outline-none [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
              />
              <button
                onClick={() => removeHolding(h.ticker)}
                aria-label={`Remove ${h.ticker}`}
                className="rounded p-1 text-ink-3 transition-colors hover:text-red-400"
              >
                <svg width="12" height="12" viewBox="0 0 12 12" fill="none">
                  <path d="M3 3l6 6M9 3l-6 6" stroke="currentColor" strokeWidth="1.5" strokeLinecap="round" />
                </svg>
              </button>
            </div>
          ))}
        </div>
      )}

      {(expanded || holdings.length === 0) && (
      <div className="flex items-center gap-2">
        <div className="relative flex-1">
          <input
            ref={searchRef}
            id="holding-search"
            autoFocus={holdings.length === 0}
            type="text"
            aria-label="Search ticker to add"
            value={query}
            onChange={(e) => {
              const v = e.target.value.toUpperCase();
              setQuery(v);
              setSelectedTicker("");
            }}
            onKeyDown={handleSearchKeyDown}
            onFocus={() => {
              if (results.length > 0) {
                setDropdownOpen(true);
                setActiveIndex(0);
              }
            }}
            placeholder="Search ticker…"
            className="w-full rounded-lg border border-line bg-surface-2 px-3 py-2.5 text-sm text-ink-1 placeholder-ink-3 outline-none transition-colors focus:border-ink-4/60"
          />

          {dropdownOpen && results.length > 0 && (
            <div
              ref={dropdownRef}
              className="absolute left-0 right-0 top-full z-50 mt-1 overflow-hidden rounded-lg border border-ink-4/60 bg-surface-3 shadow-xl"
            >
              {results.map((r, i) => (
                <button
                  key={r.symbol}
                  onMouseDown={(e) => {
                    e.preventDefault();
                    selectResult(r.symbol);
                  }}
                  onMouseEnter={() => setActiveIndex(i)}
                  className={`flex w-full items-center justify-between px-3 py-1.5 text-left transition-colors ${
                    i === activeIndex ? "bg-surface-3" : "hover:bg-surface-2"
                  }`}
                >
                  <span className="font-mono text-sm font-semibold text-ink-1">{r.symbol}</span>
                  <span className="ml-2 truncate text-[11px] text-ink-3">
                    {r.name}, {r.exchange}
                  </span>
                </button>
              ))}
            </div>
          )}
        </div>

        <input
          ref={qtyRef}
          type="number"
          min={0}
          value={shares || ""}
          onChange={(e) => setShares(Number(e.target.value))}
          onKeyDown={handleQtyKeyDown}
          placeholder="Shares"
          aria-label="Shares"
          className="w-20 rounded-lg border border-line bg-surface-2 px-2 py-2.5 text-center text-sm text-ink-1 placeholder-ink-3 outline-none transition-colors focus:border-ink-4/60 [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none"
        />

        <button
          ref={buttonRef}
          onClick={addHolding}
          disabled={!canAdd}
          className="rounded-lg bg-accent px-4 py-2.5 text-sm font-medium text-surface-0 transition-colors hover:bg-accent/90 disabled:bg-surface-3 disabled:text-ink-4"
        >
          Add
        </button>
      </div>
      )}
    </div>
  );
}
