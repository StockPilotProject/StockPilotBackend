import { useState, useEffect } from "react";
import { getPortfolioSummary } from "../api";

function pnlStyle(val) {
  if (val > 0) return "var(--positive)";
  if (val < 0) return "var(--negative)";
  return "var(--text-muted)";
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
      <div
        className="rounded-2xl p-4 space-y-3 animate-pulse"
        style={{ background: "var(--surface)", border: "1px solid var(--border)" }}
      >
        <div className="h-3 rounded-full w-1/4" style={{ background: "var(--surface-3)" }} />
        <div className="h-7 rounded-full w-1/2" style={{ background: "var(--surface-3)" }} />
        <div className="h-3 rounded-full w-2/3" style={{ background: "var(--surface-2)" }} />
      </div>
    );
  }

  if (error) {
    return (
      <div
        className="rounded-2xl p-4 text-sm"
        style={{
          background: "var(--negative-dim)",
          border: "1px solid rgba(248,113,113,0.2)",
          color: "var(--negative)",
        }}
      >
        Couldn't load portfolio data: {error}
      </div>
    );
  }

  if (!data?.totals) {
    return (
      <div
        className="rounded-2xl p-4 text-sm"
        style={{ background: "var(--surface)", border: "1px solid var(--border)", color: "var(--text-muted)" }}
      >
        No holdings yet. Add stocks to your portfolio first.
      </div>
    );
  }

  const { totals, holdings } = data;
  const dailyUp = totals.daily_pnl >= 0;

  return (
    <div className="rounded-2xl overflow-hidden bg-white/5 border border-white/10 backdrop-blur-md shadow-xl">
      {/* Totals header */}
      <div className="px-4 pt-4 pb-3 border-b" style={{ borderColor: "var(--border-subtle)" }}>
        <p className="text-xs mb-1" style={{ color: "var(--text-faint)" }}>Portfolio value</p>
        <p className="text-2xl font-semibold font-mono" style={{ color: "var(--text)" }}>
          {fmt(totals.portfolio_value)}
        </p>
        <div className="flex items-center gap-3 mt-1.5 flex-wrap">
          <span className="text-sm font-medium font-mono" style={{ color: pnlStyle(totals.daily_pnl) }}>
            {dailyUp ? "▲" : "▼"} {fmt(Math.abs(totals.daily_pnl))}{fmtPct(totals.daily_pnl_pct)} today
          </span>
          {totals.unrealized_pnl != null && (
            <span className="text-xs font-mono" style={{ color: pnlStyle(totals.unrealized_pnl) }}>
              {totals.unrealized_pnl >= 0 ? "+" : ""}{fmt(totals.unrealized_pnl)}{fmtPct(totals.unrealized_pnl_pct)} unrealized
            </span>
          )}
        </div>
        {totals.unrealized_pnl == null && (
          <p className="text-xs mt-1" style={{ color: "var(--text-faint)" }}>
            Add avg cost to see total unrealized P&L.
          </p>
        )}
      </div>

      {/* Per-stock rows */}
      <div>
        {holdings.map((h, i) => (
          <div
            key={h.ticker}
            className="flex items-center px-4 py-2.5 gap-3"
            style={i > 0 ? { borderTop: "1px solid var(--border-subtle)" } : undefined}
          >
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2">
                <span className="text-sm font-medium font-mono" style={{ color: "var(--text)" }}>{h.ticker}</span>
                <span className="text-xs truncate hidden sm:block" style={{ color: "var(--text-faint)" }}>{h.name}</span>
              </div>
              <p className="text-xs" style={{ color: "var(--text-faint)" }}>
                {h.shares} shares{h.avg_cost != null ? ` · avg $${h.avg_cost}` : ""}
              </p>
            </div>

            <div className="text-right shrink-0">
              <p className="text-sm font-medium font-mono" style={{ color: "var(--text)" }}>${h.current_price}</p>
              <p className="text-xs font-mono" style={{ color: pnlStyle(h.daily_change) }}>
                {h.daily_change >= 0 ? "+" : ""}{h.daily_change.toFixed(2)} ({h.daily_change_pct >= 0 ? "+" : ""}{h.daily_change_pct.toFixed(2)}%)
              </p>
            </div>

            <div className="text-right shrink-0 min-w-[72px]">
              <p className="text-sm font-mono" style={{ color: "var(--text-muted)" }}>{fmt(h.value)}</p>
              {h.unrealized_pnl != null && (
                <p className="text-xs font-mono" style={{ color: pnlStyle(h.unrealized_pnl) }}>
                  {h.unrealized_pnl >= 0 ? "+" : ""}{fmt(h.unrealized_pnl)}
                </p>
              )}
            </div>
          </div>
        ))}
      </div>

      <p
        className="px-4 py-2 text-xs italic border-t"
        style={{ borderColor: "var(--border-subtle)", color: "var(--text-faint)" }}
      >
        Prices from Yahoo Finance · daily change vs previous close · not financial advice
      </p>
    </div>
  );
}
