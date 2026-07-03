import { useState } from "react";

const confidenceDot = {
  low:    "bg-gray-400",
  medium: "bg-yellow-400",
  high:   "bg-green-500",
};

const claimColor = {
  bullish: "text-green-600 dark:text-green-400",
  bearish: "text-red-500 dark:text-red-400",
  neutral: "text-gray-500 dark:text-gray-400",
};

const signalColor = (s = "") => {
  const l = s.toLowerCase();
  if (l.includes("bull") || l.includes("buy")) return "text-green-600 dark:text-green-400";
  if (l.includes("bear") || l.includes("sell")) return "text-red-500 dark:text-red-400";
  return "text-yellow-600 dark:text-yellow-400";
};

function MetricsGrid({ metrics, ratings }) {
  const cells = [];
  if (metrics?.price)       cells.push({ label: "Price",       value: `$${metrics.price}` });
  if (metrics?.pe)          cells.push({ label: "P/E",         value: metrics.pe });
  if (metrics?.market_cap)  cells.push({ label: "Market cap",  value: metrics.market_cap });
  if (metrics?.week52_low)  cells.push({ label: "52w low",     value: `$${metrics.week52_low}` });
  if (metrics?.week52_high) cells.push({ label: "52w high",    value: `$${metrics.week52_high}` });
  if (ratings?.rating)      cells.push({ label: "Consensus",   value: ratings.rating.replace("_", " ") });
  if (ratings?.target_mean) cells.push({ label: "Target (avg)", value: `$${ratings.target_mean}` });
  if (ratings?.analyst_count) cells.push({ label: "Analysts",  value: ratings.analyst_count });

  if (!cells.length) return null;
  return (
    <div>
      <p className="text-xs font-semibold text-gray-400 dark:text-gray-500 uppercase tracking-wide mb-2">Key metrics</p>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {cells.map(({ label, value }) => (
          <div key={label} className="bg-gray-50 dark:bg-gray-800 rounded-xl px-3 py-2">
            <p className="text-xs text-gray-400 dark:text-gray-500">{label}</p>
            <p className="text-sm font-medium text-gray-900 dark:text-white mt-0.5">{value}</p>
          </div>
        ))}
      </div>
    </div>
  );
}

function AnalystRatingsBar({ breakdown }) {
  if (!breakdown) return null;
  const total = breakdown.strongBuy + breakdown.buy + breakdown.hold + breakdown.sell + breakdown.strongSell;
  if (!total) return null;
  const pct = (n) => ((n / total) * 100).toFixed(0);
  return (
    <div className="mt-2">
      <p className="text-xs text-gray-400 dark:text-gray-500 mb-1">{total} analyst ratings</p>
      <div className="flex h-2 rounded-full overflow-hidden gap-px">
        {breakdown.strongBuy > 0 && <div className="bg-green-600" style={{ width: `${pct(breakdown.strongBuy)}%` }} title={`Strong buy: ${breakdown.strongBuy}`} />}
        {breakdown.buy > 0      && <div className="bg-green-400" style={{ width: `${pct(breakdown.buy)}%` }}      title={`Buy: ${breakdown.buy}`} />}
        {breakdown.hold > 0     && <div className="bg-yellow-400" style={{ width: `${pct(breakdown.hold)}%` }}    title={`Hold: ${breakdown.hold}`} />}
        {breakdown.sell > 0     && <div className="bg-red-400" style={{ width: `${pct(breakdown.sell)}%` }}       title={`Sell: ${breakdown.sell}`} />}
        {breakdown.strongSell > 0 && <div className="bg-red-600" style={{ width: `${pct(breakdown.strongSell)}%` }} title={`Strong sell: ${breakdown.strongSell}`} />}
      </div>
      <div className="flex gap-3 mt-1 flex-wrap">
        {[
          { label: "Strong buy", val: breakdown.strongBuy, color: "bg-green-600" },
          { label: "Buy",        val: breakdown.buy,       color: "bg-green-400" },
          { label: "Hold",       val: breakdown.hold,      color: "bg-yellow-400" },
          { label: "Sell",       val: breakdown.sell,      color: "bg-red-400" },
          { label: "Strong sell",val: breakdown.strongSell,color: "bg-red-600" },
        ].filter(i => i.val > 0).map(({ label, val, color }) => (
          <span key={label} className="flex items-center gap-1 text-xs text-gray-400 dark:text-gray-500">
            <span className={`w-2 h-2 rounded-full ${color}`} />
            {label} {val}
          </span>
        ))}
      </div>
    </div>
  );
}

