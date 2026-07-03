import { useState, useEffect } from "react";
import { getPortfolioSummary } from "../api";

function pnlColor(val) {
  if (val > 0) return "text-green-600 dark:text-green-400";
  if (val < 0) return "text-red-500 dark:text-red-400";
  return "text-gray-500 dark:text-gray-400";
}

function fmt(val, prefix = "$") {
  if (val == null) return "—";
  const abs = Math.abs(val).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
  return `${val < 0 ? "-" : ""}${prefix}${abs}`;
}

function fmtPct(val) {
  if (val == null) return "";
  return ` (${val >= 0 ? "+" : ""}${val.toFixed(2)}%)`;
}

export default function PortfolioSummaryCard() {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(null);

  useEffect(() => {
    getPortfolioSummary()
      .then(setData)
      .catch((e) => setError(e.message))
      .finally(() => setLoading(false));
  }, []);

  if (loading) {
    return (
      <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-4 space-y-3 animate-pulse">
        <div className="h-4 bg-gray-100 dark:bg-gray-800 rounded w-1/3" />
        <div className="h-8 bg-gray-100 dark:bg-gray-800 rounded w-1/2" />
        <div className="h-4 bg-gray-100 dark:bg-gray-800 rounded w-2/3" />
      </div>
    );
  }

  if (error) {
    return (
      <div className="bg-red-50 dark:bg-red-950/30 border border-red-200 dark:border-red-900 rounded-2xl p-4 text-sm text-red-600 dark:text-red-400">
        Couldn't load portfolio data: {error}
      </div>
    );
  }

  if (!data?.totals) {
    return (
      <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-4 text-sm text-gray-400">
        No holdings yet. Add stocks to your portfolio first.
      </div>
    );
  }

  const { totals, holdings } = data;
  const dailyUp = totals.daily_pnl >= 0;

  return (
    <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl overflow-hidden">
      {/* Header totals */}
      <div className="px-4 pt-4 pb-3 border-b border-gray-100 dark:border-gray-800">
        <p className="text-xs text-gray-400 dark:text-gray-500 mb-1">Portfolio value</p>
        <p className="text-2xl font-semibold text-gray-900 dark:text-white">
          {fmt(totals.portfolio_value)}
        </p>
        <div className="flex items-center gap-3 mt-1 flex-wrap">
          <span className={`text-sm font-medium ${pnlColor(totals.daily_pnl)}`}>
            {dailyUp ? "▲" : "▼"} {fmt(Math.abs(totals.daily_pnl))}{fmtPct(totals.daily_pnl_pct)} today
          </span>
          {totals.unrealized_pnl != null && (
            <span className={`text-xs ${pnlColor(totals.unrealized_pnl)}`}>
              {totals.unrealized_pnl >= 0 ? "+" : ""}{fmt(totals.unrealized_pnl)}{fmtPct(totals.unrealized_pnl_pct)} total unrealized
            </span>
          )}
        </div>
        {totals.unrealized_pnl == null && (
          <p className="text-xs text-gray-400 dark:text-gray-500 mt-1">
            Add avg cost to your holdings to see total unrealized P&L.
          </p>
        )}
      </div>

      {/* Per-stock rows */}
      <div className="divide-y divide-gray-100 dark:divide-gray-800">
        {holdings.map((h) => (
          <div key={h.ticker} className="flex items-center px-4 py-2.5 gap-3">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-sm font-medium text-gray-900 dark:text-white">{h.ticker}</span>
                <span className="text-xs text-gray-400 dark:text-gray-500 truncate hidden sm:block">{h.name}</span>
              </div>
              <p className="text-xs text-gray-400 dark:text-gray-500">
                {h.shares} shares · avg {h.avg_cost != null ? `$${h.avg_cost}` : "—"}
              </p>
            </div>

            <div className="text-right shrink-0">
              <p className="text-sm font-medium text-gray-900 dark:text-white">${h.current_price}</p>
              <p className={`text-xs font-medium ${pnlColor(h.daily_change)}`}>
                {h.daily_change >= 0 ? "+" : ""}{h.daily_change.toFixed(2)} ({h.daily_change_pct >= 0 ? "+" : ""}{h.daily_change_pct.toFixed(2)}%)
              </p>
            </div>

            <div className="text-right shrink-0 min-w-[72px]">
              <p className="text-sm text-gray-700 dark:text-gray-300">{fmt(h.value)}</p>
              {h.unrealized_pnl != null && (
                <p className={`text-xs ${pnlColor(h.unrealized_pnl)}`}>
                  {h.unrealized_pnl >= 0 ? "+" : ""}{fmt(h.unrealized_pnl)}
                </p>
              )}
            </div>
          </div>
        ))}
      </div>

      <p className="px-4 py-2 text-xs text-gray-400 dark:text-gray-500 italic border-t border-gray-100 dark:border-gray-800">
        Prices from Yahoo Finance · daily change vs previous close · not financial advice
      </p>
    </div>
  );
}
