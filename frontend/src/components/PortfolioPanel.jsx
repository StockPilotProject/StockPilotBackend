import { useState } from "react";
import { Link } from "react-router-dom";
import { usePortfolio } from "../context/PortfolioContext";

function ConnectedIndicator({ broker }) {
  return (
    <Link
      to="/brokers"
      className="flex items-center gap-2 px-4 py-2.5 border-b border-gray-200 dark:border-gray-800 bg-blue-50 dark:bg-blue-950/40 hover:bg-blue-100 dark:hover:bg-blue-950/60 transition-colors"
    >
      <span className="w-2 h-2 rounded-full bg-green-500" />
      <span className="text-xs font-medium text-gray-700 dark:text-gray-200 capitalize">
        Synced from {broker}
      </span>
      <span className="text-[10px] text-gray-400 dark:text-gray-500 ml-auto">Manage →</span>
    </Link>
  );
}

export default function PortfolioPanel() {
  const { holdings, loading, addHolding, removeHolding, isConnected, connectedBroker } = usePortfolio();
  const [ticker, setTicker] = useState("");
  const [shares, setShares] = useState("");
  const [avgCost, setAvgCost] = useState("");
  const [saving, setSaving] = useState(false);

  async function handleAdd(e) {
    e.preventDefault();
    if (!ticker || !shares) return;
    setSaving(true);
    try {
      await addHolding({
        ticker: ticker.toUpperCase().trim(),
        shares: parseFloat(shares),
        avg_cost: avgCost ? parseFloat(avgCost) : null,
      });
      setTicker("");
      setShares("");
      setAvgCost("");
    } catch (err) {
      console.error("[portfolio] add failed", err);
    } finally {
      setSaving(false);
    }
  }

  return (
    <div className="flex flex-col h-full">
      <div className="px-4 py-3 border-b border-gray-200 dark:border-gray-800">
        <h2 className="text-xs font-semibold text-gray-500 dark:text-gray-400 uppercase tracking-widest">
          Portfolio
        </h2>
      </div>

      {isConnected && <ConnectedIndicator broker={connectedBroker.broker} />}

      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-2">
        {loading ? (
          <p className="text-xs text-gray-400 dark:text-gray-500 mt-2">Loading…</p>
        ) : holdings.length === 0 ? (
          <p className="text-xs text-gray-400 dark:text-gray-500 mt-2">
            {isConnected ? "No holdings synced from broker." : "No holdings yet. Add stocks below."}
          </p>
        ) : (
          holdings.map((h) => {
            const isManual = !h.source || h.source === "manual";
            const brokerName = isManual ? null : h.source.replace("broker:", "");
            return (
              <div
                key={`${h.source || "manual"}:${h.ticker}`}
                className="flex items-center justify-between bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-xl px-3 py-2"
              >
                <div className="min-w-0">
                  <div className="flex items-center gap-1.5">
                    <span className="font-semibold text-gray-900 dark:text-white text-sm">{h.ticker}</span>
                    {isManual ? (
                      <span className="text-[9px] uppercase tracking-wide font-semibold px-1.5 py-0.5 rounded bg-gray-200 dark:bg-gray-700 text-gray-500 dark:text-gray-300">
                        Manual
                      </span>
                    ) : (
                      <span className="text-[9px] uppercase tracking-wide font-semibold px-1.5 py-0.5 rounded bg-blue-100 dark:bg-blue-900/40 text-blue-600 dark:text-blue-400">
                        {brokerName}
                      </span>
                    )}
                  </div>
                  <div>
                    <span className="text-xs text-gray-500 dark:text-gray-400">{h.shares} shares</span>
                    {h.avg_cost && (
                      <span className="text-xs text-gray-400 dark:text-gray-500 ml-1">@ ${h.avg_cost}</span>
                    )}
                  </div>
                </div>
                {isManual && (
                  <button
                    onClick={() => removeHolding(h.ticker)}
                    className="text-gray-300 dark:text-gray-600 hover:text-red-400 text-lg leading-none ml-2 transition-colors"
                  >
                    ×
                  </button>
                )}
              </div>
            );
          })
        )}
      </div>

      {isConnected && (
        <p className="px-4 pt-2 text-[11px] text-gray-400 dark:text-gray-500">
          Synced from your broker. You can still add manual holdings below.
        </p>
      )}
      <form onSubmit={handleAdd} className="px-4 py-3 border-t border-gray-200 dark:border-gray-800 space-y-2">
          <input
            className="w-full border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-900 dark:text-white rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 placeholder:text-gray-400"
            placeholder="Ticker (e.g. AAPL)"
            value={ticker}
            onChange={(e) => setTicker(e.target.value)}
          />
          <div className="flex gap-2">
            <input
              className="w-1/2 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-900 dark:text-white rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 placeholder:text-gray-400"
              placeholder="Shares"
              type="number"
              min="0"
              value={shares}
              onChange={(e) => setShares(e.target.value)}
            />
            <input
              className="w-1/2 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-900 dark:text-white rounded-xl px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 placeholder:text-gray-400"
              placeholder="Avg cost $"
              type="number"
              min="0"
              value={avgCost}
              onChange={(e) => setAvgCost(e.target.value)}
            />
          </div>
          <button
            type="submit"
            disabled={saving}
            className="w-full bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white text-sm font-medium rounded-xl px-4 py-2 transition-colors"
          >
            {saving ? "Adding…" : "Add Stock"}
          </button>
        </form>
    </div>
  );
}
