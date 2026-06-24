import { createContext, useContext, useState, useEffect } from "react";

const PortfolioContext = createContext();

export function PortfolioProvider({ children }) {
  const [holdings, setHoldings] = useState(() => {
    try {
      return JSON.parse(localStorage.getItem("sc-portfolio") || "[]");
    } catch {
      return [];
    }
  });

  useEffect(() => {
    localStorage.setItem("sc-portfolio", JSON.stringify(holdings));
  }, [holdings]);

  return (
    <PortfolioContext.Provider value={{ holdings, setHoldings }}>
      {children}
    </PortfolioContext.Provider>
  );
}

export const usePortfolio = () => useContext(PortfolioContext);
