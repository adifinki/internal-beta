import { useQuery } from "@tanstack/react-query";
import { getFundCategory, isDataProviderBusy } from "../../api/client";
import type {
  FundCategory,
  FundCurrency,
  IsraeliFund,
  SelectionBreakdown,
} from "../../api/client";
import DataProviderBusy from "../DataProviderBusy";
import { fmtDollar, fmtNum } from "../../utils/format";

export const FUND_CATEGORIES: FundCategory[] = ["pension", "kupat_gemel_lehashkaa", "keren_hishtalmut"];

const CATEGORY_INFO: Record<FundCategory, { label: string; hebrew: string; blurb: string }> = {
  pension: {
    label: "Pension",
    hebrew: "קרן פנסיה",
    blurb: "Comprehensive or supplementary pension fund.",
  },
  kupat_gemel_lehashkaa: {
    label: "Kupat Gemel LeHashkaa",
    hebrew: "קופת גמל להשקעה",
    blurb: "Investment provident fund, withdrawable any time.",
  },
  keren_hishtalmut: {
    label: "Keren Hishtalmut",
    hebrew: "קרן השתלמות",
    blurb: "Study fund, usually liquid after six years.",
  },
};

export interface FundSlotState {
  company: string;
  fundId: number | null;
  amount: string;
  currency: FundCurrency;
}

export const EMPTY_FUND_SLOT: FundSlotState = { company: "", fundId: null, amount: "", currency: "ILS" };

interface Props {
  slots: Record<FundCategory, FundSlotState>;
  onChange: (category: FundCategory, slot: FundSlotState) => void;
  breakdowns: SelectionBreakdown[];
  missing: { category: FundCategory; fund_id: number }[];
  holdingsError: unknown;
  holdingsLoading: boolean;
  onRetryHoldings: () => void;
}

/** "+6.05%" / "−1.20%" for a figure already in percent. */
function pctFigure(value: number | null | undefined, signed = false): string {
  if (value == null || !isFinite(value)) return "-";
  const text = `${fmtNum(value, 2)}%`;
  return signed && value > 0 ? `+${text}` : text;
}

function monthLabel(period: string): string {
  const [y, m] = period.split("-").map(Number);
  if (!y || !m) return period;
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleString("en-US", { month: "short", year: "numeric", timeZone: "UTC" });
}

const fieldClass =
  "w-full rounded-lg border border-line bg-surface-2 px-3 py-2.5 text-sm text-ink-1 outline-none transition-colors focus:border-ink-4/60 focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50";

function Stat({ label, value, tone }: { label: string; value: string; tone?: "gain" | "loss" }) {
  const color = tone === "gain" ? "text-gain" : tone === "loss" ? "text-loss" : "text-ink-1";
  return (
    <div className="min-w-0">
      <div className="metric-label">{label}</div>
      <div className={`mt-0.5 font-mono text-sm tabular-nums ${color}`}>{value}</div>
    </div>
  );
}

function returnTone(value: number | null): "gain" | "loss" | undefined {
  if (value == null) return undefined;
  return value > 0 ? "gain" : value < 0 ? "loss" : undefined;
}

const SLICE_COLORS = ["rgb(var(--accent))", "rgb(var(--gain))", "rgb(var(--ink-4))"];

