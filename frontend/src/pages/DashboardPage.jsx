import { useState, useEffect } from "react";
import { usePortfolio } from "../context/PortfolioContext";
import { useAuth } from "../context/AuthContext";
import { fetchRecentEvaluations } from "../lib/db";

const stanceColors = {
  Hold:       "bg-yellow-100 dark:bg-yellow-900/30 text-yellow-700 dark:text-yellow-400",
  Sell:       "bg-red-100   dark:bg-red-900/30   text-red-700   dark:text-red-400",
  "Buy More": "bg-green-100 dark:bg-green-900/30 text-green-700 dark:text-green-400",
};

function StatCard({ label, value, sub }) {
  return (
    <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-5">
      <p className="text-xs font-semibold uppercase tracking-widest text-gray-400 dark:text-gray-500 mb-1">{label}</p>
      <p className="text-2xl font-bold text-gray-900 dark:text-white">{value}</p>
      {sub && <p className="text-xs text-gray-400 dark:text-gray-500 mt-1">{sub}</p>}
    </div>
  );
}

export default function DashboardPage() {
  const { holdings } = usePortfolio();
  const { user } = useAuth();
  const [recentEvaluations, setRecentEvaluations] = useState([]);

  useEffect(() => {
    if (!user) return;
    fetchRecentEvaluations(20)
      .then(setRecentEvaluations)
      .catch((e) => console.error("[dashboard] load evals failed", e));
  }, [user]);

  return (
    <div className="flex-1 overflow-y-auto p-6 bg-gray-50 dark:bg-gray-950">
      <h1 className="text-xl font-bold text-gray-900 dark:text-white mb-1">Dashboard</h1>
      <p className="text-sm text-gray-400 dark:text-gray-500 mb-6">
        Overview of your portfolio and recent evaluations.
      </p>

      {/* Stats row */}
      <div className="grid grid-cols-2 md:grid-cols-4 gap-4 mb-8">
        <StatCard
          label="Holdings"
          value={holdings.length}
          sub="stocks in portfolio"
        />
        <StatCard
          label="Total Shares"
          value={holdings.reduce((s, h) => s + h.shares, 0).toLocaleString()}
          sub="across all positions"
        />
        <StatCard
          label="Evaluations"
          value={recentEvaluations.length}
          sub="this session"
        />
        <StatCard
          label="Analysts"
          value="—"
          sub="configure in Analysts tab"
        />
      </div>

      {/* Portfolio table */}
      <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl mb-8">
        <div className="px-5 py-4 border-b border-gray-100 dark:border-gray-800">
          <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-300">Portfolio</h2>
        </div>
        {holdings.length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-gray-400 dark:text-gray-500">
            No holdings yet. Add stocks in the Chat tab.
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs font-semibold uppercase tracking-wider text-gray-400 dark:text-gray-500 border-b border-gray-100 dark:border-gray-800">
                <th className="px-5 py-3">Ticker</th>
                <th className="px-5 py-3">Shares</th>
                <th className="px-5 py-3">Avg Cost</th>
              </tr>
            </thead>
            <tbody>
              {holdings.map((h, i) => (
                <tr
                  key={i}
                  className="border-b border-gray-50 dark:border-gray-800 last:border-0 hover:bg-gray-50 dark:hover:bg-gray-800/50 transition-colors"
                >
                  <td className="px-5 py-3 font-semibold text-gray-900 dark:text-white">{h.ticker}</td>
                  <td className="px-5 py-3 text-gray-600 dark:text-gray-400">{h.shares}</td>
                  <td className="px-5 py-3 text-gray-600 dark:text-gray-400">
                    {h.avg_cost ? `$${h.avg_cost}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Recent evaluations */}
      <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl">
        <div className="px-5 py-4 border-b border-gray-100 dark:border-gray-800">
          <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-300">Recent Evaluations</h2>
        </div>
        {recentEvaluations.length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-gray-400 dark:text-gray-500">
            No evaluations yet. Start a chat to see results here.
          </div>
        ) : (
          <div className="divide-y divide-gray-50 dark:divide-gray-800">
            {recentEvaluations.slice(0, 10).map((ev, i) => (
              <div key={i} className="px-5 py-4 flex items-start justify-between gap-4">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-semibold text-gray-900 dark:text-white text-sm">{ev.ticker}</span>
                    <span className={`text-xs px-2 py-0.5 rounded-full font-medium ${stanceColors[ev.stance] || ""}`}>
                      {ev.stance}
                    </span>
                  </div>
                  <p className="text-xs text-gray-500 dark:text-gray-400 line-clamp-2">{ev.signal}</p>
                </div>
                <span className="text-xs text-gray-400 dark:text-gray-500 whitespace-nowrap">
                  {new Date(ev.generated_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
                </span>
              </div>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