function PatternsSection({ patterns }) {
  if (!patterns?.length) return null;
  return (
    <div>
      <p className="text-xs font-semibold text-gray-400 dark:text-gray-500 uppercase tracking-wide mb-2">
        Candle patterns detected
      </p>
      <div className="space-y-2">
        {patterns.map((p, i) => (
          <div key={i} className="flex items-start gap-3 bg-gray-50 dark:bg-gray-800 rounded-xl px-3 py-2.5">
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-sm font-medium text-gray-900 dark:text-white">{p.name}</span>
                {p.signal && (
                  <span className={`text-xs font-medium ${signalColor(p.signal)}`}>
                    {p.signal}
                  </span>
                )}
                {p.date && (
                  <span className="text-xs text-gray-400 dark:text-gray-500">{p.date}</span>
                )}
              </div>
              {p.interpretation && (
                <p className="text-xs text-gray-500 dark:text-gray-400 mt-0.5 leading-snug">{p.interpretation}</p>
              )}
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}

function AnalystFactsSection({ facts }) {
  if (!facts?.length) return null;
  return (
    <div>
      <p className="text-xs font-semibold text-gray-400 dark:text-gray-500 uppercase tracking-wide mb-2">
        What your analysts said
      </p>
      <div className="space-y-1.5">
        {facts.map((f, i) => (
          <div key={i} className="flex items-start gap-2">
            <span className={`mt-1 w-1.5 h-1.5 rounded-full flex-shrink-0 ${
              f.claim_type === "bullish" ? "bg-green-500" :
              f.claim_type === "bearish" ? "bg-red-500" : "bg-gray-400"
            }`} />
            <p className={`text-xs leading-snug ${claimColor[f.claim_type] || claimColor.neutral}`}>
              {f.claim}
            </p>
          </div>
        ))}
      </div>
    </div>
  );
}

export default function EvaluationCard({ evaluation }) {
  const [expanded, setExpanded] = useState(false);
  const { ticker, signal, reasoning, confidence, source, detail } = evaluation;
  const hasDetail = detail && (
    detail.metrics || detail.analyst_ratings || detail.patterns?.length || detail.analyst_facts?.length
  );

  return (
    <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl overflow-hidden shadow-sm">
      {/* Header */}
      <div className="flex items-center gap-2 px-4 pt-3 pb-2">
        <span className="font-bold text-gray-900 dark:text-white text-lg">{ticker}</span>
        {detail?.metrics?.name && (
          <span className="text-xs text-gray-400 dark:text-gray-500">{detail.metrics.name}</span>
        )}
      </div>

      {/* Signal */}
      <p className="text-sm text-gray-500 dark:text-gray-400 italic px-4 pb-2 leading-snug">{signal}</p>

      {/* Reasoning */}
      <p className="text-sm text-gray-700 dark:text-gray-300 px-4 pb-3 leading-relaxed">{reasoning}</p>

      {/* Footer row */}
      <div className="flex items-center justify-between px-4 py-2 border-t border-gray-100 dark:border-gray-800">
        <div className="flex items-center gap-3 min-w-0">
          <div className="flex items-center gap-1.5 shrink-0">
            <span className={`w-2 h-2 rounded-full ${confidenceDot[confidence] || "bg-gray-300"}`} />
            <span className="text-xs text-gray-400 dark:text-gray-500 capitalize">{confidence} confidence</span>
          </div>
          <span className="text-xs text-gray-300 dark:text-gray-700">·</span>
          <span className="text-xs text-gray-400 dark:text-gray-500 truncate">{source}</span>
        </div>
        {hasDetail && (
          <button
            onClick={() => setExpanded((v) => !v)}
            className="text-xs text-blue-500 dark:text-blue-400 hover:underline focus:outline-none shrink-0 ml-2"
          >
            {expanded ? "Show less" : "Full analysis ↓"}
          </button>
        )}
      </div>

      {/* Expanded full analysis */}
      {expanded && detail && (
        <div className="px-4 pb-4 pt-3 border-t border-gray-100 dark:border-gray-800 space-y-5">
          <MetricsGrid metrics={detail.metrics} ratings={detail.analyst_ratings} />

          {detail.analyst_ratings && (
            <div>
              <p className="text-xs font-semibold text-gray-400 dark:text-gray-500 uppercase tracking-wide mb-2">
                Wall Street ratings
              </p>
              {detail.analyst_ratings.recent_changes?.length > 0 && (
                <div className="mb-2 space-y-1">
                  {detail.analyst_ratings.recent_changes.map((c, i) => (
                    <p key={i} className="text-xs text-gray-500 dark:text-gray-400">{c}</p>
                  ))}
                </div>
              )}
              <AnalystRatingsBar breakdown={detail.analyst_ratings.breakdown} />
            </div>
          )}

          <PatternsSection patterns={detail.patterns} />
          <AnalystFactsSection facts={detail.analyst_facts} />
        </div>
      )}
    </div>
  );
}
