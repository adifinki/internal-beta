const BASE = "";

export const DATA_PROVIDER_BUSY_MESSAGE = "The market data provider is busy. Try again in a minute.";

/** The backend answered 503/429: Yahoo Finance is throttling us. Transient. */
export class DataProviderBusyError extends Error {
  readonly retryAfterSeconds: number;

  constructor(retryAfterSeconds: number) {
    super(DATA_PROVIDER_BUSY_MESSAGE);
    this.name = "DataProviderBusyError";
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

export function isDataProviderBusy(error: unknown): error is DataProviderBusyError {
  return error instanceof DataProviderBusyError;
}

/** A failed request, carrying the server's own explanation when it gave one. */
export class ApiError extends Error {
  readonly status: number;

  constructor(status: number, message: string) {
    super(message);
    this.name = "ApiError";
    this.status = status;
  }
}

async function throwIfNotOk(res: Response): Promise<void> {
  if (res.ok) return;
  if (res.status === 503 || res.status === 429) {
    const header = Number(res.headers.get("Retry-After"));
    throw new DataProviderBusyError(Number.isFinite(header) && header > 0 ? header : 60);
  }
  // FastAPI answers {"detail": "..."}; keep that text, it says what went wrong.
  let detail = "";
  try {
    const body = (await res.json()) as { detail?: unknown };
    if (typeof body.detail === "string") detail = body.detail;
  } catch {
    // Not JSON: fall back to the status line.
  }
  const fallback = res.status >= 500
    ? `The service failed while working on this (error ${res.status}).`
    : `The request was refused (error ${res.status}).`;
  throw new ApiError(res.status, detail || fallback);
}

async function fetchJson<T>(url: string, init?: RequestInit): Promise<T> {
  const res = await fetch(url, init);
  await throwIfNotOk(res);
  return res.json() as Promise<T>;
}

// --- Types ---

export interface Holding {
  ticker: string;
  shares: number;
}

export interface PortfolioAnalysis {
  risk: Record<string, number>;
  mctr: Record<string, { mctr: number; pct_contribution: number }>;
  hedging: { portfolio_beta: number; correlation_clusters: (string | number)[][] };
  stress: Record<string, { return_pct: number; dollars: number }>;
  holdings_quality: { ticker: string; quality_score?: number; garp_score?: number; thesis_health?: Record<string, unknown> }[];
  internal_betas: Record<string, number>;
  weights: Record<string, number>;
  portfolio_value: number;
  skipped_tickers: string[];
  recommendations: Recommendation[];
}

export interface Recommendation {
  type: "add" | "trim" | "exit" | "rebalance" | "context";
  ticker: string | null;
  action: string;
  reason: string;
  evidence: Record<string, number | string | null>;
  priority: "high" | "medium" | "low";
}

export interface CandidateAnalysis {
  risk: {
    baseline: Record<string, number>;
    with_candidate: Record<string, number>;
    delta: Record<string, number>;
  };
  candidate_metrics: Record<string, unknown>;
  stress: Record<string, { baseline: Record<string, number>; with_candidate: Record<string, number> }>;
  candidate_quality: Record<string, unknown>;
  optimal_allocation: {
    optimal_shares: number;
    optimal_weight: number;
    optimal_score: number;
    reasoning: string;
    composite_breakdown: Record<string, number>;
    all_trials: { weight: number; shares: number; composite_score: number; volatility: number; sharpe: number; internal_beta: number; correlation: number }[];
  };
  effective_shares: number;
  candidate_price: number;
}

export interface PortfolioProfile {
  fundamentals: Record<string, number | null>;
  holdings_quality: { ticker: string; quality_score?: number; garp_score?: number }[];
  concentration: {
    sectors: Record<string, number>;
    countries: Record<string, number>;
    currencies: Record<string, number>;
    hhi: number;
    top_holding_pct: number;
  };
  frontier: {
    portfolio_position: { volatility: number; historical_return: number } | null;
    min_variance_point: { volatility: number; historical_return: number } | null;
    frontier_points: { volatility: number; historical_return: number }[];
    individual_holdings: { ticker: string; volatility: number; historical_return: number }[];
  };
  weights: Record<string, number>;
}

export interface CorrelationMatrix {
  matrix: Record<string, Record<string, number>>;
  tickers: string[];
  excluded_tickers: string[];
}

export interface ScreenerResult {
  ticker: string;
  quality_score: number;
  garp_score: number;
  cheap_quality_score: number;
  forward_pe: number | null;
  peg_ratio: number | null;
  sector: string | null;
}

export interface TickerSearchResult {
  symbol: string;
  name: string;
  exchange: string;
  type: string;
}

// --- API calls ---

export async function analyzePortfolio(portfolio: Holding[], period = "5y", age?: number): Promise<PortfolioAnalysis> {
  const body: Record<string, unknown> = { portfolio, period };
  if (age != null) body.age = age;
  return fetchJson(`${BASE}/api/risk/analyze-portfolio`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
}

export async function analyzeCandidate(
  portfolio: Holding[],
  candidate: { ticker: string; shares_to_add?: number },
  period = "5y",
): Promise<CandidateAnalysis> {
  return fetchJson(`${BASE}/api/risk/analyze-candidate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ portfolio, candidate, period }),
  });
}

export async function getPortfolioProfile(holdings: Holding[], period = "5y"): Promise<PortfolioProfile> {
  return fetchJson(`${BASE}/api/portfolio/profile`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ holdings, period }),
  });
}

export async function getCorrelation(tickers: string[], period = "5y"): Promise<CorrelationMatrix> {
  const params = new URLSearchParams();
  tickers.forEach((t) => params.append("tickers", t));
  params.set("period", period);
  return fetchJson(`${BASE}/api/portfolio/correlation?${params}`);
}

export async function getScreenerStream(
  limit = 20,
  minQuality = 50,
  universes: string[] = ["us"],
  onProgress?: (pct: number, phase: string) => void,
): Promise<ScreenerResult[]> {
  const params = new URLSearchParams();
  params.set("limit", String(limit));
  params.set("min_quality", String(minQuality));
  for (const u of universes) params.append("universe", u);

  const res = await fetch(`${BASE}/api/market-data/screener/cheap-quality?${params}`);
  await throwIfNotOk(res);
  if (!res.body) throw new Error("No response body");

  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  let result: ScreenerResult[] | null = null;

  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });

    // Parse SSE events from buffer
    const parts = buffer.split("\n\n");
    buffer = parts.pop() ?? "";
    for (const part of parts) {
      let eventType = "";
      let data = "";
      for (const line of part.split("\n")) {
        if (line.startsWith("event: ")) eventType = line.slice(7);
        else if (line.startsWith("data: ")) data = line.slice(6);
      }
      if (!data) continue;
      if (eventType === "progress" && onProgress) {
        const p = JSON.parse(data) as { pct: number; phase: string };
        onProgress(p.pct, p.phase);
      } else if (eventType === "result") {
        result = JSON.parse(data) as ScreenerResult[];
      }
    }
  }

  return result ?? [];
}

export interface SectorImpactResult {
  sector: string;
  sector_etf: string | null;
  scenario_move: number;
  portfolio_exposure: {
    sector_weight: number;
    portfolio_beta_to_sector: number;
    projected_portfolio_impact: number;
    projected_dollar_impact: number;
  };
  affected_holdings: {
    ticker: string;
    sector: string;
    weight: number;
    beta_to_sector_etf: number;
    projected_loss: number;
    projected_loss_dollars: number;
  }[];
  unaffected_holdings: {
    ticker: string;
    sector: string;
    weight: number;
    correlation_to_sector: number;
  }[];
}

export async function getSectorImpact(
  portfolio: Holding[],
  sector: string,
  scenarioMove: number,
  period = "5y",
): Promise<SectorImpactResult> {
  return fetchJson(`${BASE}/api/risk/sector-impact`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ portfolio, sector, scenario_move: scenarioMove, period }),
  });
}

export async function getTickerInfo(ticker: string): Promise<Record<string, unknown>> {
  return fetchJson(`${BASE}/api/market-data/tickers/${ticker}/info`);
}

export async function getBatchBeta(
  portfolio: Holding[],
  candidates: string[],
  period = "5y",
): Promise<Record<string, { internal_beta: number; correlation: number }>> {
  return fetchJson(`${BASE}/api/risk/batch-beta`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ portfolio, candidates, period }),
  });
}

export async function getRecommendations(holdings: Holding[], period = "5y"): Promise<Recommendation[]> {
  const data = await fetchJson<{ recommendations: Recommendation[] }>(`${BASE}/api/risk/recommendations`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ portfolio: holdings, period }),
  });
  return data.recommendations;
}

export async function searchTickers(q: string, signal?: AbortSignal): Promise<TickerSearchResult[]> {
  const params = new URLSearchParams({ q, limit: "5" });
  return fetchJson<TickerSearchResult[]>(`${BASE}/api/market-data/tickers/search?${params}`, { signal });
}

// --- Savings funds (Gemel-Net / Pensia-Net, via portfolio-service) ---

export type FundCategory = "pension" | "kupat_gemel_lehashkaa" | "keren_hishtalmut";
export type FundCurrency = "ILS" | "USD";

export interface AllocationSlice {
  label: string;
  /** Share of the fund's balance, 0.25 = 25%. */
  fraction: number;
  /** ETF standing in for this slice; null when it is not stocks. */
  proxy_ticker: string | null;
}

/** A fund track's latest monthly report. Percent fields are in percent (0.62 = 0.62%). */
export interface IsraeliFund {
  fund_id: number;
  name: string;
  category: FundCategory;
  classification: string;
  company: string;
  specialization: string | null;
  sub_specialization: string | null;
  report_period: string;
  total_assets_ils_m: number | null;
  management_fee_pct: number | null;
  deposit_fee_pct: number | null;
  ytd_return_pct: number | null;
  return_3y_annual_pct: number | null;
  return_5y_annual_pct: number | null;
  std_dev_pct: number | null;
  sharpe: number | null;
  stock_exposure_pct: number | null;
  foreign_exposure_pct: number | null;
  fx_exposure_pct: number | null;
  liquid_assets_pct: number | null;
  allocation: AllocationSlice[];
}

export interface FundCompany {
  company: string;
  funds: IsraeliFund[];
}

export interface FundCategoryCatalog {
  category: FundCategory;
  source: string;
  report_period: string;
  companies: FundCompany[];
}

export interface FundSelection {
  category: FundCategory;
  fund_id: number;
  amount: number;
  currency: FundCurrency;
}

export interface DerivedHolding {
  ticker: string;
  shares: number;
  source: { category: FundCategory; fund_id: number; fund_name: string; company: string };
}

export interface SliceBreakdown extends AllocationSlice {
  amount_usd: number;
  shares: number | null;
}

export interface SelectionBreakdown {
  category: FundCategory;
  fund_id: number;
  fund_name: string;
  company: string;
  report_period: string;
  amount: number;
  currency: FundCurrency;
  usd_ils_rate: number | null;
  amount_usd: number;
  slices: SliceBreakdown[];
  counted_usd: number;
}

export interface DeriveHoldingsResult {
  holdings: DerivedHolding[];
  selections: SelectionBreakdown[];
  missing: { category: FundCategory; fund_id: number }[];
}

export async function getFundCategory(category: FundCategory): Promise<FundCategoryCatalog> {
  return fetchJson(`${BASE}/api/portfolio/funds/${category}`);
}

export async function deriveFundHoldings(selections: FundSelection[]): Promise<DeriveHoldingsResult> {
  return fetchJson(`${BASE}/api/portfolio/funds/derive-holdings`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ selections }),
  });
}
