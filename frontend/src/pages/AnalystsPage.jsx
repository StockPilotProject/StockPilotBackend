import { useState, useEffect, useCallback } from "react";
import { useAuth } from "../context/AuthContext";
import * as db from "../lib/db";

const PLATFORMS = [
  {
    key: "youtube",
    label: "YouTube",
    placeholder: "@channelname or full YouTube URL",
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
    soon: true,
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
    soon: true,
    icon: (
      <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
        <path d="M12 2.163c3.204 0 3.584.012 4.85.07 3.252.148 4.771 1.691 4.919 4.919.058 1.265.069 1.645.069 4.849 0 3.205-.012 3.584-.069 4.849-.149 3.225-1.664 4.771-4.919 4.919-1.266.058-1.644.07-4.85.07-3.204 0-3.584-.012-4.849-.07-3.26-.149-4.771-1.699-4.919-4.92-.058-1.265-.07-1.644-.07-4.849 0-3.204.013-3.583.07-4.849.149-3.227 1.664-4.771 4.919-4.919 1.266-.057 1.645-.069 4.849-.069zM12 0C8.741 0 8.333.014 7.053.072 2.695.272.273 2.69.073 7.052.014 8.333 0 8.741 0 12c0 3.259.014 3.668.072 4.948.2 4.358 2.618 6.78 6.98 6.98C8.333 23.986 8.741 24 12 24c3.259 0 3.668-.014 4.948-.072 4.354-.2 6.782-2.618 6.979-6.98.059-1.28.073-1.689.073-4.948 0-3.259-.014-3.667-.072-4.947-.196-4.354-2.617-6.78-6.979-6.98C15.668.014 15.259 0 12 0zm0 5.838a6.162 6.162 0 100 12.324 6.162 6.162 0 000-12.324zM12 16a4 4 0 110-8 4 4 0 010 8zm6.406-11.845a1.44 1.44 0 100 2.881 1.44 1.44 0 000-2.881z" />
      </svg>
    ),
  },
];

function AnalystCard({ analyst, onRemove, onSync }) {
  const platform = PLATFORMS.find((p) => p.key === analyst.platform);
  const [syncing, setSyncing] = useState(false);
  const [syncResult, setSyncResult] = useState(null);

  async function handleSync() {
    setSyncing(true);
    setSyncResult(null);
    try {
      const result = await db.syncAnalyst(analyst.id);
      setSyncResult(result);
      if (onSync) onSync();
    } catch (e) {
      setSyncResult({ errors: [e.message || "Sync failed"] });
    } finally {
      setSyncing(false);
    }
  }

  const lastFetched = analyst.last_fetched
    ? new Date(analyst.last_fetched).toLocaleDateString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" })
    : null;

  return (
    <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-xl px-4 py-3 space-y-2">
      <div className="flex items-center justify-between">
        <div className="flex items-center gap-3">
          <span className={platform?.color}>{platform?.icon}</span>
          <div>
            <p className="text-sm font-medium text-gray-900 dark:text-white">{analyst.handle}</p>
            <p className="text-xs text-gray-400 dark:text-gray-500 capitalize">
              {analyst.platform}
              {lastFetched && <span className="ml-2">· Last synced {lastFetched}</span>}
              {!lastFetched && <span className="ml-2">· Never synced</span>}
            </p>
          </div>
        </div>
        <div className="flex items-center gap-2">
          {analyst.platform === "youtube" && (
            <button
              onClick={handleSync}
              disabled={syncing}
              className="flex items-center gap-1.5 text-xs font-medium px-3 py-1.5 rounded-lg border border-gray-200 dark:border-gray-700 text-gray-600 dark:text-gray-300 hover:border-blue-400 hover:text-blue-600 dark:hover:text-blue-400 disabled:opacity-40 transition-colors"
            >
              {syncing ? (
                <span className="w-3 h-3 border border-current border-t-transparent rounded-full animate-spin" />
              ) : (
                <svg className="w-3 h-3" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                </svg>
              )}
              {syncing ? "Syncing…" : "Sync now"}
            </button>
          )}
          <button
            onClick={() => onRemove(analyst.id)}
            className="text-gray-300 dark:text-gray-600 hover:text-red-400 transition-colors text-lg leading-none"
          >
            ×
          </button>
        </div>
      </div>

      {syncResult && (
        <div className={`text-xs px-3 py-2 rounded-lg ${
          syncResult.errors?.length
            ? "bg-red-50 dark:bg-red-950/30 text-red-600 dark:text-red-400"
            : "bg-green-50 dark:bg-green-950/30 text-green-700 dark:text-green-400"
        }`}>
          {syncResult.errors?.length
            ? syncResult.errors.join(", ")
            : `Synced: ${syncResult.videos_processed} video(s) · ${syncResult.facts_saved} fact(s) · ${syncResult.strategies_saved} strategy/ies`
          }
        </div>
      )}
    </div>
  );
}

