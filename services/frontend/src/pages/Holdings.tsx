import { Fragment, useMemo, useState } from "react";
import { useQueries, useQuery } from "@tanstack/react-query";
import type { Holding } from "../api/client";
import { getTickerInfo, getCorrelation } from "../api/client";
import { EmptyState } from "../components/States/States";
import { fmtDollar, fmtDollarCompact, fmtPct, fmtNum } from "../utils/format";

interface Props {
  holdings: Holding[];
  onEditHoldings: () => void;
  sources?: Record<string, { manual: number; funds: { label: string; shares: number }[] }>;
}

const COLORS = [
  "#5b8def", "#d4a574", "#7c8cc8", "#4a9e6d", "#c77dba",
  "#e8917a", "#5bbfbf", "#d4d46a", "#a0a0a0", "#e06c75",
  "#98c379", "#e5c07b", "#61afef", "#c678dd", "#56b6c2",
];

function n(v: unknown): number | null {
  if (v == null) return null;
  const x = Number(v);
  return isFinite(x) ? x : null;
}

// SVG donut chart — filled arc wedges with gaps
function DonutChart({ slices, total, size = 240, hovered, onHover }: {
  slices: { ticker: string; value: number; color: string }[];
  total: number;
  size?: number;
  hovered: string | null;
  onHover: (ticker: string | null) => void;
}) {
  const cx = size / 2;
  const cy = size / 2;
  const outerR = size / 2 - 8;
  const innerR = outerR - 32;
  const gapDeg = slices.length > 1 ? 1.5 : 0; // gap between slices in degrees

  const toRad = (deg: number) => (deg * Math.PI) / 180;

  let cumAngle = -90;
  const wedges = slices.map((s) => {
    const pct = s.value / total;
    const fullAngle = pct * 360;
    const angle = Math.max(fullAngle - gapDeg, 0.5); // leave gap, min 0.5deg visible
    const start = cumAngle + gapDeg / 2;
    cumAngle += fullAngle;
    const end = start + angle;

    const s1 = toRad(start), e1 = toRad(end);
    const ox1 = cx + outerR * Math.cos(s1), oy1 = cy + outerR * Math.sin(s1);
    const ox2 = cx + outerR * Math.cos(e1), oy2 = cy + outerR * Math.sin(e1);
    const ix1 = cx + innerR * Math.cos(e1), iy1 = cy + innerR * Math.sin(e1);
    const ix2 = cx + innerR * Math.cos(s1), iy2 = cy + innerR * Math.sin(s1);
    const large = angle > 180 ? 1 : 0;

    const d = [
      `M ${ox1} ${oy1}`,
      `A ${outerR} ${outerR} 0 ${large} 1 ${ox2} ${oy2}`,
      `L ${ix1} ${iy1}`,
      `A ${innerR} ${innerR} 0 ${large} 0 ${ix2} ${iy2}`,
      "Z",
    ].join(" ");

    return { ...s, pct, d };
  });

  return (
    <svg width={size} height={size} viewBox={`0 0 ${size} ${size}`}>
      <defs>
        {wedges.map((w) => (
          <linearGradient key={`g-${w.ticker}`} id={`grad-${w.ticker}`} x1="0%" y1="0%" x2="100%" y2="100%">
            <stop offset="0%" stopColor={w.color} stopOpacity={0.95} />
            <stop offset="100%" stopColor={w.color} stopOpacity={0.65} />
          </linearGradient>
        ))}
      </defs>

      {/* Subtle inner shadow ring */}
      <circle cx={cx} cy={cy} r={innerR + 1} fill="none" stroke="rgba(0,0,0,0.3)" strokeWidth={1} />

      {/* Wedges */}
      {wedges.map((w) => {
        const dimmed = hovered != null && hovered !== w.ticker;
        return (
          <path
            key={w.ticker}
            d={w.d}
            fill={`url(#grad-${w.ticker})`}
            className="transition-opacity duration-200 cursor-pointer"
            style={{
              opacity: dimmed ? 0.3 : 1,
              filter: dimmed ? "none" : "drop-shadow(0 1px 3px rgba(0,0,0,0.3))",
            }}
            onMouseEnter={() => onHover(w.ticker)}
            onMouseLeave={() => onHover(null)}
          >
            <title>{w.ticker} {fmtDollarCompact(w.value)} ({(w.pct * 100).toFixed(1)}%)</title>
          </path>
        );
      })}

      {/* Center circle (dark background for text) */}
      <circle cx={cx} cy={cy} r={innerR - 2} fill="#161a20" />
      <circle cx={cx} cy={cy} r={innerR - 2} fill="none" stroke="rgba(255,255,255,0.03)" strokeWidth={1} />

      {/* Center text */}
      <text x={cx} y={cy - 10} textAnchor="middle" fill="#8a94a3" fontSize={12}>
        Total value
      </text>
      <text x={cx} y={cy + 14} textAnchor="middle" fill="#ecf0f5" fontSize={26} fontWeight={600} fontFamily="IBM Plex Mono, ui-monospace, monospace">
        {fmtDollarCompact(total)}
      </text>
    </svg>
  );
}

