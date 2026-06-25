import { useState } from "react";
import { usePortfolio } from "../context/PortfolioContext";

function BrokerBar() {
  const { isConnected, connectedBroker, connect, sync, disconnect } = usePortfolio();
  const [busy, setBusy] = useState(false);

  async function run(fn) {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      console.error("[broker]", e);
    } finally {
      setBusy(false);
    }
  }

  if (isConnected) {
    const isRobinhood = connectedBroker.broker === "robinhood";
    const last = connectedBroker.last_synced
      ? new Date(connectedBroker.last_synced).toLocaleString([], {
          month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
        })
      : "—";
    // Robinhood is ephemeral-token: "sync" means re-authorize (redirect).
    const onSync = isRobinhood
      ? () => connect("robinhood")
      : () => run(() => sync(connectedBroker.broker));
    return (
      <div className="px-4 py-3 border-b border-gray-200 dark:border-gray-800 bg-blue-50 dark:bg-blue-950/40">
        <div className="flex items-center gap-2 mb-1">
          <span className="w-2 h-2 rounded-full bg-green-500" />
          <span className="text-xs font-semibold text-gray-700 dark:text-gray-200 capitalize">
            {connectedBroker.broker}
          </span>
          <span className="text-[10px] text-gray-400 dark:text-gray-500 ml-auto">read-only</span>
        </div>
        <p className="text-[11px] text-gray-400 dark:text-gray-500 mb-2">Last synced {last}</p>
        <div className="flex gap-2">
          <button
            onClick={onSync}
            disabled={busy}
            className="flex-1 text-xs bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg px-2 py-1.5 transition-colors"
          >
            {busy ? "Syncing…" : isRobinhood ? "Refresh from Robinhood" : "Sync now"}
          </button>
          <button
            onClick={() => run(() => disconnect(connectedBroker.broker))}
            disabled={busy}
            className="text-xs border border-gray-200 dark:border-gray-700 text-gray-500 dark:text-gray-400 hover:text-red-500 rounded-lg px-2 py-1.5 transition-colors"
          >
            Disconnect
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="px-4 py-3 border-b border-gray-200 dark:border-gray-800 space-y-2">
      <button
        onClick={() => run(() => connect("robinhood"))}
        disabled={busy}
        className="w-full flex items-center justify-center gap-2 text-xs font-semibold bg-[#00C805] hover:brightness-95 text-black rounded-lg px-3 py-2 transition disabled:opacity-50"
      >
        <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" />
        </svg>
        {busy ? "Connecting…" : "Connect Robinhood"}
      </button>
      <button
        onClick={() => run(() => connect("mock"))}
        disabled={busy}
        className="w-full text-[11px] text-gray-400 dark:text-gray-500 hover:text-gray-600 dark:hover:text-gray-300 transition"
      >
        or connect a mock broker (test)
      </button>
    </div>
  );
}

export default function PortfolioPanel() {
  const { holdings, loading, addHolding, removeHolding, isConnected } = usePortfolio();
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

      <BrokerBar />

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
