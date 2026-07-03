import { useState } from "react";

const confidenceStyle = {
  low:    { bg: "var(--surface-3)", dot: "var(--text-faint)" },
  medium: { bg: "rgba(251,191,36,0.12)", dot: "var(--warning)" },
  high:   { bg: "rgba(52,211,153,0.12)", dot: "var(--accent)" },
};

const claimStyle = {
  bullish: "var(--positive)",
  bearish: "var(--negative)",
  neutral: "var(--text-muted)",
};

const signalStyle = (s = "") => {
  const l = s.toLowerCase();
  if (l.includes("bull") || l.includes("buy")) return "var(--positive)";
  if (l.includes("bear") || l.includes("sell")) return "var(--negative)";
  return "var(--warning)";
};

function MetricCell({ label, value }) {
  return (
    <div
      className="rounded-xl px-3 py-2.5 bg-white/5 border border-white/8"
    >
      <p className="text-xs mb-0.5" style={{ color: "var(--text-faint)" }}>{label}</p>
      <p className="text-sm font-medium font-mono" style={{ color: "var(--text)" }}>{value}</p>
    </div>
  );
}

function MetricsGrid({ metrics, ratings }) {
  const cells = [];
  if (metrics?.price)          cells.push({ label: "Price",       value: `$${metrics.price}` });
  if (metrics?.pe)             cells.push({ label: "P/E",         value: metrics.pe });
  if (metrics?.market_cap)     cells.push({ label: "Market cap",  value: metrics.market_cap });
  if (metrics?.week52_low)     cells.push({ label: "52w low",     value: `$${metrics.week52_low}` });
  if (metrics?.week52_high)    cells.push({ label: "52w high",    value: `$${metrics.week52_high}` });
  if (ratings?.rating)         cells.push({ label: "Consensus",   value: ratings.rating.replace("_", " ") });
  if (ratings?.target_mean)    cells.push({ label: "Target avg",  value: `$${ratings.target_mean}` });
  if (ratings?.analyst_count)  cells.push({ label: "Analysts",    value: ratings.analyst_count });

  if (!cells.length) return null;
  return (
    <div>
      <p className="text-xs font-medium mb-2 uppercase tracking-widest" style={{ color: "var(--text-faint)" }}>
        Key metrics
      </p>
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        {cells.map(({ label, value }) => (
          <MetricCell key={label} label={label} value={value} />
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
  const segments = [
    { key: "strongBuy",   val: breakdown.strongBuy,   color: "#16a34a", label: "Strong buy" },
    { key: "buy",         val: breakdown.buy,          color: "#4ade80", label: "Buy" },
    { key: "hold",        val: breakdown.hold,         color: "#fbbf24", label: "Hold" },
    { key: "sell",        val: breakdown.sell,         color: "#f87171", label: "Sell" },
    { key: "strongSell",  val: breakdown.strongSell,   color: "#dc2626", label: "Strong sell" },
  ].filter(s => s.val > 0);

  return (
    <div className="mt-2">
      <p className="text-xs mb-1.5" style={{ color: "var(--text-faint)" }}>{total} Wall Street analyst ratings</p>
      <div className="flex h-2 rounded-full overflow-hidden gap-px">
        {segments.map(s => (
          <div key={s.key} style={{ width: `${pct(s.val)}%`, background: s.color }} title={`${s.label}: ${s.val}`} />
        ))}
      </div>
      <div className="flex gap-3 mt-1.5 flex-wrap">
        {segments.map(s => (
          <span key={s.key} className="flex items-center gap-1 text-xs" style={{ color: "var(--text-muted)" }}>
            <span className="w-2 h-2 rounded-full inline-block" style={{ background: s.color }} />
            {s.label} {s.val}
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
      <p className="text-xs font-medium mb-2 uppercase tracking-widest" style={{ color: "var(--text-faint)" }}>
        Candle patterns
      </p>
      <div className="space-y-2">
        {patterns.map((p, i) => (
          <div
            key={i}
            className="flex items-start gap-3 rounded-xl px-3 py-2.5 bg-white/5 border border-white/8"
          >
            <div className="flex-1 min-w-0">
              <div className="flex items-center gap-2 flex-wrap">
                <span className="text-sm font-medium" style={{ color: "var(--text)" }}>{p.name}</span>
                {p.signal && (
                  <span className="text-xs font-medium" style={{ color: signalStyle(p.signal) }}>
                    {p.signal}
                  </span>
                )}
                {p.date && (
                  <span className="text-xs" style={{ color: "var(--text-faint)" }}>{p.date}</span>
                )}
              </div>
              {p.interpretation && (
                <p className="text-xs mt-0.5 leading-snug" style={{ color: "var(--text-muted)" }}>
                  {p.interpretation}
                </p>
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
      <p className="text-xs font-medium mb-2 uppercase tracking-widest" style={{ color: "var(--text-faint)" }}>
        What your analysts said
      </p>
      <div className="space-y-2">
        {facts.map((f, i) => (
          <div key={i} className="flex items-start gap-2.5">
            <span
              className="mt-[5px] w-1.5 h-1.5 rounded-full shrink-0"
              style={{ background: claimStyle[f.claim_type] || claimStyle.neutral }}
            />
            <p className="text-xs leading-snug" style={{ color: claimStyle[f.claim_type] || "var(--text-muted)" }}>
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
  const conf = confidenceStyle[confidence] || confidenceStyle.low;

  return (
    <div className="rounded-2xl overflow-hidden bg-white/5 border border-white/10 backdrop-blur-md shadow-xl">
      {/* Header */}
      <div className="flex items-baseline gap-2 px-4 pt-4 pb-1">
        <span className="font-bold text-lg font-mono" style={{ color: "var(--text)" }}>{ticker}</span>
        {detail?.metrics?.name && (
          <span className="text-xs" style={{ color: "var(--text-muted)" }}>{detail.metrics.name}</span>
        )}
      </div>

      {/* Signal */}
      <p className="text-sm italic px-4 pb-2 leading-snug" style={{ color: signalStyle(signal) }}>
        {signal}
      </p>

      {/* Reasoning */}
      <p className="text-sm px-4 pb-4 leading-relaxed" style={{ color: "var(--text-muted)" }}>
        {reasoning}
      </p>

      {/* Footer */}
      <div
        className="flex items-center justify-between px-4 py-2.5 border-t"
        style={{ borderColor: "var(--border-subtle)" }}
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <div
            className="flex items-center gap-1.5 px-2 py-0.5 rounded-full text-xs"
            style={{ background: conf.bg }}
          >
            <span className="w-1.5 h-1.5 rounded-full" style={{ background: conf.dot }} />
            <span className="capitalize" style={{ color: "var(--text-muted)" }}>{confidence}</span>
          </div>
          <span className="text-xs truncate" style={{ color: "var(--text-faint)" }}>{source}</span>
        </div>
        {hasDetail && (
          <button
            onClick={() => setExpanded((v) => !v)}
            className="text-xs ml-2 shrink-0 transition-colors hover:underline"
            style={{ color: "var(--accent)" }}
          >
            {expanded ? "Show less" : "Full analysis ↓"}
          </button>
        )}
      </div>

      {/* Expanded */}
      {expanded && detail && (
        <div
          className="px-4 pb-4 pt-3 border-t space-y-5"
          style={{ borderColor: "var(--border-subtle)" }}
        >
          <MetricsGrid metrics={detail.metrics} ratings={detail.analyst_ratings} />
          {detail.analyst_ratings && (
            <div>
              {detail.analyst_ratings.recent_changes?.length > 0 && (
                <div className="mb-2 space-y-1">
                  {detail.analyst_ratings.recent_changes.map((c, i) => (
                    <p key={i} className="text-xs" style={{ color: "var(--text-muted)" }}>{c}</p>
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
