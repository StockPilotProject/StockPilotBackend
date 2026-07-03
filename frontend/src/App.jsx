import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { ThemeProvider } from "./context/ThemeContext";
import { PortfolioProvider } from "./context/PortfolioContext";
import { AuthProvider, useAuth } from "./context/AuthContext";
import Sidebar from "./components/Sidebar";
import OnboardingTour from "./components/OnboardingTour";
import ChatPage from "./pages/ChatPage";
import DashboardPage from "./pages/DashboardPage";
import AnalystsPage from "./pages/AnalystsPage";
import BrokersPage from "./pages/BrokersPage";
import LoginPage from "./pages/LoginPage";

function Layout({ children }) {
  return (
    <div className="flex h-screen overflow-hidden bg-gradient-to-tr from-slate-950 via-slate-900 to-emerald-950 text-slate-100 antialiased p-4 gap-4">
      <Sidebar />
      <main className="flex-1 flex flex-col overflow-hidden">{children}</main>
      <OnboardingTour />
    </div>
  );
}

function Protected({ children }) {
  const { user, loading } = useAuth();

  if (loading) {
    return (
      <div className="h-screen flex items-center justify-center bg-bg">
        <div className="w-8 h-8 border-2 border-accent border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (!user) return <Navigate to="/login" replace />;
  return children;
}

function AppRoutes() {
  return (
    <Routes>
      <Route path="/login" element={<LoginPage />} />
      <Route path="/" element={<Navigate to="/chat" replace />} />
      <Route path="/chat" element={<Protected><Layout><ChatPage /></Layout></Protected>} />
      <Route path="/dashboard" element={<Protected><Layout><DashboardPage /></Layout></Protected>} />
      <Route path="/analysts" element={<Protected><Layout><AnalystsPage /></Layout></Protected>} />
      <Route path="/brokers" element={<Protected><Layout><BrokersPage /></Layout></Protected>} />
    </Routes>
  );
}

export default function App() {
  return (
    <ThemeProvider>
      <AuthProvider>
        <PortfolioProvider>
          <BrowserRouter>
            <AppRoutes />
          </BrowserRouter>
        </PortfolioProvider>
      </AuthProvider>
    </ThemeProvider>
  );
}
