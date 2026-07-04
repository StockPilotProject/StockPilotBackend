import { useState, useRef, useEffect } from "react";
import EvaluationCard from "./EvaluationCard";
import CandlestickChart from "./CandlestickChart";
import PortfolioSummaryCard from "./PortfolioSummaryCard";
import AnalystDigestCard from "./AnalystDigestCard";
import Logo from "./Logo";
import { evaluatePortfolio, routeMessage, answerMessage, researchStock, getAnalystDigest } from "../api";
import { fetchCandles } from "../lib/marketApi";
import { fetchAnalysts } from "../lib/db";

function ThinkingDots({ label }) {
  return (
    <div className="flex justify-start">
      <div className="flex items-center gap-2 px-4 py-2.5 rounded-2xl rounded-tl-sm text-sm bg-white/5 border border-white/10 text-slate-400">
        <span className="flex gap-1">
          {[0, 1, 2].map(i => (
            <span
              key={i}
              className="w-1.5 h-1.5 rounded-full bg-slate-400 pulse-dot"
              style={{ animationDelay: `${i * 0.15}s` }}
            />
          ))}
        </span>
        <span>{label}</span>
      </div>
    </div>
  );
}

const EXAMPLE_PROMPTS = [
  "How is my portfolio doing today?",
  "Evaluate my holdings",
  "NVDA chart",
  "What did my analysts say this week?",
  "I'm thinking of buying Tesla — what's the picture?",
];

