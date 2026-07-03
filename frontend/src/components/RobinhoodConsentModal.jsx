function Check() {
  return (
    <svg className="w-4 h-4 text-green-500 flex-shrink-0 mt-0.5" fill="none" stroke="currentColor" strokeWidth={2.2} viewBox="0 0 24 24">
      <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
    </svg>
  );
}

export default function RobinhoodConsentModal({ open, onCancel, onConfirm }) {
  if (!open) return null;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/50" onClick={onCancel}>
      <div
        className="w-full max-w-md bg-white dark:bg-gray-900 rounded-2xl shadow-xl border border-gray-200 dark:border-gray-800 overflow-hidden"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="px-6 pt-6 pb-4 flex items-center gap-3">
          <div className="w-9 h-9 rounded-xl bg-[#00C805] flex items-center justify-center flex-shrink-0">
            <svg className="w-5 h-5 text-black" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" d="M13 10V3L4 14h7v7l9-11h-7z" />
            </svg>
          </div>
          <div>
            <h2 className="text-base font-semibold text-gray-900 dark:text-white">Connect to Robinhood</h2>
            <p className="text-xs text-gray-400 dark:text-gray-500">Here's exactly what happens</p>
          </div>
        </div>

        {/* Body */}
        <div className="px-6 space-y-4">
          <div className="flex gap-3">
            <Check />
            <div>
              <p className="text-sm font-medium text-gray-800 dark:text-gray-200">Read-only — we never trade</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">
                We only read your tickers and share counts to evaluate them. We never place trades or
                touch your money — even though the connection technically allows it.
              </p>
            </div>
          </div>

          <div className="flex gap-3">
            <Check />
            <div>
              <p className="text-sm font-medium text-gray-800 dark:text-gray-200">Nothing is stored</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">
                We don't store your Robinhood login or access token. We read your holdings once,
                then immediately forget the connection.
              </p>
            </div>
          </div>

          <div className="flex gap-3">
            <Check />
            <div>
              <p className="text-sm font-medium text-gray-800 dark:text-gray-200">Refresh means reconnect</p>
              <p className="text-xs text-gray-500 dark:text-gray-400">
                Because we keep no access, updating your holdings later means reconnecting through
                Robinhood again. That's intentional — it's what keeps your account safe.
              </p>
            </div>
          </div>

          <div className="rounded-xl bg-gray-50 dark:bg-gray-800/60 px-4 py-3">
            <p className="text-xs text-gray-500 dark:text-gray-400">
              You'll log in on <span className="font-medium text-gray-700 dark:text-gray-300">Robinhood's own site</span> —
              your credentials never touch StockPilot.
            </p>
          </div>
        </div>

        {/* Footer */}
        <div className="px-6 py-5 flex gap-3">
          <button
            onClick={onCancel}
            className="flex-1 text-sm font-medium border border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-300 hover:bg-gray-50 dark:hover:bg-gray-800 rounded-xl px-4 py-2.5 transition-colors"
          >
            Cancel
          </button>
          <button
            onClick={onConfirm}
            className="flex-1 text-sm font-semibold bg-[#00C805] hover:brightness-95 text-black rounded-xl px-4 py-2.5 transition"
          >
            Continue to Robinhood
          </button>
        </div>
      </div>
    </div>
  );
}
