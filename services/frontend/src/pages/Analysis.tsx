import { useEffect, useMemo } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import type { Holding } from "../api/client";
import { analyzeCandidate, getPortfolioProfile, isDataProviderBusy } from "../api/client";
import { roundShares } from "../utils/format";
import DataProviderBusy from "../components/DataProviderBusy";
import { EmptyState, ErrorNotice, Skeleton } from "../components/States/States";
import CandidateAnalysisComponent from "../components/CandidateAnalysis/CandidateAnalysis";
import ConcentrationDelta from "../components/ConcentrationDelta/ConcentrationDelta";
import EfficientFrontier from "../components/EfficientFrontier/EfficientFrontier";

interface Props {
  holdings: Holding[];
  candidateTicker: string;
  sharesOverride: number | null;
  onOptimalComputed: (shares: number) => void;
}

export default function Analysis({ holdings, candidateTicker, sharesOverride, onOptimalComputed }: Props) {
  const ticker = candidateTicker.trim().toUpperCase();
  const enabled = holdings.length >= 1 && ticker.length > 0;

  // Fetch analysis — if sharesOverride is null, backend computes optimal
  const query = useQuery({
    queryKey: ["analyzeCandidate", holdings, ticker, sharesOverride],
    queryFn: () =>
      analyzeCandidate(
        holdings,
        sharesOverride != null ? { ticker, shares_to_add: sharesOverride } : { ticker },
      ),
    enabled,
  });

  // When optimal is computed, push the value up so the input field shows it
  const queryClient = useQueryClient();
  useEffect(() => {
    const optimal = query.data?.optimal_allocation?.optimal_shares;
    if (optimal != null && sharesOverride === null) {
      // The parent shows this as the share count, which changes the query key.
      // When the backend already used exactly that count, seed the cache so the
      // same heavy analysis is not requested a second time.
      const shown = roundShares(optimal);
      if (query.data?.effective_shares === shown) {
        queryClient.setQueryData(["analyzeCandidate", holdings, ticker, shown], query.data);
      }
      onOptimalComputed(optimal);
    }
  }, [query.data, sharesOverride, onOptimalComputed, queryClient, holdings, ticker]);

  const profileQuery = useQuery({
    queryKey: ["portfolioProfile", holdings],
    queryFn: () => getPortfolioProfile(holdings),
    enabled: holdings.length >= 2,
  });

  // Build with-candidate holdings for concentration comparison
  const effectiveShares = query.data?.effective_shares ?? sharesOverride ?? 0;
  const withCandidateHoldings = useMemo(() => {
    if (!ticker || effectiveShares <= 0) return null;
    const existing = holdings.find((h) => h.ticker === ticker);
    if (existing) {
      return holdings.map((h) =>
        h.ticker === ticker ? { ...h, shares: h.shares + effectiveShares } : h,
      );
    }
    return [...holdings, { ticker, shares: effectiveShares }];
  }, [holdings, ticker, effectiveShares]);

  const withCandidateProfileQuery = useQuery({
    queryKey: ["portfolioProfile:withCandidate", withCandidateHoldings],
    queryFn: () => getPortfolioProfile(withCandidateHoldings!),
    enabled: withCandidateHoldings != null && withCandidateHoldings.length >= 2,
  });

  if (!enabled) {
    return holdings.length === 0 ? (
      <EmptyState
        title="Add your holdings first"
        body="A test shows what one more stock would do to your portfolio, so it needs something to compare against."
      />
    ) : (
      <EmptyState
        title="Pick a stock to test"
        body="Search for a ticker above, or press Test on any stock in Find a stock. You will see how it would change your risk, return and diversification."
      />
    );
  }

  if (query.isLoading) {
    return isDataProviderBusy(query.failureReason) ? (
      <DataProviderBusy retrying />
    ) : (
      <Skeleton
        label={sharesOverride != null ? `Recalculating with ${sharesOverride} ${ticker} shares...` : `Testing ${ticker} and finding a sensible number of shares...`}
        blocks={["h-80", "h-40", "h-64"]}
      />
    );
  }

  if (isDataProviderBusy(query.error)) {
    return <DataProviderBusy retrying={false} onRetry={() => void query.refetch()} />;
  }

  if (query.error) {
    return (
      <ErrorNotice
        title={`Couldn't test ${ticker}`}
        error={query.error}
        hint="Check the ticker. Listings outside the US often need an exchange suffix, such as TEVA.TA or ASML.AS."
        onRetry={() => void query.refetch()}
      />
    );
  }

  if (!query.data) return null;

  const data = query.data;

  const candidatePosition =
    data.risk.with_candidate.volatility != null && data.risk.with_candidate.annual_return != null
      ? {
          volatility: data.risk.with_candidate.volatility,
          historical_return: data.risk.with_candidate.annual_return,
        }
      : undefined;

  return (
    <div className="space-y-6 fade-in">
      {profileQuery.data && (
        <EfficientFrontier
          frontier={profileQuery.data.frontier}
          candidatePosition={candidatePosition}
          candidateFrontier={withCandidateProfileQuery.data?.frontier}
        />
      )}
      <CandidateAnalysisComponent data={data} />

      {/* Concentration before/after */}
      {profileQuery.data && withCandidateProfileQuery.data && (
        <ConcentrationDelta
          before={profileQuery.data.concentration}
          after={withCandidateProfileQuery.data.concentration}
          candidateTicker={ticker}
        />
      )}
    </div>
  );
}
