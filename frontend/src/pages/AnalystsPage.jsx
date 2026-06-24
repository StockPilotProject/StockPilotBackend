import { useState, useEffect } from "react";
import { useAuth } from "../context/AuthContext";
import * as db from "../lib/db";

const PLATFORMS = [
  {
    key: "youtube",
    label: "YouTube",
    placeholder: "https://youtube.com/@channelname",
    color: "text-red-500",
    icon: (
      <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
        <path d="M23.498 6.186a3.016 3.016 0 00-2.122-2.136C19.505 3.545 12 3.545 12 3.545s-7.505 0-9.377.505A3.017 3.017 0 00.502 6.186C0 8.07 0 12 0 12s0 3.93.502 5.814a3.016 3.016 0 002.122 2.136c1.871.505 9.376.505 9.376.505s7.505 0 9.377-.505a3.015 3.015 0 002.122-2.136C24 15.93 24 12 24 12s0-3.93-.502-5.814zM9.545 15.568V8.432L15.818 12l-6.273 3.568z" />
      </svg>
    ),
  },
  {
    key: "twitter",
    label: "Twitter / X",
    placeholder: "@analysthandle",
    color: "text-sky-500",
    icon: (
      <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
        <path d="M18.244 2.25h3.308l-7.227 8.26 8.502 11.24H16.17l-5.214-6.817L4.99 21.75H1.68l7.73-8.835L1.254 2.25H8.08l4.713 6.231zm-1.161 17.52h1.833L7.084 4.126H5.117z" />
      </svg>
    ),
  },
  {
    key: "instagram",
    label: "Instagram",
    placeholder: "@analysthandle",
    color: "text-pink-500",
    icon: (
      <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
        <path d="M12 2.163c3.204 0 3.584.012 4.85.07 3.252.148 4.771 1.691 4.919 4.919.058 1.265.069 1.645.069 4.849 0 3.205-.012 3.584-.069 4.849-.149 3.225-1.664 4.771-4.919 4.919-1.266.058-1.644.07-4.85.07-3.204 0-3.584-.012-4.849-.07-3.26-.149-4.771-1.699-4.919-4.92-.058-1.265-.07-1.644-.07-4.849 0-3.204.013-3.583.07-4.849.149-3.227 1.664-4.771 4.919-4.919 1.266-.057 1.645-.069 4.849-.069zM12 0C8.741 0 8.333.014 7.053.072 2.695.272.273 2.69.073 7.052.014 8.333 0 8.741 0 12c0 3.259.014 3.668.072 4.948.2 4.358 2.618 6.78 6.98 6.98C8.333 23.986 8.741 24 12 24c3.259 0 3.668-.014 4.948-.072 4.354-.2 6.782-2.618 6.979-6.98.059-1.28.073-1.689.073-4.948 0-3.259-.014-3.667-.072-4.947-.196-4.354-2.617-6.78-6.979-6.98C15.668.014 15.259 0 12 0zm0 5.838a6.162 6.162 0 100 12.324 6.162 6.162 0 000-12.324zM12 16a4 4 0 110-8 4 4 0 010 8zm6.406-11.845a1.44 1.44 0 100 2.881 1.44 1.44 0 000-2.881z" />
      </svg>
    ),
  },
];

function AnalystCard({ analyst, onRemove }) {
  const platform = PLATFORMS.find((p) => p.key === analyst.platform);
  return (
    <div className="flex items-center justify-between bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-xl px-4 py-3">
      <div className="flex items-center gap-3">
        <span className={platform?.color}>{platform?.icon}</span>
        <div>
          <p className="text-sm font-medium text-gray-900 dark:text-white">{analyst.handle}</p>
          <p className="text-xs text-gray-400 dark:text-gray-500 capitalize">{analyst.platform}</p>
        </div>
      </div>
      <div className="flex items-center gap-2">
        <span className="text-xs bg-gray-100 dark:bg-gray-800 text-gray-500 dark:text-gray-400 px-2 py-0.5 rounded-full">
          Monitoring soon
        </span>
        <button
          onClick={() => onRemove(analyst.id)}
          className="text-gray-300 dark:text-gray-600 hover:text-red-400 transition-colors text-lg leading-none"
        >
          ×
        </button>
      </div>
    </div>
  );
}

