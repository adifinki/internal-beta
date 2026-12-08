import { useQuery } from "@tanstack/react-query";
import type { Holding } from "../api/client";
import { ApiError, analyzePortfolio, getPortfolioProfile, getCorrelation, isDataProviderBusy } from "../api/client";
import DataProviderBusy from "../components/DataProviderBusy";
import { EmptyState, ErrorNotice, Skeleton } from "../components/States/States";
import InfoTooltip from "../components/InfoTooltip";
import CorrelationMatrix from "../components/CorrelationMatrix/CorrelationMatrix";
import EfficientFrontier from "../components/EfficientFrontier/EfficientFrontier";
import ConcentrationChart from "../components/ConcentrationChart/ConcentrationChart";
import QualityDashboard from "../components/QualityDashboard/QualityDashboard";
import MCTRBar from "../components/MCTRBar/MCTRBar";
import DrawdownChart from "../components/DrawdownChart/DrawdownChart";
import SectorImpact from "../components/SectorImpact/SectorImpact";
import { fmtMetric, titleize } from "../utils/format";
import { RISK_LABELS } from "../utils/labels";

interface Props {
  holdings: Holding[];
  onEditHoldings: () => void;
}

export default function Dashboard({ holdings, onEditHoldings }: Props) {
  const tickers = holdings.map((h) => h.ticker);
  const enabled = holdings.length >= 2;

  const analysisQuery = useQuery({
    queryKey: ["analyzePortfolio", holdings],
    queryFn: () => analyzePortfolio(holdings, "5y"),
    enabled,
  });

  const profileQuery = useQuery({
    queryKey: ["portfolioProfile", holdings],
    queryFn: () => getPortfolioProfile(holdings),
    enabled,
  });

  const correlationQuery = useQuery({
    queryKey: ["correlation", tickers],
    queryFn: () => getCorrelation(tickers),
    enabled,
  });

  if (!enabled) {
    return (
      <EmptyState
        title={holdings.length === 0 ? "No holdings yet" : "Add one more holding"}
        body="Risk, correlation and the efficient frontier compare holdings with each other, so the analysis needs at least two."
        action={{ label: "Add holdings", onClick: onEditHoldings }}
      />
    );
  }

  const isLoading = analysisQuery.isLoading || profileQuery.isLoading || correlationQuery.isLoading;
  // Show the most specific failure: a 4xx carries the server's reason (e.g. a
  // ticker without price history), a 5xx usually does not.
  const errors = [analysisQuery.error, profileQuery.error, correlationQuery.error].filter(Boolean);
  const error = errors.find((e) => e instanceof ApiError && e.status < 500) ?? errors[0] ?? null;

  const queries = [analysisQuery, profileQuery, correlationQuery];
  const busyRetrying = queries.some((q) => q.isFetching && isDataProviderBusy(q.failureReason));

  if (isLoading) {
    return busyRetrying ? (
      <DataProviderBusy retrying />
    ) : (
      <Skeleton
        label="Analyzing 5 years of prices for your holdings..."
        blocks={["h-20", "h-72", "h-72"]}
      />
    );
  }

  if (isDataProviderBusy(error)) {
    return (
      <DataProviderBusy
        retrying={false}
        onRetry={() => queries.forEach((q) => q.error && void q.refetch())}
      />
    );
  }

  if (error) {
    return (
      <ErrorNotice
        title="Couldn't analyze this portfolio"
        error={error}
        hint="A ticker without price history (a typo, or a delisted or very new listing) is the usual cause. Check the tickers above, or swap one for the same company on a major exchange."
        onRetry={() => queries.forEach((q) => q.error && void q.refetch())}
      />
    );
  }

  const analysis = analysisQuery.data;
  const profile = profileQuery.data;
  const correlation = correlationQuery.data;

  return (
    <div className="space-y-6">
      {/* Skipped tickers warning */}
      {(() => {
        const skipped = [
          ...(analysis?.skipped_tickers ?? []),
          ...(correlation?.excluded_tickers ?? []),
        ].filter((t, i, a) => a.indexOf(t) === i);
        return skipped.length > 0 ? (
          <div className="rounded-2xl border border-amber-500/20 bg-amber-950/10 px-5 py-3 text-xs text-ink-2">
            <span className="font-medium text-amber-300">No market data: </span>
            {skipped.join(", ")} - excluded from analysis. Try the same company's ticker on a major exchange.
          </div>
        ) : null;
      })()}

      {/* Top metrics row */}
      {analysis && (
        <div className="grid grid-cols-3 gap-3 sm:gap-4">
          {Object.entries(analysis.risk)
            .filter(([key]) => !key.includes("drawdown") && key !== "recovery_days" && key !== "sortino_reliable" && key !== "var_95" && key !== "cvar_95" && key !== "sortino")
            .map(([key, value]) => (
              <div key={key} className="rounded-2xl border border-line bg-surface-1 px-3 py-3 sm:px-5 sm:py-4">
                <div className="metric-label flex flex-wrap items-center">
                  {RISK_LABELS[key] ?? titleize(key)}
                  <InfoTooltip metricKey={key} />
                </div>
                <div className="mt-1.5 font-mono text-lg font-medium text-ink-1 sm:text-[22px]">
                  {fmtMetric(key, value)}
                </div>
              </div>
            ))}
        </div>
      )}

      {/* MCTR + Correlation row */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {analysis && <MCTRBar mctr={analysis.mctr} />}
        {correlation && <CorrelationMatrix data={correlation} />}
      </div>

      {/* Efficient Frontier + Concentration row */}
      <div className="grid grid-cols-1 gap-6 lg:grid-cols-2">
        {profile && <EfficientFrontier frontier={profile.frontier} />}
        {profile && <ConcentrationChart concentration={profile.concentration} />}
      </div>

      {/* Quality Dashboard */}
      {analysis && profile && (
        <QualityDashboard
          holdings_quality={analysis.holdings_quality}
          portfolio_quality_score={profile.fundamentals.portfolio_quality_score ?? undefined}
          portfolio_garp_score={profile.fundamentals.portfolio_garp_score ?? undefined}
          mctr={analysis.mctr}
          internal_betas={analysis.internal_betas}
          weights={analysis.weights}
          correlation_clusters={analysis.hedging.correlation_clusters}
        />
      )}

      {/* Drawdown */}
      <div className="grid grid-cols-1 gap-6">
        {analysis && (
          <DrawdownChart
            max_drawdown_pct={analysis.risk.max_drawdown_pct ?? 0}
            max_drawdown_dollars={analysis.risk.max_drawdown_dollars ?? 0}
            recovery_days={analysis.risk.recovery_days ?? 0}
          />
        )}
      </div>

      {/* Sector scenario — "What if Technology drops 20%?" */}
      <SectorImpact holdings={holdings} />
    </div>
  );
}
