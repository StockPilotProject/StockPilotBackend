const claimColor = {
  bullish: "var(--positive, #4ade80)",
  bearish: "var(--negative, #f87171)",
  neutral: "#94a3b8",
};

const platformIcon = {
  youtube: (
    <svg className="w-3.5 h-3.5 text-red-500" fill="currentColor" viewBox="0 0 24 24">
      <path d="M23.498 6.186a3.016 3.016 0 00-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 00.502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 002.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 002.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z" />
    </svg>
  ),
};

function AnalystBlock({ analyst }) {
  const { handle, platform, facts, strategies } = analyst;
  return (
    <div className="rounded-xl bg-white/[0.04] border border-white/8 px-4 py-3.5">
      <div className="flex items-center gap-2 mb-2.5">
        {platformIcon[platform]}
        <span className="text-sm font-bold text-white">{handle}</span>
      </div>

      {facts?.length > 0 && (
        <div className="space-y-1.5 mb-3">
          {facts.map((f, i) => (
            <div key={i} className="flex items-start gap-2">
              <span className="text-xs font-bold font-mono text-emerald-400 shrink-0 w-12">{f.ticker}</span>
              <span
                className="mt-1 w-1.5 h-1.5 rounded-full shrink-0"
                style={{ background: claimColor[f.claim_type] || claimColor.neutral }}
              />
              <p className="text-xs text-slate-300 leading-snug">{f.claim}</p>
            </div>
          ))}
        </div>
      )}

      {strategies?.length > 0 && (
        <div className={`space-y-2 ${facts?.length > 0 ? "pt-2.5 border-t border-white/5" : ""}`}>
          {strategies.map((s, i) => (
            <div key={i}>
              <p className="text-xs font-semibold text-slate-200">{s.name}</p>
              {s.description && (
                <p className="text-xs text-slate-400 leading-snug mt-0.5">{s.description}</p>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}

export default function AnalystDigestCard({ analysts }) {
  if (!analysts?.length) {
    return (
      <div className="rounded-2xl bg-white/5 border border-white/10 px-4 py-4 text-sm text-slate-400">
        No analyst activity yet — sync your analysts in the Analysts tab to pull in their latest claims.
      </div>
    );
  }

  return (
    <div className="space-y-2.5">
      {analysts.map((a) => (
        <AnalystBlock key={a.handle} analyst={a} />
      ))}
    </div>
  );
}
