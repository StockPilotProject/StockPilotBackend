import { useEffect } from "react";
import { usePortfolio } from "../context/PortfolioContext";
import PortfolioPanel from "../components/PortfolioPanel";
import ChatPanel from "../components/ChatPanel";

export default function ChatPage() {
  const { holdings } = usePortfolio();

  // Clean up the ?broker=connected|error param after returning from OAuth.
  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.has("broker")) {
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, []);

  return (
    <div className="flex h-screen overflow-hidden">
      {/* Portfolio sidebar */}
      <div className="w-72 flex-shrink-0 border-r border-gray-200 dark:border-gray-800 bg-white dark:bg-gray-900 flex flex-col">
        <PortfolioPanel />
      </div>

      {/* Chat */}
      <div className="flex-1 flex flex-col bg-gray-50 dark:bg-gray-950 overflow-hidden">
        <ChatPanel holdings={holdings} />
      </div>
    </div>
  );
}
