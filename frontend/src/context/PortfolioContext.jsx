import { createContext, useContext, useState, useEffect, useCallback } from "react";
import { useAuth } from "./AuthContext";
import * as db from "../lib/db";
import * as broker from "../lib/brokerApi";

const PortfolioContext = createContext();

export function PortfolioProvider({ children }) {
  const { user } = useAuth();
  const [allHoldings, setAllHoldings] = useState([]);
  const [accounts, setAccounts] = useState([]); // connected broker accounts
  const [loading, setLoading] = useState(true);

  const connectedBroker = accounts[0] || null; // single broker for now
  const isConnected = !!connectedBroker;

  // Merge model when connected:
  //   - show all broker holdings (source of truth for matching tickers)
  //   - plus manual holdings whose ticker the broker does NOT report
  // Manual holdings that match a broker ticker are suppressed (broker wins).
  // When not connected, show manual holdings only.
  const brokerHoldings = allHoldings.filter((h) => h.source?.startsWith("broker:"));
  const manualHoldings = allHoldings.filter((h) => !h.source || h.source === "manual");
  const brokerTickers = new Set(brokerHoldings.map((h) => h.ticker));

  const holdings = isConnected
    ? [...brokerHoldings, ...manualHoldings.filter((h) => !brokerTickers.has(h.ticker))]
    : manualHoldings;

  const reload = useCallback(async () => {
    if (!user) {
      setAllHoldings([]);
      setAccounts([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    try {
      const [holdingsData, statusData] = await Promise.all([
        db.fetchHoldings(),
        broker.getBrokerStatus().catch(() => ({ accounts: [] })),
      ]);
      setAllHoldings(holdingsData);
      setAccounts(statusData.accounts || []);
    } catch (e) {
      console.error("[portfolio] load failed", e);
    } finally {
      setLoading(false);
    }
  }, [user]);

  useEffect(() => {
    reload();
  }, [reload]);

  const addHolding = useCallback(
    async (holding) => {
      if (!user) return;
      const saved = await db.addHolding(holding);
      setAllHoldings((prev) => {
        const without = prev.filter((h) => h.ticker !== saved.ticker);
        return [...without, { ...saved, source: saved.source || "manual" }];
      });
    },
    [user]
  );

  const removeHolding = useCallback(async (ticker) => {
    await db.removeHolding(ticker);
    setAllHoldings((prev) => prev.filter((h) => h.ticker !== ticker));
  }, []);

  const connect = useCallback(async (brokerName) => {
    if (brokerName === "robinhood") {
      const res = await broker.robinhoodConnect();
      if (res.authorization_url) {
        // Real OAuth: redirect to Robinhood; the backend callback syncs holdings.
        window.location.href = res.authorization_url;
        return;
      }
      // Dev mock: holdings synced server-side already.
      await reload();
      return;
    }
    await broker.connectBroker(brokerName);
    await reload();
  }, [reload]);

  const sync = useCallback(async (brokerName) => {
    await broker.syncBroker(brokerName);
    await reload();
  }, [reload]);

  const disconnect = useCallback(async (brokerName) => {
    await broker.disconnectBroker(brokerName);
    await reload();
  }, [reload]);

  return (
    <PortfolioContext.Provider
      value={{
        holdings,
        loading,
        addHolding,
        removeHolding,
        // broker
        isConnected,
        connectedBroker,
        connect,
        sync,
        disconnect,
      }}
    >
      {children}
    </PortfolioContext.Provider>
  );
}

export const usePortfolio = () => useContext(PortfolioContext);