export default function AnalystsPage() {
  const { user } = useAuth();
  const [analysts, setAnalysts] = useState([]);
  const [platform, setPlatform] = useState("youtube");
  const [handle, setHandle] = useState("");
  const [saving, setSaving] = useState(false);
  const [syncingAll, setSyncingAll] = useState(false);
  const [syncAllResult, setSyncAllResult] = useState(null);

  const loadAnalysts = useCallback(() => {
    if (!user) return;
    db.fetchAnalysts()
      .then(setAnalysts)
      .catch((e) => console.error("[analysts] load failed", e));
  }, [user]);

  useEffect(() => { loadAnalysts(); }, [loadAnalysts]);

  async function syncAll() {
    setSyncingAll(true);
    setSyncAllResult(null);
    try {
      const res = await db.syncAllAnalysts();
      setSyncAllResult(res);
      loadAnalysts();
    } catch (e) {
      setSyncAllResult({ error: e.message });
    } finally {
      setSyncingAll(false);
    }
  }

  async function addAnalyst(e) {
    e.preventDefault();
    if (!handle.trim() || !user) return;
    setSaving(true);
    try {
      const saved = await db.addAnalyst({ platform, handle: handle.trim(), url: null });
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
      <div className="flex items-start justify-between mb-1">
        <div>
          <h1 className="text-xl font-bold text-gray-900 dark:text-white">Analysts</h1>
          <p className="text-sm text-gray-400 dark:text-gray-500 mt-1">
            StockPilot monitors their YouTube channels daily and extracts facts + strategies into your knowledge base.
          </p>
        </div>
        {analysts.some((a) => a.platform === "youtube") && (
          <button
            onClick={syncAll}
            disabled={syncingAll}
            className="flex items-center gap-2 text-sm font-medium px-4 py-2 rounded-xl bg-blue-600 hover:bg-blue-700 disabled:opacity-40 text-white transition-colors"
          >
            {syncingAll ? (
              <span className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
            ) : (
              <svg className="w-4 h-4" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
              </svg>
            )}
            {syncingAll ? "Syncing all…" : "Sync all"}
          </button>
        )}
      </div>

      {syncAllResult && !syncingAll && (
        <div className="mt-3 mb-4 text-xs px-4 py-2.5 rounded-xl bg-green-50 dark:bg-green-950/30 text-green-700 dark:text-green-400">
          {syncAllResult.error
            ? syncAllResult.error
            : `Synced ${syncAllResult.synced} analyst(s) — `
              + syncAllResult.results?.map((r) =>
                  `${r.handle}: ${r.videos_processed} video(s), ${r.facts_saved} fact(s)`
                ).join(" · ")
          }
        </div>
      )}


      {/* Add form */}
      <div className="bg-white dark:bg-gray-900 border border-gray-200 dark:border-gray-800 rounded-2xl p-5 mb-6">
        <h2 className="text-sm font-semibold text-gray-700 dark:text-gray-300 mb-4">Add an analyst</h2>
        <form onSubmit={addAnalyst} className="space-y-3">
          {/* Platform selector */}
          <div className="flex gap-2">
            {PLATFORMS.map((p) =>
              p.soon ? (
                <div key={p.key} className="relative group">
                  <button
                    type="button"
                    disabled
                    aria-disabled="true"
                    tabIndex={-1}
                    className="flex items-center gap-2 px-3 py-2 rounded-xl text-sm font-medium border border-gray-200 dark:border-gray-700 text-gray-400 dark:text-gray-600 blur-[1.2px] opacity-60 cursor-not-allowed select-none"
                  >
                    <span className={p.color}>{p.icon}</span>
                    <span className="hidden sm:block">{p.label}</span>
                  </button>
                  <span className="pointer-events-none absolute -top-8 left-1/2 -translate-x-1/2 whitespace-nowrap rounded-md bg-gray-900 dark:bg-gray-700 text-white text-[10px] font-semibold px-2 py-1 opacity-0 group-hover:opacity-100 transition-opacity duration-150 shadow-lg z-10">
                    Coming soon
                  </span>
                </div>
              ) : (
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
              )
            )}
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
                <AnalystCard key={a.id} analyst={a} onRemove={removeAnalyst} onSync={loadAnalysts} />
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