export default function Holdings({ holdings, sources, onEditHoldings }: Props) {
  const [expandedTicker, setExpandedTicker] = useState<string | null>(null);
  const [hoveredTicker, setHoveredTicker] = useState<string | null>(null);

  const tickers = holdings.map((h) => h.ticker);
  const correlationQuery = useQuery({
    queryKey: ["correlation", tickers],
    queryFn: () => getCorrelation(tickers),
    enabled: tickers.length >= 2,
    staleTime: 1000 * 60 * 5,
  });
  const excludedTickers = new Set(correlationQuery.data?.excluded_tickers ?? []);

  const infoQueries = useQueries({
    queries: holdings.map((h) => ({
      queryKey: ["tickerInfo", h.ticker],
      queryFn: () => getTickerInfo(h.ticker),
      staleTime: 1000 * 60 * 60,
    })),
  });

  // Build enriched rows
  const rawRows = holdings.map((h, i) => {
    const info = infoQueries[i]?.data as Record<string, unknown> | undefined;
    const price = n(info?.currentPrice ?? info?.regularMarketPrice ?? info?.navPrice ?? info?.previousClose);
    const value = price != null ? price * h.shares : null;
    return { ...h, info, price, value, loading: infoQueries[i]?.isLoading ?? true };
  });

  // Sort by value descending — useMemo must be called before any early returns
  const rows = useMemo(
    () => [...rawRows].sort((a, b) => (b.value ?? 0) - (a.value ?? 0)),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [JSON.stringify(rawRows.map((r) => [r.ticker, r.value]))],
  );

  if (holdings.length === 0) {
    return (
      <EmptyState
        title="Start with what you own"
        body="Search a ticker above, enter how many shares you hold and press Add. Your holdings stay in the link, so you can bookmark or share it."
        action={{ label: "Add a holding", onClick: onEditHoldings }}
      />
    );
  }

  const totalValue = rows.reduce((sum, r) => sum + (r.value ?? 0), 0);
  const allLoaded = rows.every((r) => !r.loading);

  // Donut slices — sorted, with colors assigned after sort
  const slices = rows
    .filter((r) => (r.value ?? 0) > 0)
    .map((r, i) => ({ ticker: r.ticker, value: r.value ?? 0, color: COLORS[i % COLORS.length] }));

  // Color lookup by ticker (based on sorted order)
  const colorMap: Record<string, string> = {};
  slices.forEach((s, i) => { colorMap[s.ticker] = COLORS[i % COLORS.length]; });

  return (
    <div className="space-y-6">
      {/* Summary card with donut */}
      <div className="glass-card">
        <div className="flex flex-col items-center gap-6 sm:flex-row sm:justify-center">
          {/* Donut */}
          <div className="shrink-0">
            {allLoaded && totalValue > 0 ? (
              <DonutChart slices={slices} total={totalValue} hovered={hoveredTicker} onHover={setHoveredTicker} />
            ) : (
              <div className="flex h-[220px] w-[220px] items-center justify-center">
                <svg className="h-6 w-6 animate-spin text-ink-3" viewBox="0 0 24 24" fill="none">
                  <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="3" />
                  <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
                </svg>
              </div>
            )}
          </div>

          {/* Legend: left column = 1..half, right column = half+1..N */}
          <div className="flex flex-col gap-3">
            <div className="text-xs font-medium text-ink-3">
              {holdings.length} holding{holdings.length !== 1 ? "s" : ""}
            </div>
            <div className="flex gap-8 sm:gap-20">
              {[slices.slice(0, Math.ceil(slices.length / 2)), slices.slice(Math.ceil(slices.length / 2))].map((col, ci) => (
                <div key={ci} className="flex flex-col gap-1.5">
                  {col.map((s, si) => {
                    const idx = ci === 0 ? si + 1 : Math.ceil(slices.length / 2) + si + 1;
                    const dimmed = hoveredTicker != null && hoveredTicker !== s.ticker;
                    return (
                      <div key={s.ticker} className="flex items-center gap-1.5 text-[12px]">
                        <span className="w-4 text-right font-mono text-[11px] text-ink-3">{idx}</span>
                        <span
                          className="inline-flex items-center gap-1.5 cursor-pointer transition-opacity duration-200"
                          style={{ opacity: dimmed ? 0.3 : 1 }}
                          onMouseEnter={() => setHoveredTicker(s.ticker)}
                          onMouseLeave={() => setHoveredTicker(null)}
                        >
                          <span className="inline-block h-2.5 w-2.5 rounded-full shrink-0" style={{ backgroundColor: s.color }} />
                          <span className="font-mono font-semibold text-ink-1">{s.ticker}</span>
                          <span className="text-ink-3">{fmtDollarCompact(s.value)}</span>
                          <span className="text-ink-3">{fmtPct(s.value / totalValue, 1)}</span>
                        </span>
                      </div>
                    );
                  })}
                </div>
              ))}
            </div>
          </div>
        </div>
      </div>

      {/* Holdings table — sorted by value desc */}
      <div className="glass-card">
        <h2 className="section-title mb-3">Positions</h2>
        {excludedTickers.size > 0 && (
          <div className="mb-3 rounded-xl border border-amber-500/20 bg-amber-950/10 px-4 py-2.5 text-xs text-ink-2">
            <span className="font-medium text-amber-300">Excluded from analysis: </span>
            {[...excludedTickers].join(", ")} - Yahoo Finance has no price history for these symbols. They appear in your portfolio but won't affect correlation, risk, or optimization results. Try searching for an equivalent ticker listed on a major exchange (e.g. <span className="font-mono text-ink-2">BRK-B</span> instead of <span className="font-mono text-ink-2">BRKB.VI</span>).
          </div>
        )}
        <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="border-b border-line text-[11px] font-medium tracking-wider text-ink-3">
              <th className="pb-2 text-left font-medium">Stock</th>
              <th className="hidden pb-2 text-right font-medium sm:table-cell">Price</th>
              <th className="pb-2 text-right font-medium">Shares</th>
              <th className="pb-2 text-right font-medium">Value</th>
              <th className="pb-2 text-right font-medium">Weight</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => {
              const pct = totalValue > 0 ? (r.value ?? 0) / totalValue : 0;
              const isExpanded = expandedTicker === r.ticker;
              const name = (r.info?.shortName ?? r.info?.longName ?? "") as string;
              const color = colorMap[r.ticker] ?? COLORS[0];

              return (
                <Fragment key={r.ticker}>
                  <tr
                    className={`border-b border-line cursor-pointer transition-colors hover:bg-surface-2 ${isExpanded ? "bg-surface-2" : ""}`}
                    onClick={() => setExpandedTicker(isExpanded ? null : r.ticker)}
                  >
                    <td className="py-3">
                      <div className="flex items-center gap-2">
                        <div className="h-2.5 w-2.5 rounded-full shrink-0" style={{ backgroundColor: color }} />
                        <div className="flex flex-wrap items-center gap-x-1.5">
                          <span className="font-mono font-semibold text-ink-1">{r.ticker}</span>
                          <span className="w-full font-mono text-xs text-ink-3 sm:hidden">{r.loading ? "..." : fmtDollar(r.price)}</span>
                          {name && <span className="ml-1 hidden text-xs text-ink-3 sm:inline">{name}</span>}
                          {excludedTickers.has(r.ticker) && (
                            <span className="rounded px-1 py-0.5 text-[11px] font-medium bg-amber-500/10 text-amber-400 border border-amber-500/20">
                              no data
                            </span>
                          )}
                          {sources?.[r.ticker]?.funds.length ? (
                            <span
                              className="whitespace-nowrap rounded border border-accent/30 bg-accent/10 px-1 py-0.5 text-[11px] font-medium text-accent"
                              title={sources[r.ticker].funds.map((f) => `${fmtNum(f.shares, 2)} shares via ${f.label}`).join("\n")}
                            >
                              via fund
                            </span>
                          ) : null}
                        </div>
                      </div>
                    </td>
                    <td className="hidden py-3 text-right font-mono text-ink-2 sm:table-cell">
                      {r.loading ? "..." : fmtDollar(r.price)}
                    </td>
                    <td className="py-3 text-right font-mono text-ink-2">
                      {fmtNum(r.shares, r.shares % 1 === 0 ? 0 : 2)}
                    </td>
                    <td className="py-3 text-right font-mono font-medium text-ink-1">
                      {r.loading ? "..." : fmtDollarCompact(r.value)}
                    </td>
                    <td className="py-3 text-right">
                      <div className="flex items-center justify-end gap-2">
                        <div className="hidden h-1.5 w-14 overflow-hidden rounded-full bg-surface-3 sm:block">
                          <div
                            className="h-full rounded-full transition-all duration-300"
                            style={{ width: `${pct * 100}%`, backgroundColor: color }}
                          />
                        </div>
                        <span className="w-10 text-right font-mono text-xs text-ink-2">
                          {fmtPct(pct, 1)}
                        </span>
                      </div>
                    </td>
                  </tr>

                  {isExpanded && r.info && (
                    <tr className="border-b border-line bg-surface-2">
                      <td colSpan={5} className="px-2 py-4 sm:px-4">
                        <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 lg:grid-cols-6">
                          <Stat label="Sector" value={(r.info.sector as string) ?? "-"} />
                          <Stat label="Industry" value={(r.info.industry as string) ?? "-"} />
                          <Stat label="Market Cap" value={fmtDollarCompact(n(r.info.marketCap))} />
                          <Stat label="P/E" value={fmtNum(n(r.info.trailingPE))} />
                          <Stat label="Fwd P/E" value={fmtNum(n(r.info.forwardPE))} />
                          <Stat label="PEG" value={fmtNum(n(r.info.trailingPegRatio))} />
                          <Stat label="Div Yield" value={fmtPct(n(r.info.dividendYield))} />
                          <Stat label="ROE" value={fmtPct(n(r.info.returnOnEquity))} />
                          <Stat label="Net Margin" value={fmtPct(n(r.info.profitMargins))} />
                          <Stat label="D/E" value={fmtNum(n(r.info.debtToEquity))} />
                          <Stat label="52w Low" value={fmtDollar(n(r.info.fiftyTwoWeekLow))} />
                          <Stat label="52w High" value={fmtDollar(n(r.info.fiftyTwoWeekHigh))} />
                        </div>
                        {(r.info.longBusinessSummary as string | undefined) && (
                          <p className="mt-3 line-clamp-3 text-xs leading-relaxed text-ink-3">
                            {r.info.longBusinessSummary as string}
                          </p>
                        )}
                      </td>
                    </tr>
                  )}
                </Fragment>
              );
            })}
          </tbody>
          {allLoaded && (
            <tfoot>
              <tr className="border-t border-ink-4/60">
                <td className="py-3 font-medium text-ink-2">Total</td>
                <td className="hidden sm:table-cell" />
                <td />
                <td className="py-3 text-right font-mono font-bold text-ink-1">{fmtDollarCompact(totalValue)}</td>
                <td />
              </tr>
            </tfoot>
          )}
        </table>
        </div>
      </div>
    </div>
  );
}

function Stat({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-lg bg-surface-2 px-3 py-2">
      <div className="text-[11px] text-ink-3">{label}</div>
      <div className="mt-0.5 font-mono text-xs text-ink-1">{value}</div>
    </div>
  );
}