export default function AnalystsPage() {
  const { user } = useAuth();
  const [analysts, setAnalysts] = useState([]);
  const [platform, setPlatform] = useState("youtube");
  const [handle, setHandle] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!user) return;
    db.fetchAnalysts()
      .then(setAnalysts)
      .catch((e) => console.error("[analysts] load failed", e));
  }, [user]);

  async function addAnalyst(e) {
    e.preventDefault();
    if (!handle.trim() || !user) return;
    setSaving(true);
    try {
      const saved = await db.addAnalyst(
        { platform, handle: handle.trim(), url: null },
        user.id
      );
      setAnalysts((prev) => [...prev, saved]);
      setHandle("");
    } catch (err) {
      console.error("[analysts] add failed", err);
    } finally {
      setSaving(false);
    }
  }

  async function removeAnalyst(id) {
    try {
      await db.removeAnalyst(id);
      setAnalysts((prev) => prev.filter((a) => a.id !== id));
    } catch (err) {
      console.error("[analysts] remove failed", err);
    }
  }

  const byPlatform = PLATFORMS.map((p) => ({
    ...p,
    items: analysts.filter((a) => a.platform === p.key),
  }));

  return (
    <div className="flex-1 overflow-y-auto p-6 bg-gray-50 dark:bg-gray-950">
      <h1 className="text-xl font-bold text-gray-900 dark:text-white mb-1">Analysts</h1>
      <p className="text-sm text-gray-400 dark:text-gray-500 mb-6">
        Add the analysts you follow. StockChat will monitor their content and evaluate your portfolio against their insights.
      </p>

      {/* Coming soon banner */}
      <div className="bg-blue-50 dark:bg-blue-950/40 border border-blue-200 dark:border-blue-900 rounded-2xl px-5 py-4 mb-6 flex items-start gap-3">
        <svg className="w-5 h-5 text-blue-500 mt-0.5 flex-shrink-0" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
          <path strokeLinecap="round" strokeLinejoin="round" d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z" />
        </svg>
        <div>
          <p className="text-sm font-medium text-blue-700 dark:text-blue-300">Background monitoring coming soon</p>
          <p className="text-xs text-blue-500 dark:text-blue-400 mt-0.5">
            You can add your analysts now. Once monitoring is live, StockChat will automatically pull their latest content and evaluate your portfolio against it daily.
          </p>
        </div>
      </div>

      {/* Add form */}
      <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-5 mb-6">
        <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-300 mb-4">Add an analyst</h2>
        <form onSubmit={addAnalyst} className="space-y-3">
          {/* Platform selector */}
          <div className="flex gap-2">
            {PLATFORMS.map((p) => (
              <button
                key={p.key}
                type="button"
                onClick={() => setPlatform(p.key)}
                className={`flex items-center gap-2 px-3 py-2 rounded-xl text-sm font-medium border transition-colors ${
                  platform === p.key
                    ? "border-blue-500 bg-blue-50 dark:bg-blue-950/40 text-blue-600 dark:text-blue-400"
                    : "border-gray-200 dark:border-gray-700 text-gray-500 dark:text-gray-400 hover:border-gray-300 dark:hover:border-gray-600"
                }`}
              >
                <span className={p.color}>{p.icon}</span>
                <span className="hidden sm:block">{p.label}</span>
              </button>
            ))}
          </div>

          {/* Handle input */}
          <div className="flex gap-2">
            <input
              className="flex-1 border border-gray-200 dark:border-gray-700 bg-white dark:bg-gray-800 text-gray-900 dark:text-white rounded-xl px-4 py-2.5 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 placeholder:text-gray-400"
              placeholder={PLATFORMS.find((p) => p.key === platform)?.placeholder}
              value={handle}
              onChange={(e) => setHandle(e.target.value)}
            />
            <button
              type="submit"
              disabled={!handle.trim() || saving}
              className="bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white text-sm font-medium rounded-xl px-5 py-2.5 transition-colors"
            >
              {saving ? "Adding…" : "Add"}
            </button>
          </div>
        </form>
      </div>

      {/* Analysts list grouped by platform */}
      {byPlatform.map(({ key, label, items, icon, color }) => (
        items.length > 0 && (
          <div key={key} className="mb-6">
            <div className="flex items-center gap-2 mb-3">
              <span className={color}>{icon}</span>
              <h3 className="text-sm font-semibold text-gray-700 dark:text-gray-300">{label}</h3>
              <span className="text-xs text-gray-400 dark:text-gray-500">({items.length})</span>
            </div>
            <div className="space-y-2">
              {items.map((a) => (
                <AnalystCard key={a.id} analyst={a} onRemove={removeAnalyst} />
              ))}
            </div>
          </div>
        )
      ))}

      {analysts.length === 0 && (
        <div className="text-center py-16 text-sm text-gray-400 dark:text-gray-500">
          No analysts added yet. Add your first one above.
        </div>
      )}
    </div>
  );
}
