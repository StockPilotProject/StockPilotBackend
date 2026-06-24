import { createContext, useContext, useState, useEffect, useCallback } from "react";
import { useAuth } from "./AuthContext";
import * as db from "../lib/db";

const PortfolioContext = createContext();

export function PortfolioProvider({ children }) {
  const { user } = useAuth();
  const [holdings, setHoldings] = useState([]);
  const [loading, setLoading] = useState(true);

  // Load holdings from Supabase when the user logs in
  useEffect(() => {
    if (!user) {
      setHoldings([]);
      setLoading(false);
      return;
    }
    setLoading(true);
    db.fetchHoldings()
      .then(setHoldings)
      .catch((e) => console.error("[portfolio] load failed", e))
      .finally(() => setLoading(false));
  }, [user]);

  const addHolding = useCallback(
    async (holding) => {
      if (!user) return;
      const saved = await db.addHolding(holding, user.id);
      setHoldings((prev) => {
        const without = prev.filter((h) => h.ticker !== saved.ticker);
        return [...without, saved];
      });
    },
    [user]
  );

  const removeHolding = useCallback(async (ticker) => {
    await db.removeHolding(ticker);
    setHoldings((prev) => prev.filter((h) => h.ticker !== ticker));
  }, []);

  return (
    <PortfolioContext.Provider
      value={{ holdings, loading, addHolding, removeHolding }}
    >
      {children}
    </PortfolioContext.Provider>
  );
}

export const usePortfolio = () => useContext(PortfolioContext);
