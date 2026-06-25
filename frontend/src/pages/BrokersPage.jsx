import { useState } from "react";
import { usePortfolio } from "../context/PortfolioContext";
import RobinhoodConsentModal from "../components/RobinhoodConsentModal";

const BROKERS = [
  {
    id: "robinhood",
    name: "Robinhood",
    blurb: "Sync your holdings via the official Robinhood Trading connection.",
    color: "#00C805",
    available: true,
  },
  {
    id: "fidelity",
    name: "Fidelity Investments",
    blurb: "Connect your Fidelity brokerage account.",
    color: "#368727",
    available: false,
  },
  {
    id: "coinbase",
    name: "Coinbase",
    blurb: "Connect your Coinbase account to track crypto holdings.",
    color: "#0052FF",
    available: false,
  },
];

function ComingSoonModal({ broker, onClose }) {
  if (!broker) return null;
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={onClose}>
      <div
        className="w-full max-w-sm bg-white dark:bg-gray-900 rounded-2xl shadow-xl border border-gray-200 dark:border-gray-800 p-6 text-center"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="w-12 h-12 mx-auto rounded-2xl bg-gray-100 dark:bg-gray-800 flex items-center justify-center mb-4">
          <svg className="w-6 h-6 text-gray-400" fill="none" stroke="currentColor" strokeWidth={1.8} viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z" />
          </svg>
        </div>
        <h2 className="text-base font-semibold text-gray-900 dark:text-white mb-1">{broker} — coming soon</h2>
        <p className="text-sm text-gray-500 dark:text-gray-400 mb-5">
          {broker} isn't available to connect yet. We're working on it — for now you can connect
          Robinhood or add holdings manually.
        </p>
        <button
          onClick={onClose}
          className="w-full text-sm font-medium bg-blue-600 hover:bg-blue-700 text-white rounded-xl px-4 py-2.5 transition-colors"
        >
          Got it
        </button>
      </div>
    </div>
  );
}

function BrokerCard({ broker, connectedBroker, onConnect, onRefresh, onDisconnect, busy }) {
  const isConnected = connectedBroker?.broker === broker.id;
  const last = connectedBroker?.last_synced
    ? new Date(connectedBroker.last_synced).toLocaleString([], {
        month: "short", day: "numeric", hour: "2-digit", minute: "2-digit",
      })
    : null;

  return (
    <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-5 flex flex-col">
      <div className="flex items-center gap-3 mb-3">
        <div
          className="w-10 h-10 rounded-xl flex items-center justify-center flex-shrink-0"
          style={{ backgroundColor: broker.color }}
        >
          <svg className="w-5 h-5 text-white" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" />
          </svg>
        </div>
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h3 className="text-sm font-semibold text-gray-900 dark:text-white">{broker.name}</h3>
            {isConnected && <span className="w-2 h-2 rounded-full bg-green-500" />}
            {!broker.available && (
              <span className="text-[9px] uppercase tracking-wide font-semibold px-1.5 py-0.5 rounded bg-gray-200 dark:bg-gray-700 text-gray-500 dark:text-gray-300">
                Soon
              </span>
            )}
          </div>
          {isConnected && last && (
            <p className="text-[11px] text-gray-400 dark:text-gray-500">Last synced {last}</p>
          )}
        </div>
      </div>

      <p className="text-xs text-gray-500 dark:text-gray-400 mb-4 flex-1">{broker.blurb}</p>

      {isConnected ? (
        <div className="flex gap-2">
          <button
            onClick={onRefresh}
            disabled={busy}
            className="flex-1 text-xs font-medium bg-blue-600 hover:bg-blue-700 disabled:opacity-50 text-white rounded-lg px-3 py-2 transition-colors"
          >
            {busy ? "Working…" : "Refresh"}
          </button>
          <button
            onClick={onDisconnect}
            disabled={busy}
            className="text-xs font-medium border border-gray-200 dark:border-gray-700 text-gray-500 dark:text-gray-400 hover:text-red-500 rounded-lg px-3 py-2 transition-colors"
          >
            Disconnect
          </button>
        </div>
      ) : (
        <button
          onClick={onConnect}
          disabled={busy}
          className={`w-full text-xs font-semibold rounded-lg px-3 py-2 transition disabled:opacity-50 ${
            broker.available
              ? "text-white hover:brightness-95"
              : "bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400"
          }`}
          style={broker.available ? { backgroundColor: broker.color } : undefined}
        >
          {broker.available ? "Connect" : "Coming soon"}
        </button>
      )}
    </div>
  );
}

export default function BrokersPage() {
  const { connectedBroker, connect, sync, disconnect } = usePortfolio();
  const [busy, setBusy] = useState(false);
  const [showConsent, setShowConsent] = useState(false);
  const [comingSoon, setComingSoon] = useState(null);

  async function run(fn) {
    setBusy(true);
    try {
      await fn();
    } catch (e) {
      console.error("[brokers]", e);
    } finally {
      setBusy(false);
    }
  }

  function handleConnect(broker) {
    if (!broker.available) {
      setComingSoon(broker.name);
      return;
    }
    if (broker.id === "robinhood") setShowConsent(true);
  }

  return (
    <div className="flex-1 overflow-y-auto p-6 bg-gray-50 dark:bg-gray-950">
      <h1 className="text-xl font-bold text-gray-900 dark:text-white mb-1">Stock Brokers</h1>
      <p className="text-sm text-gray-400 dark:text-gray-500 mb-6">
        Connect a brokerage to sync your holdings. Connections are read-only — we never trade.
      </p>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4 max-w-4xl">
        {BROKERS.map((b) => (
          <BrokerCard
            key={b.id}
            broker={b}
            connectedBroker={connectedBroker}
            busy={busy}
            onConnect={() => handleConnect(b)}
            onRefresh={() =>
              b.id === "robinhood" ? setShowConsent(true) : run(() => sync(b.id))
            }
            onDisconnect={() => run(() => disconnect(b.id))}
          />
        ))}
      </div>

      <RobinhoodConsentModal
        open={showConsent}
        onCancel={() => setShowConsent(false)}
        onConfirm={() => {
          setShowConsent(false);
          run(() => connect("robinhood"));
        }}
      />
      <ComingSoonModal broker={comingSoon} onClose={() => setComingSoon(null)} />
    </div>
  );
}