function AllocationBar({ fund, breakdown }: { fund: IsraeliFund; breakdown?: SelectionBreakdown }) {
  const total = fund.allocation.reduce((s, a) => s + a.fraction, 0) || 1;
  return (
    <div>
      <div className="flex h-2 overflow-hidden rounded-full bg-surface-3" aria-hidden="true">
        {fund.allocation.map((a, i) => (
          <div
            key={a.label}
            style={{ width: `${(a.fraction / total) * 100}%`, background: a.proxy_ticker ? SLICE_COLORS[i % 2] : SLICE_COLORS[2] }}
          />
        ))}
      </div>
      <ul className="mt-2 space-y-1.5 text-xs">
        {fund.allocation.map((a, i) => {
          const part = breakdown?.slices.find((s) => s.label === a.label);
          return (
            <li key={a.label} className="flex flex-wrap items-baseline justify-between gap-x-3 gap-y-0.5">
              <span className="flex items-center gap-2 text-ink-2">
                <span
                  className="inline-block h-2 w-2 shrink-0 rounded-full"
                  style={{ background: a.proxy_ticker ? SLICE_COLORS[i % 2] : SLICE_COLORS[2] }}
                />
                {a.label}
                <span className="font-mono tabular-nums text-ink-3">{fmtNum(a.fraction * 100, 1)}%</span>
              </span>
              <span className="font-mono tabular-nums text-ink-3">
                {a.proxy_ticker ? (
                  <>
                    as <span className="font-semibold text-ink-1">{a.proxy_ticker}</span>
                    {part && (part.shares != null
                      ? ` · ${fmtNum(part.shares, 2)} sh · ${fmtDollar(part.amount_usd)}`
                      : ` · no price now, not counted`)}
                  </>
                ) : (
                  <>not counted as stocks{part && ` · ${fmtDollar(part.amount_usd)}`}</>
                )}
              </span>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function FundSlot({
  category,
  slot,
  onChange,
  breakdown,
  isMissing,
}: {
  category: FundCategory;
  slot: FundSlotState;
  onChange: (slot: FundSlotState) => void;
  breakdown?: SelectionBreakdown;
  isMissing: boolean;
}) {
  const info = CATEGORY_INFO[category];
  const query = useQuery({
    queryKey: ["fundCategory", category],
    queryFn: () => getFundCategory(category),
    staleTime: 1000 * 60 * 60,
  });

  const companies = query.data?.companies ?? [];
  const company = companies.find((c) => c.company === slot.company);
  const fund = company?.funds.find((f) => f.fund_id === slot.fundId);
  const ids = `fund-${category}`;

  return (
    <section className="glass-card" aria-labelledby={`${ids}-title`}>
      <div className="mb-4 flex flex-wrap items-baseline justify-between gap-x-3 gap-y-1">
        <h2 id={`${ids}-title`} className="section-title !mb-0">
          {info.label}{" "}
          <span lang="he" dir="rtl" className="font-normal text-ink-3">{info.hebrew}</span>
        </h2>
        <p className="text-xs text-ink-3">{info.blurb}</p>
      </div>

      {query.isError ? (
        isDataProviderBusy(query.error) ? (
          <DataProviderBusy retrying={query.isFetching} onRetry={() => void query.refetch()} compact />
        ) : (
          <p role="alert" className="text-sm text-loss">
            Couldn't load the {info.label} funds.{" "}
            <button type="button" onClick={() => void query.refetch()} className="underline hover:text-ink-1">
              Try again
            </button>
          </p>
        )
      ) : (
        <div className="grid gap-3 md:grid-cols-[minmax(0,1fr)_minmax(0,1.4fr)_minmax(0,0.9fr)]">
          <div>
            <label htmlFor={`${ids}-company`} className="metric-label mb-1.5 block">Company</label>
            <select
              id={`${ids}-company`}
              dir="auto"
              value={slot.company}
              disabled={query.isLoading}
              onChange={(e) => onChange({ ...slot, company: e.target.value, fundId: null })}
              className={fieldClass}
            >
              <option value="">{query.isLoading ? "Loading companies…" : "Select company"}</option>
              {companies.map((c) => (
                <option key={c.company} value={c.company}>{c.company}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor={`${ids}-track`} className="metric-label mb-1.5 block">Track</label>
            <select
              id={`${ids}-track`}
              dir="auto"
              value={slot.fundId ?? ""}
              disabled={!company}
              onChange={(e) => onChange({ ...slot, fundId: e.target.value ? Number(e.target.value) : null })}
              className={fieldClass}
            >
              <option value="">Select track</option>
              {company?.funds.map((f) => (
                <option key={f.fund_id} value={f.fund_id}>{f.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label htmlFor={`${ids}-amount`} className="metric-label mb-1.5 block">Balance</label>
            <div className="flex">
              <input
                id={`${ids}-amount`}
                type="number"
                inputMode="decimal"
                min={0}
                placeholder="0"
                value={slot.amount}
                onChange={(e) => onChange({ ...slot, amount: e.target.value })}
                className={`${fieldClass} rounded-r-none font-mono tabular-nums [appearance:textfield] [&::-webkit-inner-spin-button]:appearance-none [&::-webkit-outer-spin-button]:appearance-none`}
              />
              <div role="radiogroup" aria-label="Currency" className="flex shrink-0 rounded-r-lg border border-l-0 border-line bg-surface-1">
                {(["ILS", "USD"] as const).map((c) => (
                  <button
                    key={c}
                    type="button"
                    role="radio"
                    aria-checked={slot.currency === c}
                    onClick={() => onChange({ ...slot, currency: c })}
                    className={`px-2.5 text-sm transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent ${
                      slot.currency === c ? "bg-surface-3 text-ink-1" : "text-ink-3 hover:text-ink-2"
                    } ${c === "USD" ? "rounded-r-lg" : ""}`}
                  >
                    {c === "ILS" ? "₪" : "$"}
                  </button>
                ))}
              </div>
            </div>
          </div>
        </div>
      )}

      {isMissing && (
        <p role="alert" className="mt-3 text-xs text-caution">
          This track is not in the latest report (closed or merged). Pick your track again.
        </p>
      )}

      {fund && (
        <div className="mt-5 space-y-5 border-t border-line pt-4">
          <div className="grid grid-cols-2 gap-x-4 gap-y-3 sm:grid-cols-3 lg:grid-cols-6">
            <Stat label="Fee on balance" value={pctFigure(fund.management_fee_pct)} />
            <Stat label="Fee on deposits" value={pctFigure(fund.deposit_fee_pct)} />
            <Stat label="Return this year" value={pctFigure(fund.ytd_return_pct, true)} tone={returnTone(fund.ytd_return_pct)} />
            <Stat label="3y, a year" value={pctFigure(fund.return_3y_annual_pct, true)} tone={returnTone(fund.return_3y_annual_pct)} />
            <Stat label="5y, a year" value={pctFigure(fund.return_5y_annual_pct, true)} tone={returnTone(fund.return_5y_annual_pct)} />
            <Stat
              label="Track size"
              value={fund.total_assets_ils_m == null ? "-" : `₪${fmtNum(fund.total_assets_ils_m >= 1000 ? fund.total_assets_ils_m / 1000 : fund.total_assets_ils_m, 1)}${fund.total_assets_ils_m >= 1000 ? "B" : "M"}`}
            />
          </div>

          <div>
            <div className="mb-2 flex flex-wrap items-baseline justify-between gap-x-3">
              <h3 className="text-[13px] font-medium text-ink-2">How it counts in your portfolio</h3>
              <span className="text-[11px] text-ink-3">
                Stocks {pctFigure(fund.stock_exposure_pct)} · abroad {pctFigure(fund.foreign_exposure_pct)} · report of{" "}
                {monthLabel(fund.report_period)}
              </span>
            </div>
            <AllocationBar fund={fund} breakdown={breakdown} />
          </div>

          {breakdown && (
            <p className="text-xs text-ink-3">
              {breakdown.currency === "ILS" && breakdown.usd_ils_rate
                ? `₪${fmtNum(breakdown.amount, 0)} is ${fmtDollar(breakdown.amount_usd)} at ${fmtNum(breakdown.usd_ils_rate, 3)} ₪/$. `
                : ""}
              <span className="text-ink-2">{fmtDollar(breakdown.counted_usd)}</span> of it is added to your holdings as ETFs;
              the other {fmtDollar(Math.max(0, breakdown.amount_usd - breakdown.counted_usd))} is bonds, cash and other assets, which the
              stock analysis leaves out.
            </p>
          )}
        </div>
      )}
    </section>
  );
}

export default function FundsInput({
  slots,
  onChange,
  breakdowns,
  missing,
  holdingsError,
  holdingsLoading,
  onRetryHoldings,
}: Props) {
  const busy = holdingsError != null && isDataProviderBusy(holdingsError);
  return (
    <div className="space-y-4">
      <p className="max-w-3xl text-sm text-ink-3">
        Add your Israeli long-term savings so their stock exposure counts with the rest of your portfolio. Each track's
        stocks are added as ETFs (abroad as ACWI, or SPY / QQQ for index tracks; Israel as EIS) and show up in My
        portfolio and Analysis with a "via fund" tag.
      </p>

      {holdingsLoading && (
        <p role="status" className="text-xs text-ink-3">Updating fund holdings…</p>
      )}
      {busy && <DataProviderBusy retrying={holdingsLoading} onRetry={onRetryHoldings} compact />}
      {holdingsError != null && !busy && (
        <p role="alert" className="glass-card py-2 text-sm text-loss">
          Couldn't turn your funds into holdings, so they are not in your portfolio right now.{" "}
          <button type="button" onClick={onRetryHoldings} className="underline hover:text-ink-1">Try again</button>
        </p>
      )}

      {FUND_CATEGORIES.map((category) => (
        <FundSlot
          key={category}
          category={category}
          slot={slots[category]}
          onChange={(slot) => onChange(category, slot)}
          breakdown={breakdowns.find((b) => b.category === category && b.fund_id === slots[category].fundId)}
          isMissing={missing.some((m) => m.category === category && m.fund_id === slots[category].fundId)}
        />
      ))}

      <p className="text-[11px] leading-relaxed text-ink-3">
        Source: Gemel-Net and Pensia-Net, Israel Ministry of Finance (data.gov.il), each track's latest monthly report.
        Returns are nominal, before management fees; 3y and 5y are average yearly returns. Funds report stocks and
        foreign exposure but not which stocks are abroad, so the Israel / abroad split is an estimate: the stocks are
        taken to be as foreign as the whole track (exact for stock and index tracks). Balances stay in this browser only.
      </p>
    </div>
  );
}