function WelcomeMessage({ onExample }) {
  return (
    <div className="flex justify-start">
      <div className="text-sm rounded-2xl rounded-tl-sm px-4 py-3.5 max-w-[85%] bg-white/5 border border-white/10 text-slate-200 leading-relaxed space-y-3">
        <p>
          Hey! I'm <span className="font-semibold text-white">StockPilot</span> — I track the
          analysts you follow and weigh what they say against your portfolio, with live market
          data behind every evaluation. No buy/sell calls; you decide.
        </p>
        <div>
          <p className="text-xs text-slate-400 mb-2">Try one of these:</p>
          <div className="flex flex-wrap gap-1.5">
            {EXAMPLE_PROMPTS.map((p) => (
              <button
                key={p}
                onClick={() => onExample(p)}
                className="text-xs px-2.5 py-1.5 rounded-lg bg-white/5 border border-white/10 text-slate-300 hover:border-emerald-500/40 hover:text-emerald-400 transition-colors"
              >
                {p}
              </button>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
}

function Message({ msg, onExample }) {
  if (msg.type === "welcome") return <WelcomeMessage onExample={onExample} />;

  if (msg.type === "user") {
    return (
      <div className="flex justify-end">
        <div className="text-sm rounded-2xl rounded-tr-sm px-4 py-2.5 max-w-[75%] font-medium bg-emerald-500 text-slate-950 shadow-lg shadow-emerald-500/20">
          {msg.text}
        </div>
      </div>
    );
  }

  if (msg.type === "error") {
    return (
      <div className="flex justify-start">
        <div className="text-sm rounded-2xl rounded-tl-sm px-4 py-2.5 max-w-[85%] bg-rose-500/10 border border-rose-500/20 text-rose-400">
          {msg.text}
        </div>
      </div>
    );
  }

  if (msg.type === "evaluations") {
    return (
      <div className="space-y-3 max-w-[92%]">
        <p className="text-xs pl-1 text-slate-400">
          {msg.youtubeSource ? (
            <span>
              Analyzed{" "}
              <a href={msg.youtubeSource} target="_blank" rel="noreferrer" className="text-emerald-400 hover:underline">
                YouTube video
              </a>{" "}
              · {msg.evaluations.length} stock{msg.evaluations.length !== 1 ? "s" : ""} evaluated
            </span>
          ) : (
            <span>Evaluated {msg.evaluations.length} stock{msg.evaluations.length !== 1 ? "s" : ""}</span>
          )}
          {msg.invalidTickers?.length > 0 && (
            <span className="text-rose-400 ml-2">· Unknown tickers skipped: {msg.invalidTickers.join(", ")}</span>
          )}
        </p>
        {msg.evaluations.map((ev, i) => <EvaluationCard key={i} evaluation={ev} />)}
        <p className="text-xs pl-1 italic text-slate-400">AI evaluation · not financial advice.</p>
      </div>
    );
  }

  if (msg.type === "assistant") {
    return (
      <div className="flex justify-start">
        <div className="text-sm rounded-2xl rounded-tl-sm px-4 py-3 max-w-[85%] whitespace-pre-wrap leading-relaxed bg-white/5 border border-white/10 text-slate-200">
          {msg.text}
        </div>
      </div>
    );
  }

  if (msg.type === "portfolio-summary") {
    return (
      <div className="space-y-2 max-w-[92%] w-full">
        <p className="text-xs pl-1 text-slate-400">Portfolio snapshot · live prices</p>
        <PortfolioSummaryCard />
      </div>
    );
  }

  if (msg.type === "analyst-digest") {
    return (
      <div className="max-w-[92%] w-full">
        <p className="text-xs pl-1 mb-2 text-slate-400">
          {msg.filterName ? `What ${msg.filterName} said` : "What your analysts said"}
        </p>
        <AnalystDigestCard analysts={msg.analysts} />
      </div>
    );
  }

  if (msg.type === "chart") {
    return (
      <div className="space-y-2 max-w-[92%] w-full">
        <p className="text-xs pl-1 text-slate-400">
          <span className="font-mono text-slate-200">{msg.ticker}</span> · {msg.period} daily candles
        </p>
        <div className="rounded-2xl p-3 overflow-hidden bg-white/5 border border-white/10">
          <CandlestickChart candles={msg.candles} />
        </div>
      </div>
    );
  }

  if (msg.type === "thinking") return <ThinkingDots label="Analyzing…" />;
  if (msg.type === "thinking-chart") return <ThinkingDots label="Loading chart…" />;
  if (msg.type === "thinking-answer") return <ThinkingDots label="Thinking…" />;

  return null;
}

const EMPTY_STATE = {
  focus_ticker: null, focus_analyst: null, last_intent: null,
  last_period: "6mo", recent_tickers: [], last_youtube_url: null,
};

export default function ChatPanel({ holdings, panelOpen, onOpenPanel }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef(null);
  const stateRef = useRef({ ...EMPTY_STATE });
  const historyRef = useRef([]);
  const analystHandlesRef = useRef([]);

  useEffect(() => { bottomRef.current?.scrollIntoView({ behavior: "smooth" }); }, [messages]);
  useEffect(() => {
    fetchAnalysts()
      .then((list) => { analystHandlesRef.current = list.map((a) => a.handle); })
      .catch(() => {});
  }, []);

  function updateState(patch) { stateRef.current = { ...stateRef.current, ...patch }; }
  function pushHistory(role, text) { historyRef.current = [...historyRef.current, { role, text }].slice(-6); }
  function extractAnalystName(msg) {
    // Only treat a word as an analyst filter if it matches a handle the user
    // actually follows — a bare capitalized-word regex was matching the
    // leading word of ordinary questions (e.g. "What did my analysts say?"
    // -> "What"), silently filtering the digest down to nothing.
    const lower = msg.toLowerCase();
    return analystHandlesRef.current.find((h) => lower.includes(h.toLowerCase())) || null;
  }

  async function runEvaluate(userMsg, tickers) {
    setMessages(p => [...p, { type: "thinking" }]);
    try {
      const { report, invalidTickers, youtubeSource } = await evaluatePortfolio({ context: userMsg, tickers });
      setMessages(p => [...p.filter(m => m.type !== "thinking"), { type: "evaluations", evaluations: report.evaluations, invalidTickers, youtubeSource }]);
      const t = report.evaluations.map(e => e.ticker);
      updateState({ last_intent: "evaluate", focus_ticker: t[0] || null, recent_tickers: [...new Set([...t, ...stateRef.current.recent_tickers])].slice(0, 5) });
      pushHistory("assistant", `(evaluated ${t.join(", ") || "portfolio"})`);
    } catch {
      setMessages(p => [...p.filter(m => m.type !== "thinking"), { type: "error", text: "Could not reach the StockPilot server. Make sure the backend is running on port 8000." }]);
    }
  }

  async function runAnswer(userMsg) {
    setMessages(p => [...p, { type: "thinking-answer" }]);
    try {
      const raw = await answerMessage({ message: userMsg, history: historyRef.current.slice(0, -1), state: stateRef.current });
      const answer = raw?.trim() || "I wasn't able to find a clear answer. Try syncing your analysts or rephrasing.";
      setMessages(p => [...p.filter(m => m.type !== "thinking-answer"), { type: "assistant", text: answer }]);
      updateState({ last_intent: "answer" });
      pushHistory("assistant", answer.slice(0, 200));
    } catch {
      setMessages(p => [...p.filter(m => m.type !== "thinking-answer"), { type: "error", text: "Could not get an answer. Make sure the backend is running." }]);
    }
  }

  async function runResearch(userMsg, tickers) {
    setMessages(p => [...p, { type: "thinking-answer" }]);
    try {
      const raw = await researchStock({ message: userMsg, tickers, state: stateRef.current });
      const answer = raw?.trim() || "Couldn't retrieve enough market data. Try again shortly.";
      setMessages(p => [...p.filter(m => m.type !== "thinking-answer"), { type: "assistant", text: answer }]);
      if (tickers.length === 1) updateState({ focus_ticker: tickers[0], last_intent: "research" });
      pushHistory("assistant", answer.slice(0, 200));
    } catch {
      setMessages(p => [...p.filter(m => m.type !== "thinking-answer"), { type: "error", text: "Could not fetch market data." }]);
    }
  }

  async function runAnalyst(userMsg) {
    // "What did my analysts say" is grounded, structured data (fact ledger +
    // strategies) — render it directly instead of routing through the LLM,
    // which was paraphrasing it into unstructured prose.
    setMessages(p => [...p, { type: "thinking-answer" }]);
    try {
      const analystName = stateRef.current.focus_analyst || extractAnalystName(userMsg);
      const analysts = await getAnalystDigest(analystName);
      setMessages(p => [...p.filter(m => m.type !== "thinking-answer"), { type: "analyst-digest", analysts, filterName: analystName }]);
      updateState(analystName ? { focus_analyst: analystName, last_intent: "analyst" } : { last_intent: "analyst" });
      pushHistory("assistant", `(showed analyst digest${analystName ? ` for ${analystName}` : ""})`);
    } catch {
      setMessages(p => [...p.filter(m => m.type !== "thinking-answer"), { type: "error", text: "Could not fetch analyst data." }]);
    }
  }

  async function runChart(ticker, period) {
    setMessages(p => [...p, { type: "thinking-chart" }]);
    try {
      const data = await fetchCandles(ticker, { period });
      setMessages(p => [...p.filter(m => m.type !== "thinking-chart"), { type: "chart", ticker: data.ticker, period: data.period, candles: data.candles }]);
      updateState({ last_intent: "chart", focus_ticker: data.ticker, last_period: data.period, recent_tickers: [...new Set([data.ticker, ...stateRef.current.recent_tickers])].slice(0, 5) });
      pushHistory("assistant", `(showed ${data.ticker} ${data.period} chart)`);
    } catch {
      setMessages(p => [...p.filter(m => m.type !== "thinking-chart"), { type: "error", text: `Couldn't load a chart for ${ticker}.` }]);
    }
  }

  function handleSubmit(e) {
    e.preventDefault();
    submitPrompt(input);
  }

  async function submitPrompt(text) {
    const userMsg = text.trim();
    if (!userMsg || loading) return;
    setInput("");
    setMessages(p => [...p, { type: "user", text: userMsg }]);
    pushHistory("user", userMsg);
    setLoading(true);
    try {
      const r = await routeMessage({ message: userMsg, state: stateRef.current });
      if (r.focus_ticker) updateState({ focus_ticker: r.focus_ticker });
      if (r.intent === "portfolio_summary") { setMessages(p => [...p, { type: "portfolio-summary" }]); updateState({ last_intent: "portfolio_summary" }); return; }
      if (r.intent === "research") { await runResearch(userMsg, r.tickers); return; }
      if (r.intent === "chart") {
        const ticker = r.ticker || stateRef.current.focus_ticker;
        if (!ticker) { setMessages(p => [...p, { type: "error", text: "Which stock? Try e.g. \"NVDA chart\"." }]); return; }
        await runChart(ticker, r.period || stateRef.current.last_period || "6mo");
        return;
      }
      if (r.intent === "answer") { await runAnswer(userMsg); return; }
      if (r.intent === "analyst") { await runAnalyst(userMsg); return; }
      if (r.intent === "other") {
        setMessages(p => [...p, { type: "welcome" }]);
        return;
      }
      if (holdings.length === 0) { setMessages(p => [...p, { type: "error", text: "Add at least one stock to your portfolio first." }]); return; }
      const tickers = r.tickers?.length ? r.tickers : stateRef.current.focus_ticker ? [stateRef.current.focus_ticker] : holdings.map(h => h.ticker);
      if (tickers.length === 1) updateState({ focus_ticker: tickers[0] });
      await runEvaluate(userMsg, tickers);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col h-full">
      {/* Header ribbon */}
      <div className="flex items-center justify-between px-6 py-4 border-b border-white/5">
        <div className="flex items-center gap-3">
          {!panelOpen && (
            <button
              onClick={onOpenPanel}
              className="flex items-center gap-1.5 text-xs text-slate-400 hover:text-emerald-400 transition-colors border border-white/10 hover:border-emerald-500/30 rounded-lg px-2.5 py-1.5"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" strokeWidth={2.5} viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 5l7 7-7 7" />
              </svg>
              Portfolio
            </button>
          )}
          <h2 className="text-xs font-bold tracking-widest text-slate-300 uppercase">StockPilot</h2>
        </div>
        <span className="text-[10px] text-slate-400 uppercase tracking-widest">We evaluate · you decide</span>
      </div>

      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
        {messages.length === 0 && (
          <div className="h-full flex flex-col items-center justify-center text-center gap-4 pb-16">
            <Logo size={56} />
            <div className="space-y-1.5">
              <h2 className="text-lg font-bold text-white">Welcome to StockPilot</h2>
              <p className="text-sm text-slate-300 max-w-sm leading-relaxed">
                Add your stocks in the portfolio panel, then ask about a stock, chart it, or ask what your analysts said.
              </p>
            </div>
          </div>
        )}
        {messages.map((msg, i) => <Message key={i} msg={msg} onExample={submitPrompt} />)}
        <div ref={bottomRef} />
      </div>

      {/* Input bar */}
      <form
        onSubmit={handleSubmit}
        className="px-4 py-4 flex gap-2 border-t border-white/5"
      >
        <input
          className="flex-1 bg-slate-950/40 border border-white/10 rounded-xl px-4 py-2.5 text-sm text-slate-200 placeholder-slate-500 focus:outline-none focus:border-emerald-500/50 focus:ring-1 focus:ring-emerald-500/20 transition-all"
          placeholder="Ask about a stock, chart it, or ask what your analyst said…"
          value={input}
          onChange={e => setInput(e.target.value)}
          disabled={loading}
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="px-4 py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-30 disabled:cursor-not-allowed text-slate-950 font-bold text-sm tracking-wide shadow-lg shadow-emerald-500/10 active:scale-[0.99] transition-all flex items-center gap-1.5 shrink-0"
        >
          <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8" />
          </svg>
          Send
        </button>
      </form>
    </div>
  );
}
