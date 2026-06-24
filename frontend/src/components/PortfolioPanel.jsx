import { useState } from "react";
import { usePortfolio } from "../context/PortfolioContext";

export default function PortfolioPanel() {
  const { holdings, loading, addHolding, removeHolding } = usePortfolio();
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

      <div className="flex-1 overflow-y-auto px-4 py-3 space-y-2">
        {loading ? (
          <p className="text-xs text-gray-400 dark:text-gray-500 mt-2">Loading…</p>
        ) : holdings.length === 0 ? (
          <p className="text-xs text-gray-400 dark:text-gray-500 mt-2">
            No holdings yet. Add stocks below.
          </p>
        ) : (
          holdings.map((h) => (
            <div
              key={h.ticker}
              className="flex items-center justify-between bg-gray-50 dark:bg-gray-800 border border-gray-200 dark:border-gray-700 rounded-xl px-3 py-2"
            >
              <div>
                <span className="font-semibold text-gray-900 dark:text-white text-sm">{h.ticker}</span>
                <span className="text-xs text-gray-500 dark:text-gray-400 ml-2">{h.shares} shares</span>
                {h.avg_cost && (
                  <span className="text-xs text-gray-400 dark:text-gray-500 ml-1">@ ${h.avg_cost}</span>
                )}
              </div>
              <button
                onClick={() => removeHolding(h.ticker)}
                className="text-gray-300 dark:text-gray-600 hover:text-red-400 text-lg leading-none ml-2 transition-colors"
              >
                ×
              </button>
            </div>
          ))
        )}
      </div>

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
