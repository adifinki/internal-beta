import { useState, useCallback, useEffect, useMemo } from "react";
import { useQuery } from "@tanstack/react-query";
import type { Holding, FundCategory, FundSelection, DerivedHolding, SelectionBreakdown } from "./api/client";
import { deriveFundHoldings } from "./api/client";
import PortfolioInput from "./components/PortfolioInput/PortfolioInput";
import FundsInput, { FUND_CATEGORIES, EMPTY_FUND_SLOT } from "./components/FundsInput/FundsInput";
import type { FundSlotState } from "./components/FundsInput/FundsInput";
import Holdings from "./pages/Holdings";
import Dashboard from "./pages/Dashboard";
import Analysis from "./pages/Analysis";
import Screener from "./pages/Screener";
import AppNav, { TABS } from "./components/AppNav/AppNav";
import { roundShares } from "./utils/format";
import CandidatePicker from "./components/CandidatePicker/CandidatePicker";
import type { Tab } from "./components/AppNav/AppNav";

const LS_KEY = "portfolio_saved";
// v2: slots name a Gemel-Net / Pensia-Net fund id; v1 slots pointed at a
// hand-typed catalog that no longer exists and are dropped.
const FUNDS_LS_KEY = "portfolio_fund_slots_v2";

// Stable empty-array references so components/memos relying on referential
// identity (e.g. downstream useMemo deps) don't re-run on every render just
// because there's no fund data yet.
const EMPTY_HOLDINGS: DerivedHolding[] = [];
const EMPTY_BREAKDOWNS: SelectionBreakdown[] = [];
const EMPTY_MISSING: { category: FundCategory; fund_id: number }[] = [];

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

