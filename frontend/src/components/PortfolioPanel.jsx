import { useState, useEffect, useRef } from "react";
import { Link } from "react-router-dom";
import { usePortfolio } from "../context/PortfolioContext";
import { searchStocks } from "../api";

function ConnectedIndicator({ broker }) {
  return (
    <Link
      to="/brokers"
      className="flex items-center gap-2 px-4 py-2.5 border-b border-white/5 bg-emerald-500/10 hover:bg-emerald-500/15 transition-colors"
    >
      <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 shadow-sm shadow-emerald-400/50" />
      <span className="text-xs font-medium capitalize text-slate-200">Synced from {broker}</span>
      <span className="text-[10px] text-slate-400 ml-auto">Manage →</span>
    </Link>
  );
}

export default function PortfolioPanel({ onCollapse }) {
  const { holdings, loading, addHolding, removeHolding, isConnected, connectedBroker } = usePortfolio();
  const [ticker, setTicker] = useState("");
  const [shares, setShares] = useState("");
  const [avgCost, setAvgCost] = useState("");
  const [saving, setSaving] = useState(false);
  const [suggestions, setSuggestions] = useState([]);
  const [showSuggestions, setShowSuggestions] = useState(false);
  const [addError, setAddError] = useState(null);
  // Set when the user picks from the dropdown — skips re-validation on submit.
  const pickedRef = useRef(null);

  // Debounced symbol/company-name search while typing.
  useEffect(() => {
    const q = ticker.trim();
    if (!q || pickedRef.current === q.toUpperCase()) {
      setSuggestions([]);
      setShowSuggestions(false);
      return;
    }
    const t = setTimeout(() => {
      searchStocks(q)
        .then((results) => {
          setSuggestions(results);
          setShowSuggestions(results.length > 0);
        })
        .catch(() => setSuggestions([]));
    }, 250);
    return () => clearTimeout(t);
  }, [ticker]);

  function pickSuggestion(s) {
    pickedRef.current = s.symbol;
    setTicker(s.symbol);
    setSuggestions([]);
    setShowSuggestions(false);
    setAddError(null);
  }

  async function handleAdd(e) {
    e.preventDefault();
    if (!ticker || !shares) return;
    setSaving(true);
    setAddError(null);
    const symbol = ticker.toUpperCase().trim();
    try {
      // Validate the ticker exists unless it was picked from the dropdown.
      if (pickedRef.current !== symbol) {
        const results = await searchStocks(symbol);
        const exact = results.find((r) => r.symbol === symbol);
        if (!exact) {
          setAddError(`"${symbol}" doesn't match any listed stock or ETF. Pick one from the suggestions.`);
          return;
        }
      }
      await addHolding({
        ticker: symbol,
        shares: parseFloat(shares),
        avg_cost: avgCost ? parseFloat(avgCost) : null,
      });
      setTicker(""); setShares(""); setAvgCost("");
      pickedRef.current = null;
    } catch (err) {
      console.error("[portfolio] add failed", err);
      setAddError("Couldn't add the stock. Check the backend and try again.");
    } finally {
      setSaving(false);
    }
  }

  const inputCls = "w-full bg-slate-950/40 border border-white/10 rounded-xl p-2.5 text-xs text-slate-200 placeholder-slate-500 focus:outline-none focus:border-emerald-500/50 focus:ring-1 focus:ring-emerald-500/20 transition-all font-mono tracking-wider";

  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="flex justify-between items-center px-4 py-3.5 border-b border-white/5">
        <h3 className="text-xs font-bold uppercase tracking-widest text-emerald-400/70">Portfolio Track</h3>
        <div className="flex items-center gap-2">
          <span className="text-[10px] bg-emerald-500/10 text-emerald-300 px-2 py-0.5 rounded-full border border-emerald-500/20 font-mono">
            {holdings.length} ASSETS
          </span>
          {/* Collapse button */}
          <button
            onClick={onCollapse}
            className="w-5 h-5 rounded-md flex items-center justify-center text-slate-400 hover:text-slate-200 hover:bg-white/5 transition-all"
            title="Collapse panel"
          >
            <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M15 19l-7-7 7-7" />
            </svg>
          </button>
        </div>
      </div>

      {isConnected && <ConnectedIndicator broker={connectedBroker.broker} />}

      {/* Holdings */}
      <div className="flex-1 overflow-y-auto px-3 py-3 space-y-2.5">
        {loading ? (
          <div className="space-y-2.5 mt-1">
            {[1, 2, 3].map(i => (
              <div key={i} className="h-14 rounded-xl animate-pulse bg-white/5" />
            ))}
          </div>
        ) : holdings.length === 0 ? (
          <p className="text-xs mt-3 px-1 text-slate-400 leading-relaxed">
            {isConnected ? "No holdings synced from broker." : "No holdings yet.\nAdd stocks below."}
          </p>
        ) : (
          holdings.map((h) => {
            const isManual = !h.source || h.source === "manual";
            const brokerName = isManual ? null : h.source.replace("broker:", "");
            return (
              <div
                key={`${h.source || "manual"}:${h.ticker}`}
                className="group/card flex justify-between items-center p-3.5 rounded-xl bg-white/5 border border-white/10 hover:border-emerald-500/30 hover:bg-emerald-500/5 transition-all duration-200 shadow-md relative overflow-hidden"
              >
                <div className="absolute inset-0 bg-gradient-to-r from-emerald-500/0 to-emerald-500/5 opacity-0 group-hover/card:opacity-100 transition-opacity pointer-events-none" />
                <div className="flex flex-col gap-1 relative z-10 min-w-0">
                  <div className="flex items-center gap-2">
                    <span className="font-extrabold text-sm tracking-wider text-white">{h.ticker}</span>
                    <span className={`text-[9px] px-1.5 py-0.5 rounded-md font-mono tracking-widest border ${
                      isManual
                        ? "bg-slate-400/10 text-slate-400 border-slate-400/20"
                        : "bg-emerald-400/10 text-emerald-300 border-emerald-400/20"
                    }`}>
                      {isManual ? "MANUAL" : brokerName?.toUpperCase()}
                    </span>
                  </div>
                  <span className="text-xs text-slate-400 font-medium">
                    {h.shares} shares{h.avg_cost ? <> @ <span className="text-emerald-400 font-mono font-semibold">${h.avg_cost}</span></> : ""}
                  </span>
                </div>
                {isManual && (
                  <button
                    onClick={() => removeHolding(h.ticker)}
                    className="h-6 w-6 rounded-md flex items-center justify-center text-slate-400 hover:text-rose-400 hover:bg-rose-500/10 opacity-0 group-hover/card:opacity-100 transition-all duration-150 z-10 text-xl leading-none"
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
        <p className="px-4 text-[11px] text-slate-400 pb-1">Synced from broker. Add manual holdings below.</p>
      )}

      {/* Add form */}
      <div className="pt-3 px-3 pb-3 border-t border-white/10 flex flex-col gap-2">
        <div className="relative">
          <input
            className={inputCls}
            placeholder="Ticker or company name"
            value={ticker}
            onChange={e => { setTicker(e.target.value); setAddError(null); }}
            onFocus={() => suggestions.length > 0 && setShowSuggestions(true)}
            onBlur={() => setTimeout(() => setShowSuggestions(false), 150)}
          />
          {showSuggestions && (
            <ul className="absolute bottom-full left-0 right-0 mb-1.5 max-h-56 overflow-y-auto rounded-xl bg-slate-900/95 backdrop-blur-xl border border-white/10 shadow-2xl z-30">
              {suggestions.map((s) => (
                <li key={s.symbol}>
                  <button
                    type="button"
                    onMouseDown={() => pickSuggestion(s)}
                    className="w-full flex items-center gap-2 px-3 py-2 text-left hover:bg-emerald-500/10 transition-colors"
                  >
                    <span className="text-xs font-bold font-mono text-white shrink-0">{s.symbol}</span>
                    <span className="text-xs text-slate-400 truncate flex-1">{s.name}</span>
                    <span className="text-[9px] text-slate-500 uppercase shrink-0">{s.exchange}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        {addError && (
          <p className="text-[11px] text-rose-400 leading-snug px-1">{addError}</p>
        )}
        <div className="grid grid-cols-2 gap-2">
          <input
            className={inputCls}
            placeholder="Shares"
            type="number"
            min="0"
            value={shares}
            onChange={e => setShares(e.target.value)}
          />
          <input
            className={inputCls}
            placeholder="Avg cost $"
            type="number"
            min="0"
            value={avgCost}
            onChange={e => setAvgCost(e.target.value)}
          />
        </div>
        <button
          onClick={handleAdd}
          disabled={saving || !ticker || !shares}
          className="w-full py-2.5 px-4 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-40 disabled:cursor-not-allowed text-slate-950 font-bold text-xs tracking-wider shadow-lg shadow-emerald-500/10 active:scale-[0.99] transition-all"
        >
          {saving ? "Adding…" : "Add Stock"}
        </button>
      </div>
    </div>
  );
}
