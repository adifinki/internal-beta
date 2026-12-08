/** Centralized metric labels — single source of truth. */

export const RISK_LABELS: Record<string, string> = {
  sharpe: "Sharpe ratio",
  sortino: "Sortino",
  volatility: "Volatility",
  annual_return: "Annual return",
  var_95: "VaR (95%)",
  cvar_95: "CVaR (95%)",
  max_drawdown_pct: "Max drawdown",
  max_drawdown_dollars: "Max drawdown ($)",
  recovery_days: "Recovery days",
};
