import InfoTooltip from "../InfoTooltip";
import { fmtDollar, fmtNum, fmtPct } from "../../utils/format";

interface Props {
  max_drawdown_pct: number;
  max_drawdown_dollars: number;
  recovery_days: number;
}

export default function DrawdownChart({ max_drawdown_pct, max_drawdown_dollars, recovery_days }: Props) {
  return (
    <div className="glass-card flex h-full flex-col">
      <h2 className="section-title mb-3">
        Worst drop (max drawdown)
        <InfoTooltip metricKey="drawdown_section" />
      </h2>
      <div className="grid flex-1 grid-cols-1 items-stretch gap-3 sm:grid-cols-3">
        <div className="glass-surface text-center">
          <div className="text-xs text-ink-2">
            Peak to trough <InfoTooltip metricKey="max_drawdown_pct" />
          </div>
          <div className="mt-1 font-mono text-2xl font-semibold text-loss">
            {fmtPct(max_drawdown_pct, 1)}
          </div>
        </div>
        <div className="glass-surface text-center">
          <div className="text-xs text-ink-2">
            In dollars <InfoTooltip metricKey="max_drawdown_dollars" />
          </div>
          <div className="mt-1 font-mono text-2xl font-semibold text-loss">
            {fmtDollar(-Math.abs(max_drawdown_dollars))}
          </div>
        </div>
        <div className="glass-surface text-center">
          <div className="text-xs text-ink-2">
            Time to recover <InfoTooltip metricKey="recovery_days" />
          </div>
          <div className="mt-1 font-mono text-2xl font-semibold text-ink-1">
            {recovery_days > 0 ? `${fmtNum(recovery_days, 0)} days` : "Not yet"}
          </div>
        </div>
      </div>
    </div>
  );
}