function loadFundSlotsFromLocalStorage(): Record<FundCategory, FundSlotState> {
  const defaults = Object.fromEntries(FUND_CATEGORIES.map((c) => [c, EMPTY_FUND_SLOT])) as Record<FundCategory, FundSlotState>;
  try {
    const raw = localStorage.getItem(FUNDS_LS_KEY);
    if (!raw) return defaults;
    const saved = JSON.parse(raw) as Partial<Record<FundCategory, Partial<FundSlotState>>>;
    for (const c of FUND_CATEGORIES) {
      const slot = saved[c];
      if (slot) defaults[c] = { ...EMPTY_FUND_SLOT, ...slot, currency: slot.currency === "USD" ? "USD" : "ILS" };
    }
    return defaults;
  } catch {
    return defaults;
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
  const [manualHoldings, setManualHoldings] = useState<Holding[]>(() => {
    const fromUrl = parseHoldingsFromUrl();
    if (fromUrl.length > 0) return fromUrl;
    return loadFromLocalStorage()?.holdings ?? [];
  });
  const [fundSlots, setFundSlots] = useState<Record<FundCategory, FundSlotState>>(loadFundSlotsFromLocalStorage);
  const [activeTab, setActiveTab] = useState<Tab>(() => parseTabFromUrl());
  const [candidateTicker, setCandidateTicker] = useState(
    () => new URLSearchParams(window.location.search).get("c")?.toUpperCase() ?? "",
  );

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (manualHoldings.length === 0) {
      params.delete("h");
    } else {
      params.set("h", manualHoldings.map((h) => `${h.ticker}:${h.shares}`).join(","));
    }
    params.set("tab", activeTab);
    if (candidateTicker) params.set("c", candidateTicker);
    else params.delete("c");
    const qs = params.toString();
    window.history.replaceState({}, "", qs ? `?${qs}` : window.location.pathname);
  }, [manualHoldings, activeTab, candidateTicker]);

  useEffect(() => {
    localStorage.setItem(FUNDS_LS_KEY, JSON.stringify(fundSlots));
  }, [fundSlots]);

  const fundSelections: FundSelection[] = useMemo(
    () =>
      FUND_CATEGORIES.flatMap((category) => {
        const slot = fundSlots[category];
        const amount = parseFloat(slot.amount);
        if (slot.fundId == null || !isFinite(amount) || amount <= 0) return [];
        return [{ category, fund_id: slot.fundId, amount, currency: slot.currency }];
      }),
    [fundSlots],
  );

  const fundHoldingsQuery = useQuery({
    queryKey: ["fundHoldings", fundSelections],
    queryFn: () => deriveFundHoldings(fundSelections),
    enabled: fundSelections.length > 0,
    staleTime: 1000 * 60 * 5,
  });

  const derivedHoldings = fundSelections.length > 0 ? fundHoldingsQuery.data?.holdings ?? EMPTY_HOLDINGS : EMPTY_HOLDINGS;
  const fundBreakdowns =
    fundSelections.length > 0 ? fundHoldingsQuery.data?.selections ?? EMPTY_BREAKDOWNS : EMPTY_BREAKDOWNS;
  const missingFunds = fundSelections.length > 0 ? fundHoldingsQuery.data?.missing ?? EMPTY_MISSING : EMPTY_MISSING;

  const combinedHoldings: Holding[] = useMemo(() => {
    const byTicker = new Map<string, number>();
    for (const h of manualHoldings) byTicker.set(h.ticker, (byTicker.get(h.ticker) ?? 0) + h.shares);
    for (const h of derivedHoldings) byTicker.set(h.ticker, (byTicker.get(h.ticker) ?? 0) + h.shares);
    return [...byTicker.entries()].map(([ticker, shares]) => ({ ticker, shares }));
  }, [manualHoldings, derivedHoldings]);

  const holdingsSources = useMemo(() => {
    const sources: Record<string, { manual: number; funds: { label: string; shares: number }[] }> = {};
    for (const h of manualHoldings) {
      sources[h.ticker] ??= { manual: 0, funds: [] };
      sources[h.ticker].manual += h.shares;
    }
    for (const h of derivedHoldings) {
      sources[h.ticker] ??= { manual: 0, funds: [] };
      sources[h.ticker].funds.push({ label: h.source.fund_name, shares: h.shares });
    }
    return sources;
  }, [manualHoldings, derivedHoldings]);

  const [hasSaved, setHasSaved] = useState(() => localStorage.getItem(LS_KEY) !== null);
  const [justSaved, setJustSaved] = useState(false);
  useEffect(() => {
    if (!justSaved) return;
    const t = setTimeout(() => setJustSaved(false), 1800);
    return () => clearTimeout(t);
  }, [justSaved]);
  const [candidateShares, setCandidateShares] = useState<number | null>(null);

  function saveToLocalStorage() {
    const state: SavedState = { holdings: manualHoldings };
    localStorage.setItem(LS_KEY, JSON.stringify(state));
    setHasSaved(true);
    setJustSaved(true);
  }

  function deleteFromLocalStorage() {
    localStorage.removeItem(LS_KEY);
    setHasSaved(false);
  }

  /** Go to My portfolio and put the cursor in the ticker search. */
  function editHoldings() {
    setActiveTab("holdings");
    requestAnimationFrame(() => document.getElementById("holding-search")?.focus());
  }

  function handleAnalyzeTicker(ticker: string) {
    setCandidateTicker(ticker);
    setCandidateShares(null);
    setActiveTab("candidate");
  }

  const handleOptimalComputed = useCallback(
    (shares: number) => { if (candidateShares === null) setCandidateShares(roundShares(shares)); },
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
        <PortfolioInput
          holdings={manualHoldings}
          onChange={setManualHoldings}
          collapsed={activeTab !== "holdings"}
          fundPositions={combinedHoldings.length - manualHoldings.length}
        />

        {/* Tab content */}
        <div
          key={activeTab}
          id="tab-panel"
          role="tabpanel"
          aria-labelledby={`tab-bar-${activeTab}`}
          className="mt-8 fade-in"
        >
          {activeTab === "holdings" && (
            <Holdings holdings={combinedHoldings} sources={holdingsSources} onEditHoldings={editHoldings} />
          )}

          {activeTab === "dashboard" && <Dashboard holdings={combinedHoldings} onEditHoldings={editHoldings} />}

          {activeTab === "screener" && (
            <Screener onAnalyze={handleAnalyzeTicker} holdings={combinedHoldings} />
          )}

          {activeTab === "savings" && (
            <FundsInput
              slots={fundSlots}
              onChange={(category, slot) => setFundSlots((prev) => ({ ...prev, [category]: slot }))}
              breakdowns={fundBreakdowns}
              missing={missingFunds}
              holdingsError={fundSelections.length > 0 ? fundHoldingsQuery.error : null}
              holdingsLoading={fundSelections.length > 0 && fundHoldingsQuery.isFetching}
              onRetryHoldings={() => void fundHoldingsQuery.refetch()}
            />
          )}

          {activeTab === "candidate" && (
            <div className="space-y-6">
              <CandidatePicker
                ticker={candidateTicker}
                onTickerChange={(t) => { setCandidateTicker(t); setCandidateShares(null); }}
                shares={candidateShares}
                onSharesChange={setCandidateShares}
              />

              {/* Analysis results */}
              <Analysis
                holdings={combinedHoldings}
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
