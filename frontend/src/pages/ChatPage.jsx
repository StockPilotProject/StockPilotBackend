import { useEffect, useState } from "react";
import { usePortfolio } from "../context/PortfolioContext";
import PortfolioPanel from "../components/PortfolioPanel";
import ChatPanel from "../components/ChatPanel";

export default function ChatPage() {
  const { holdings } = usePortfolio();
  const [panelOpen, setPanelOpen] = useState(true);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (params.has("broker")) {
      window.history.replaceState({}, "", window.location.pathname);
    }
  }, []);

  return (
    <div className="flex flex-1 h-full gap-4 overflow-hidden">
      {/* Portfolio panel — collapsible glass card */}
      {panelOpen && (
        <section data-tour="portfolio" className="w-80 h-full flex flex-col rounded-2xl bg-white/5 backdrop-blur-xl border border-white/10 shadow-2xl z-10 overflow-hidden">
          <PortfolioPanel onCollapse={() => setPanelOpen(false)} />
        </section>
      )}

      {/* Main chat canvas */}
      <main className="flex-1 h-full flex flex-col rounded-2xl bg-white/5 backdrop-blur-xl border border-white/10 shadow-2xl overflow-hidden relative z-10">
        <ChatPanel holdings={holdings} panelOpen={panelOpen} onOpenPanel={() => setPanelOpen(true)} />
      </main>
    </div>
  );
}
