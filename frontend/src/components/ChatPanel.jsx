import { useState, useRef, useEffect } from "react";
import EvaluationCard from "./EvaluationCard";
import CandlestickChart from "./CandlestickChart";
import PortfolioSummaryCard from "./PortfolioSummaryCard";
import { evaluatePortfolio, routeMessage, answerMessage, researchStock } from "../api";
import { fetchCandles } from "../lib/marketApi";

function Message({ msg }) {
  if (msg.type === "user") {
    return (
      <div className="flex justify-end">
        <div className="bg-blue-600 text-white text-sm rounded-2xl rounded-tr-sm px-4 py-2.5 max-w-[75%]">
          {msg.text}
        </div>
      </div>
    );
  }

  if (msg.type === "error") {
    return (
      <div className="flex justify-start">
        <div className="bg-red-50 dark:bg-red-950/40 border border-red-200 dark:border-red-900 text-red-700 dark:text-red-400 text-sm rounded-2xl rounded-tl-sm px-4 py-2.5 max-w-[85%]">
          {msg.text}
        </div>
      </div>
    );
  }

  if (msg.type === "evaluations") {
    return (
      <div className="space-y-3 max-w-[92%]">
        <p className="text-xs text-gray-400 dark:text-gray-500 pl-1">
          {msg.youtubeSource ? (
            <span>
              Analyzed{" "}
              <a href={msg.youtubeSource} target="_blank" rel="noreferrer" className="text-blue-400 underline">
                YouTube video
              </a>{" "}
              · {msg.evaluations.length} stock{msg.evaluations.length !== 1 ? "s" : ""} evaluated
            </span>
          ) : (
            <span>Evaluated {msg.evaluations.length} stock{msg.evaluations.length !== 1 ? "s" : ""}</span>
          )}
          {msg.invalidTickers?.length > 0 && (
            <span className="text-red-400 ml-2">
              · Unknown tickers skipped: {msg.invalidTickers.join(", ")}
            </span>
          )}
        </p>
        {msg.evaluations.map((ev, i) => (
          <EvaluationCard key={i} evaluation={ev} />
        ))}
        <p className="text-xs text-gray-400 dark:text-gray-500 pl-1 italic">
          AI evaluation based on live market data and context — not financial advice.
        </p>
      </div>
    );
  }

  if (msg.type === "assistant") {
    return (
      <div className="flex justify-start">
        <div className="bg-gray-100 dark:bg-gray-800 text-gray-700 dark:text-gray-200 text-sm rounded-2xl rounded-tl-sm px-4 py-2.5 max-w-[85%] whitespace-pre-wrap">
          {msg.text}
        </div>
      </div>
    );
  }

  if (msg.type === "portfolio-summary") {
    return (
      <div className="space-y-2 max-w-[92%] w-full">
        <p className="text-xs text-gray-400 dark:text-gray-500 pl-1">Portfolio snapshot · live prices</p>
        <PortfolioSummaryCard />
      </div>
    );
  }

  if (msg.type === "chart") {
    return (
      <div className="space-y-2 max-w-[92%] w-full">
        <p className="text-xs text-gray-400 dark:text-gray-500 pl-1">
          {msg.ticker} · {msg.period} daily candles
        </p>
        <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-3">
          <CandlestickChart candles={msg.candles} />
        </div>
      </div>
    );
  }

  if (msg.type === "thinking" || msg.type === "thinking-chart" || msg.type === "thinking-answer") {
    return (
      <div className="flex justify-start">
        <div className="bg-gray-100 dark:bg-gray-800 text-gray-400 dark:text-gray-500 text-sm rounded-2xl rounded-tl-sm px-4 py-2.5 flex items-center gap-2">
          <span className="flex gap-1">
            {[0, 1, 2].map((i) => (
              <span
                key={i}
                className="w-1.5 h-1.5 bg-gray-400 dark:bg-gray-500 rounded-full animate-bounce"
                style={{ animationDelay: `${i * 0.15}s` }}
              />
            ))}
          </span>
          <span>
            {msg.type === "thinking-chart" ? "Loading chart…" :
             msg.type === "thinking-answer" ? "Thinking…" : "Analyzing…"}
          </span>
        </div>
      </div>
    );
  }

  return null;
}

// Initial conversation state — ~30 tokens sent to router instead of full history
const EMPTY_STATE = {
  focus_ticker: null,
  focus_analyst: null,
  last_intent: null,
  last_period: "6mo",
  recent_tickers: [],
  last_youtube_url: null,
};

