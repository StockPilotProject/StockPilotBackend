import { useState, useEffect } from "react";
import { usePortfolio } from "../context/PortfolioContext";
import { useAuth } from "../context/AuthContext";
import { fetchRecentEvaluations } from "../lib/db";

const confidenceColors = {
  low:    "bg-slate-500/15 border border-slate-500/30 text-slate-400",
  medium: "bg-amber-500/15 border border-amber-500/30 text-amber-400",
  high:   "bg-emerald-500/15 border border-emerald-500/30 text-emerald-400",
};

function StatCard({ label, value, sub }) {
  return (
    <div className="bg-white/[0.05] border border-white/10 rounded-2xl p-5">
      <p className="text-xs font-semibold uppercase tracking-widest text-slate-400 mb-1">{label}</p>
      <p className="text-2xl font-bold text-white font-mono">{value}</p>
      {sub && <p className="text-xs text-slate-400 mt-1">{sub}</p>}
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
    <div className="flex-1 h-full overflow-y-auto rounded-2xl bg-white/5 backdrop-blur-xl border border-white/10 shadow-2xl p-6">
      <h1 className="text-xl font-bold text-white mb-1">Dashboard</h1>
      <p className="text-sm text-slate-400 mb-6">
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
          sub="recent"
        />
        <StatCard
          label="Analysts"
          value="—"
          sub="configure in Analysts tab"
        />
      </div>

      {/* Portfolio table */}
      <div className="bg-white/[0.04] border border-white/10 rounded-2xl mb-8 overflow-hidden">
        <div className="px-5 py-4 border-b border-white/5">
          <h2 className="text-sm font-semibold text-slate-200">Portfolio</h2>
        </div>
        {holdings.length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-slate-400">
            No holdings yet. Add stocks in the Chat tab.
          </div>
        ) : (
          <table className="w-full text-sm">
            <thead>
              <tr className="text-left text-xs font-semibold uppercase tracking-wider text-slate-400 border-b border-white/5">
                <th className="px-5 py-3">Ticker</th>
                <th className="px-5 py-3">Shares</th>
                <th className="px-5 py-3">Avg Cost</th>
              </tr>
            </thead>
            <tbody>
              {holdings.map((h, i) => (
                <tr
                  key={i}
                  className="border-b border-white/5 last:border-0 hover:bg-white/[0.03] transition-colors"
                >
                  <td className="px-5 py-3 font-semibold text-white font-mono">{h.ticker}</td>
                  <td className="px-5 py-3 text-slate-300">{h.shares}</td>
                  <td className="px-5 py-3 text-slate-300 font-mono">
                    {h.avg_cost ? `$${h.avg_cost}` : "—"}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </div>

      {/* Recent evaluations */}
      <div className="bg-white/[0.04] border border-white/10 rounded-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-white/5">
          <h2 className="text-sm font-semibold text-slate-200">Recent Evaluations</h2>
        </div>
        {recentEvaluations.length === 0 ? (
          <div className="px-5 py-10 text-center text-sm text-slate-400">
            No evaluations yet. Start a chat to see results here.
          </div>
        ) : (
          <div>
            {recentEvaluations.slice(0, 10).map((ev, i) => (
              <div key={i} className="px-5 py-4 flex items-start justify-between gap-4 border-b border-white/5 last:border-0">
                <div className="flex-1 min-w-0">
                  <div className="flex items-center gap-2 mb-1">
                    <span className="font-semibold text-white text-sm font-mono">{ev.ticker}</span>
                    {ev.confidence && (
                      <span className={`text-xs px-2 py-0.5 rounded-full font-medium capitalize ${confidenceColors[ev.confidence] || confidenceColors.low}`}>
                        {ev.confidence} confidence
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-slate-400 line-clamp-2">{ev.signal}</p>
                </div>
                <span className="text-xs text-slate-500 whitespace-nowrap">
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
