import { useState, useCallback, useEffect } from "react";
import type { Holding } from "./api/client";
import PortfolioInput from "./components/PortfolioInput/PortfolioInput";
import Holdings from "./pages/Holdings";
import Dashboard from "./pages/Dashboard";
import Analysis from "./pages/Analysis";
import Screener from "./pages/Screener";
import AppNav, { TABS } from "./components/AppNav/AppNav";
import type { Tab } from "./components/AppNav/AppNav";

const LS_KEY = "portfolio_saved";

interface SavedState {
  holdings: Holding[];
}

function loadFromLocalStorage(): SavedState | null {
  try {
    const raw = localStorage.getItem(LS_KEY);
    if (!raw) return null;
    return JSON.parse(raw) as SavedState;
  } catch {
    return null;
  }
}


function parseHoldingsFromUrl(): Holding[] {
  const h = new URLSearchParams(window.location.search).get("h");
  if (!h) return [];
  return h.split(",").flatMap((part) => {
    const [ticker, sharesStr] = part.split(":");
    const shares = parseFloat(sharesStr ?? "");
    if (!ticker || !isFinite(shares) || shares <= 0) return [];
    return [{ ticker: ticker.toUpperCase(), shares }];
  });
}

function parseTabFromUrl(): Tab {
  const t = new URLSearchParams(window.location.search).get("tab");
  return TABS.some((tab) => tab.id === t) ? (t as Tab) : "holdings";
}


