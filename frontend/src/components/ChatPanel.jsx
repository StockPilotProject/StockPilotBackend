import { useState, useRef, useEffect } from "react";
import EvaluationCard from "./EvaluationCard";
import { evaluatePortfolio } from "../api";
import { saveEvaluations } from "../lib/db";
import { useAuth } from "../context/AuthContext";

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

  if (msg.type === "thinking") {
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
          <span>Analyzing your portfolio…</span>
        </div>
      </div>
    );
  }

  return null;
}

export default function ChatPanel({ holdings }) {
  const { user } = useAuth();
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState("");
  const [loading, setLoading] = useState(false);
  const bottomRef = useRef(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  async function handleSubmit(e) {
    e.preventDefault();
    if (!input.trim() || loading) return;

    if (holdings.length === 0) {
      setMessages((prev) => [
        ...prev,
        { type: "user", text: input },
        { type: "error", text: "Please add at least one stock to your portfolio first." },
      ]);
      setInput("");
      return;
    }

    const userMsg = input.trim();
    setInput("");
    setMessages((prev) => [...prev, { type: "user", text: userMsg }, { type: "thinking" }]);
    setLoading(true);

    try {
      const { report, invalidTickers, youtubeSource } = await evaluatePortfolio({
        userId: "user_1",
        context: userMsg,
        portfolio: holdings,
      });

      // Persist evaluations to Supabase (append-only history)
      try {
        await saveEvaluations(report.evaluations, {
          userId: user.id,
          context: userMsg,
          youtubeSource,
        });
      } catch (e) {
        console.error("[evaluations] save failed", e);
      }

      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking"),
        { type: "evaluations", evaluations: report.evaluations, invalidTickers, youtubeSource },
      ]);
    } catch {
      setMessages((prev) => [
        ...prev.filter((m) => m.type !== "thinking"),
        { type: "error", text: "Could not reach the StockChat server. Make sure the backend is running on port 8000." },
      ]);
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
              Add your stocks in the portfolio panel, then describe a market context or paste a YouTube analyst video URL.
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
          placeholder="Describe a context or paste a YouTube URL…"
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
          Evaluate
        </button>
      </form>
    </div>
  );
}