export default function ChatPanel({ holdings }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef(null);

  // Structured conversation state replaces raw history for the router.
  // The answer agent still gets a compact history for reference resolution.
  const stateRef = useRef({ ...EMPTY_STATE });
  const historyRef = useRef([]);        // answer agent history (last 6 turns)

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  function updateState(patch) {
    stateRef.current = { ...stateRef.current, ...patch };
  }

  function pushHistory(role, text) {
    historyRef.current = [...historyRef.current, { role, text }].slice(-6);
  }

  // Extract analyst name from a message like "what did SRxTrades say"
  function extractAnalystName(msg) {
    // Try to get a name that isn't a common word — heuristic: CamelCase or all-caps word
    const m = msg.match(/\b([A-Z][a-zA-Z0-9]{2,}|[A-Z]{2,})\b/);
    return m ? m[1] : null;
  }

  async function runEvaluate(userMsg, tickers) {
    setMessages((prev) => [...prev, { type: "thinking" }]);
    try {
      const { report, invalidTickers, youtubeSource } = await evaluatePortfolio({ context: userMsg, tickers });
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking"),
        { type: "evaluations", evaluations: report.evaluations, invalidTickers, youtubeSource },
      ]);
      const evaluatedTickers = report.evaluations.map((e) => e.ticker);
      updateState({
        last_intent: "evaluate",
        focus_ticker: evaluatedTickers[0] || null,
        recent_tickers: [...new Set([...evaluatedTickers, ...stateRef.current.recent_tickers])].slice(0, 5),
      });
      pushHistory("assistant", `(evaluated ${evaluatedTickers.join(", ") || "portfolio"})`);
    } catch {
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking"),
        { type: "error", text: "Could not reach the StockChat server. Make sure the backend is running on port 8000." },
      ]);
    }
  }

  async function runAnswer(userMsg) {
    setMessages((prev) => [...prev, { type: "thinking-answer" }]);
    try {
      const raw = await answerMessage({
        message: userMsg,
        history: historyRef.current.slice(0, -1),
        state: stateRef.current,
      });
      const answer = raw?.trim() || "I wasn't able to find a clear answer. Try syncing your analysts or rephrasing the question.";
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-answer"),
        { type: "assistant", text: answer },
      ]);
      updateState({ last_intent: "answer" });
      pushHistory("assistant", answer.slice(0, 200));
    } catch {
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-answer"),
        { type: "error", text: "Could not get an answer. Make sure the backend is running." },
      ]);
    }
  }

  async function runPortfolioSummary() {
    setMessages((prev) => [...prev, { type: "portfolio-summary" }]);
    updateState({ last_intent: "portfolio_summary" });
  }

  async function runResearch(userMsg, tickers) {
    setMessages((prev) => [...prev, { type: "thinking-answer" }]);
    try {
      const raw = await researchStock({ message: userMsg, tickers, state: stateRef.current });
      const answer = raw?.trim() || "Couldn't retrieve enough market data for that stock. Try again shortly.";
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-answer"),
        { type: "assistant", text: answer },
      ]);
      if (tickers.length === 1) updateState({ focus_ticker: tickers[0], last_intent: "research" });
      pushHistory("assistant", answer.slice(0, 200));
    } catch {
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-answer"),
        { type: "error", text: "Could not fetch market data. Make sure the backend is running." },
      ]);
    }
  }

  async function runAnalyst(userMsg) {
    // Analyst intent routes to the answer agent but primes get_all_analyst_facts.
    // We pass a modified message that makes the analyst intent explicit to avoid
    // the answer agent needing to re-classify.
    setMessages((prev) => [...prev, { type: "thinking-answer" }]);
    try {
      const analystName = stateRef.current.focus_analyst || extractAnalystName(userMsg);
      const augmented = analystName
        ? `[analyst: ${analystName}] ${userMsg}`
        : userMsg;
      const raw = await answerMessage({
        message: augmented,
        history: historyRef.current.slice(0, -1),
        state: stateRef.current,
      });
      const answer = raw?.trim() || "I couldn't find any data for that analyst yet. Try syncing them first.";
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-answer"),
        { type: "assistant", text: answer },
      ]);
      if (analystName) updateState({ focus_analyst: analystName, last_intent: "analyst" });
      pushHistory("assistant", answer.slice(0, 200));
    } catch {
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-answer"),
        { type: "error", text: "Could not get an answer. Make sure the backend is running." },
      ]);
    }
  }

  async function runChart(ticker, period) {
    setMessages((prev) => [...prev, { type: "thinking-chart" }]);
    try {
      const data = await fetchCandles(ticker, { period });
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-chart"),
        { type: "chart", ticker: data.ticker, period: data.period, candles: data.candles },
      ]);
      updateState({
        last_intent: "chart",
        focus_ticker: data.ticker,
        last_period: data.period,
        recent_tickers: [...new Set([data.ticker, ...stateRef.current.recent_tickers])].slice(0, 5),
      });
      pushHistory("assistant", `(showed ${data.ticker} ${data.period} chart)`);
    } catch {
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking-chart"),
        { type: "error", text: `Couldn't load a chart for ${ticker}.` },
      ]);
    }
  }

  async function handleSubmit(e) {
    e.preventDefault();
    if (!input.trim() || loading) return;

    const userMsg = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { type: "user", text: userMsg }]);
    pushHistory("user", userMsg);
    setLoading(true);

    try {
      const r = await routeMessage({ message: userMsg, state: stateRef.current });

      // Update focus_ticker from router if it resolved a reference
      if (r.focus_ticker) {
        updateState({ focus_ticker: r.focus_ticker });
      }

      if (r.intent === "portfolio_summary") {
        await runPortfolioSummary();
        return;
      }

      if (r.intent === "research") {
        await runResearch(userMsg, r.tickers);
        return;
      }

      if (r.intent === "chart") {
        const ticker = r.ticker || stateRef.current.focus_ticker;
        if (!ticker) {
          setMessages((prev) => [...prev, { type: "error", text: "Which stock? Try e.g. \"NVDA chart\"." }]);
          return;
        }
        await runChart(ticker, r.period || stateRef.current.last_period || "6mo");
        return;
      }

      if (r.intent === "answer") {
        await runAnswer(userMsg);
        return;
      }

      if (r.intent === "analyst") {
        await runAnalyst(userMsg);
        return;
      }

      if (r.intent === "other") {
        setMessages((prev) => [
          ...prev,
          { type: "assistant", text: "I can chart a stock (\"NVDA chart\"), evaluate your holdings, or answer questions about your stocks and analyst videos." },
        ]);
        return;
      }

      // evaluate
      if (holdings.length === 0) {
        setMessages((prev) => [...prev, { type: "error", text: "Add at least one stock to your portfolio first." }]);
        return;
      }
      // Resolve tickers: use router result, or fall back to focus_ticker, or all holdings
      const tickers = r.tickers?.length
        ? r.tickers
        : stateRef.current.focus_ticker
          ? [stateRef.current.focus_ticker]
          : holdings.map((h) => h.ticker);

      // Update focus_ticker if a single stock was selected
      if (tickers.length === 1) updateState({ focus_ticker: tickers[0] });

      await runEvaluate(userMsg, tickers);
    } finally {
      setLoading(false);
    }
  }

  return (
    <div className="flex flex-col h-full">
      {/* Messages */}
      <div className="flex-1 overflow-y-auto px-6 py-6 space-y-5">
        {messages.length === 0 && (
          <div className="h-full flex flex-col items-center justify-center text-center gap-3 pb-16">
            <div className="w-12 h-12 bg-blue-600 rounded-2xl flex items-center justify-center">
              <span className="text-white font-bold">SC</span>
            </div>
            <h2 className="text-lg font-semibold text-gray-900 dark:text-white">Welcome to StockChat</h2>
            <p className="text-sm text-gray-400 dark:text-gray-500 max-w-sm">
              Add your stocks in the portfolio panel, then ask about a stock, chart it, or ask what your analysts said.
            </p>
          </div>
        )}
        {messages.map((msg, i) => (
          <Message key={i} msg={msg} />
        ))}
        <div ref={bottomRef} />
      </div>

      {/* Input */}
      <form
        onSubmit={handleSubmit}
        className="px-4 py-4 border-t border-gray-200 dark:border-gray-800 flex gap-2 bg-white dark:bg-gray-900"
      >
        <input
          className="flex-1 border border-gray-200 dark:border-gray-700 bg-gray-50 dark:bg-gray-800 text-gray-900 dark:text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 placeholder:text-gray-400"
          placeholder="Ask about a stock, chart it, or ask what your analyst said…"
          value={input}
          onChange={(e) => setInput(e.target.value)}
          disabled={loading}
        />
        <button
          type="submit"
          disabled={loading || !input.trim()}
          className="bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white text-sm font-medium rounded-xl px-4 py-2.5 transition-colors flex items-center gap-1.5"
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