export default function App() {
  const [holdings, setHoldings] = useState<Holding[]>(() => {
    const fromUrl = parseHoldingsFromUrl();
    if (fromUrl.length > 0) return fromUrl;
    return loadFromLocalStorage()?.holdings ?? [];
  });
  const [activeTab, setActiveTab] = useState<Tab>(() => parseTabFromUrl());

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (holdings.length === 0) {
      params.delete("h");
    } else {
      params.set("h", holdings.map((h) => `${h.ticker}:${h.shares}`).join(","));
    }
    params.set("tab", activeTab);
    const qs = params.toString();
    window.history.replaceState({}, "", qs ? `?${qs}` : window.location.pathname);
  }, [holdings, activeTab]);

  const [hasSaved, setHasSaved] = useState(() => localStorage.getItem(LS_KEY) !== null);
  const [justSaved, setJustSaved] = useState(false);
  useEffect(() => {
    if (!justSaved) return;
    const t = setTimeout(() => setJustSaved(false), 1800);
    return () => clearTimeout(t);
  }, [justSaved]);
  const [candidateTicker, setCandidateTicker] = useState("");
  const [candidateShares, setCandidateShares] = useState<number | null>(null);

  function saveToLocalStorage() {
    const state: SavedState = { holdings };
    localStorage.setItem(LS_KEY, JSON.stringify(state));
    setHasSaved(true);
    setJustSaved(true);
  }

  function deleteFromLocalStorage() {
    localStorage.removeItem(LS_KEY);
    setHasSaved(false);
  }

  function handleAnalyzeTicker(ticker: string) {
    setCandidateTicker(ticker);
    setCandidateShares(null);
    setActiveTab("candidate");
  }

  const handleOptimalComputed = useCallback(
    (shares: number) => { if (candidateShares === null) setCandidateShares(Math.max(1, Math.round(shares))); },
    [candidateShares]
  );

  return (
    <div className="min-h-screen bg-surface-0 pb-[calc(64px+env(safe-area-inset-bottom))] text-ink-2 md:pb-0">
      {/* Header: brand, sections, save. Sticky so the sections stay in reach on long pages. */}
      <header className="sticky top-0 z-40 border-b border-line bg-surface-0/90 backdrop-blur">
        <div className="mx-auto flex max-w-7xl items-center justify-between gap-4 px-4 py-3 sm:px-8">
          <h1 className="flex shrink-0 items-center gap-2.5">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <circle cx="9.5" cy="12" r="6.5" stroke="rgb(var(--ink-3))" strokeWidth="1.2" />
              <circle cx="14.5" cy="12" r="6.5" stroke="rgb(var(--accent))" strokeWidth="1.2" />
            </svg>
            <span className="text-[15px] tracking-wide text-ink-3">
              internal<span className="ml-1 font-medium text-ink-1">beta</span>
            </span>
          </h1>

          <AppNav variant="bar" active={activeTab} onChange={setActiveTab} />

          <div className="flex shrink-0 items-center gap-2">
            <button
              onClick={saveToLocalStorage}
              title="Keep these holdings in this browser so they load next visit"
              className="flex items-center gap-1.5 rounded-lg border border-line bg-surface-1 px-3 py-1.5 text-xs text-ink-2 transition-colors hover:border-ink-4 hover:text-ink-1 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
            >
              <svg width="13" height="13" viewBox="0 0 13 13" fill="none" aria-hidden="true">
                <path d="M2 2h7l2 2v7a1 1 0 01-1 1H2a1 1 0 01-1-1V3a1 1 0 011-1z" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round"/>
                <rect x="4" y="8" width="5" height="3" rx="0.5" stroke="currentColor" strokeWidth="1.2"/>
                <rect x="4" y="2" width="4" height="3" rx="0.5" stroke="currentColor" strokeWidth="1.2"/>
              </svg>
              <span aria-live="polite">{justSaved ? "Saved" : "Save"}</span>
            </button>
            {hasSaved && (
              <button
                onClick={deleteFromLocalStorage}
                aria-label="Forget saved holdings"
                title="Forget the holdings saved in this browser (what is on screen stays)"
                className="rounded-lg border border-line bg-surface-1 p-1.5 text-ink-3 transition-colors hover:border-loss/40 hover:text-loss focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent"
              >
                <svg width="15" height="15" viewBox="0 0 13 13" fill="none" aria-hidden="true">
                  <path d="M2 3.5h9M5 3.5V2.5a.5.5 0 01.5-.5h2a.5.5 0 01.5.5v1M3.5 3.5l.5 7h5l.5-7" stroke="currentColor" strokeWidth="1.2" strokeLinecap="round" strokeLinejoin="round"/>
                </svg>
              </button>
            )}
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-7xl px-4 py-6 sm:px-8 sm:py-8">
        {/* Portfolio Input */}
        <PortfolioInput holdings={holdings} onChange={setHoldings} collapsed={activeTab !== "holdings"} />

        {/* Tab content */}
        <div
          key={activeTab}
          id="tab-panel"
          role="tabpanel"
          aria-labelledby={`tab-bar-${activeTab}`}
          className="mt-8 fade-in"
        >
          {activeTab === "holdings" && <Holdings holdings={holdings} />}

          {activeTab === "dashboard" && <Dashboard holdings={holdings} />}

          {activeTab === "screener" && (
            <Screener onAnalyze={handleAnalyzeTicker} holdings={holdings} />
          )}

          {activeTab === "candidate" && (
            <div className="space-y-6">
              {/* Candidate input */}
              <div className="glass-card">
                <h2 className="section-title">Test a stock against your portfolio</h2>
                <div className="flex flex-col gap-4 sm:flex-row sm:items-end">
                  <div className="flex-1">
                    <label className="metric-label mb-1.5 block">Ticker</label>
                    <input
                      type="text"
                      value={candidateTicker}
                      onChange={(e) => { setCandidateTicker(e.target.value.toUpperCase()); setCandidateShares(null); }}
                      placeholder="GOOGL"
                      className="w-full rounded-xl bg-surface-2 border border-line px-4 py-2.5 text-sm text-ink-1 placeholder-ink-3 outline-none transition-all duration-200 focus:border-ink-4/60"
                    />
                  </div>
                  <div className="w-full sm:w-36">
                    <label className="metric-label mb-1.5 block">Shares to add</label>
                    <input
                      type="number"
                      min={0}
                      step={1}
                      value={candidateShares ?? ""}
                      onChange={(e) => {
                        const v = parseInt(e.target.value);
                        setCandidateShares(isNaN(v) || v <= 0 ? null : v);
                      }}
                      placeholder="auto"
                      className="w-full rounded-xl bg-surface-2 border border-line px-4 py-2.5 text-sm text-ink-1 placeholder-ink-3 outline-none transition-all duration-200 focus:border-ink-4/60 font-mono"
                    />
                  </div>
                </div>
              </div>

              {/* Analysis results */}
              <Analysis
                holdings={holdings}
                candidateTicker={candidateTicker}
                sharesOverride={candidateShares}
                onOptimalComputed={handleOptimalComputed}
              />
            </div>
          )}
        </div>
      </div>

      <AppNav variant="dock" active={activeTab} onChange={setActiveTab} />
    </div>
  );
}
