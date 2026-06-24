const stanceStyles = {
  Hold:       "bg-yellow-100 dark:bg-yellow-900/30 text-yellow-800 dark:text-yellow-400 border-yellow-200 dark:border-yellow-800",
  Sell:       "bg-red-100   dark:bg-red-900/30   text-red-800   dark:text-red-400   border-red-200   dark:border-red-800",
  "Buy More": "bg-green-100 dark:bg-green-900/30 text-green-800 dark:text-green-400 border-green-200 dark:border-green-800",
};

const confidenceDot = {
  low:    "bg-gray-400",
  medium: "bg-yellow-400",
  high:   "bg-green-500",
};

export default function EvaluationCard({ evaluation }) {
  const { ticker, signal, stance, reasoning, confidence, source } = evaluation;

  return (
    <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-4 shadow-sm space-y-3">
      <div className="flex items-center justify-between">
        <span className="font-bold text-gray-900 dark:text-white text-lg">{ticker}</span>
        <span className={`text-xs font-semibold px-3 py-1 rounded-full border ${stanceStyles[stance] || "bg-gray-100 text-gray-700"}`}>
          {stance}
        </span>
      </div>

      <p className="text-sm text-gray-500 dark:text-gray-400 italic">{signal}</p>
      <p className="text-sm text-gray-700 dark:text-gray-300">{reasoning}</p>

      <div className="flex items-center justify-between pt-1 border-t border-gray-100 dark:border-gray-800">
        <span className="text-xs text-gray-400 dark:text-gray-500 truncate max-w-[70%]">{source}</span>
        <div className="flex items-center gap-1">
          <span className={`w-2 h-2 rounded-full ${confidenceDot[confidence] || "bg-gray-300"}`} />
          <span className="text-xs text-gray-400 dark:text-gray-500 capitalize">{confidence} confidence</span>
        </div>
      </div>
    </div>
  );
}
