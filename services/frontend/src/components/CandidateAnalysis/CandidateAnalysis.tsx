import type { CandidateAnalysis as CandidateAnalysisData } from "../../api/client";
import InfoTooltip from "../InfoTooltip";
import { fmtMetric, fmtNum, titleize } from "../../utils/format";
import { betaCardStyle, betaVerdict, deltaColor } from "../../utils/colors";
import { RISK_LABELS } from "../../utils/labels";

interface Props {
  data: CandidateAnalysisData;
}

export default function CandidateAnalysis({ data }: Props) {
  const { risk, candidate_metrics: cm } = data;
  // Cast to a looser type so we can access nested objects safely
  const candidate_metrics = cm as Record<string, number | Record<string, number>>;
  const HIDDEN_RISK_KEYS = new Set(["var_95", "cvar_95", "sortino", "sortino_reliable"]);
  const riskKeys = Object.keys(risk.baseline).filter(
    (k) => typeof risk.baseline[k] === "number" && !HIDDEN_RISK_KEYS.has(k),
  );

  return (
    <div className="space-y-6">
      {/* Internal Beta — THE hero, first thing you see */}
      {(() => {
        const betaNum = typeof candidate_metrics.internal_beta === "number" ? candidate_metrics.internal_beta as number : null;
        const corrNum = typeof candidate_metrics.correlation_to_portfolio === "number" ? candidate_metrics.correlation_to_portfolio as number : null;
        const style = betaNum !== null ? betaCardStyle(betaNum) : { border: "border-line", bg: "bg-surface-2", text: "text-ink-3" };
        const verdict = betaNum !== null ? betaVerdict(betaNum) : "";

        return (
          <div className={`rounded-2xl border ${style.border} ${style.bg} p-6`}>
            <div className="flex flex-col gap-5 sm:flex-row sm:items-center sm:justify-between">
              <div>
                <div className="metric-label">
                  Internal beta
                  <InfoTooltip metricKey="internal_beta" />
                </div>
                <div className="mt-2 text-5xl font-semibold tracking-tight text-ink-1">
                  {betaNum !== null ? fmtNum(betaNum, 2) : "--"}
                </div>
                <div className={`mt-3 text-sm font-medium ${style.text}`}>
                  {verdict}
                </div>
              </div>
              <div className="grid grid-cols-2 gap-3">
                <div className="glass-surface px-4 py-3 text-center">
                  <div className="metric-label">Correlation</div>
                  <div className="mt-2 text-xl font-medium tracking-tight text-ink-1">
                    {corrNum !== null ? fmtNum(corrNum, 2) : "--"}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-3">
                    {corrNum !== null
                      ? corrNum < 0.3 ? "Strong diversifier"
                      : corrNum < 0.6 ? "Some diversification"
                      : corrNum < 0.8 ? "Limited diversification"
                      : "Moves in lockstep"
                      : ""}
                  </div>
                </div>
                <div className="glass-surface px-4 py-3 text-center">
                  <div className="metric-label">Marginal risk</div>
                  <div className="mt-2 text-xl font-medium tracking-tight text-ink-1">
                    {typeof candidate_metrics.mctr_contribution === "number"
                      ? fmtNum(candidate_metrics.mctr_contribution as number, 2)
                      : "--"}
                  </div>
                  <div className="mt-1 text-[11px] text-ink-3">
                    MCTR, added volatility per unit of weight
                  </div>
                </div>
              </div>
            </div>
          </div>
        );
      })()}

      {/* Risk Comparison */}
      <div className="glass-card">
        <h2 className="section-title">
          Before and after
        </h2>
        <div className="overflow-x-auto">
          <table className="w-full text-[13px] sm:text-sm">
            <thead>
              <tr className="border-b border-line text-xs text-ink-2">
                <th className="pb-2 text-left font-medium">Metric</th>
                <th className="pb-2 pl-3 text-right sm:pl-6 font-medium">Before</th>
                <th className="pb-2 pl-3 text-right sm:pl-6 font-medium">After</th>
                <th className="pb-2 pl-3 text-right sm:pl-6 font-medium">Change</th>
              </tr>
            </thead>
            <tbody>
              {riskKeys.map((key) => {
                const baseline = risk.baseline[key] ?? 0;
                const after = risk.with_candidate[key] ?? 0;
                const delta = risk.delta[key] ?? 0;
                return (
                  <tr key={key} className="border-b border-line row-hover transition-colors">
                    <td className="py-2 text-ink-2">
                      {RISK_LABELS[key] ?? titleize(key)}
                      <InfoTooltip metricKey={key} />
                    </td>
                    <td className="py-2 pl-3 text-right font-mono text-ink-2 sm:pl-6">
                      {fmtMetric(key, baseline)}
                    </td>
                    <td className="py-2 pl-3 text-right font-mono text-ink-1 sm:pl-6">
                      {fmtMetric(key, after)}
                    </td>
                    <td className={`py-2 pl-3 text-right font-mono font-semibold sm:pl-6 ${deltaColor(key, delta)}`}>
                      {delta > 0 ? "+" : ""}
                      {fmtMetric(key, delta)}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </div>

      {/* Correlation to each holding */}
      {candidate_metrics.correlation_to_each &&
        typeof candidate_metrics.correlation_to_each === "object" && (
          <div className="glass-card">
            <h2 className="section-title">
              Correlation with each holding
            </h2>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3">
              {Object.entries(
                candidate_metrics.correlation_to_each as Record<string, number>,
              ).map(([ticker, corr]) => (
                <div key={ticker} className="glass-surface p-3 text-center">
                  <div className="text-xs text-ink-2">{ticker}</div>
                  <div className="mt-1 font-mono text-lg font-semibold text-ink-1">
                    {typeof corr === "number" ? fmtNum(corr, 2) : "--"}
                  </div>
                </div>
              ))}
            </div>
          </div>
        )}

    </div>
  );
}
