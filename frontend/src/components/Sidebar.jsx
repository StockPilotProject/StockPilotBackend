import { useState } from "react";
import { NavLink } from "react-router-dom";
import { useAuth } from "../context/AuthContext";
import Logo from "./Logo";

const NAV = [
  {
    to: "/chat",
    label: "Chat",
    icon: "M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z",
  },
  {
    to: "/dashboard",
    label: "Dashboard",
    icon: "M9 19v-6a2 2 0 00-2-2H5a2 2 0 00-2 2v6a2 2 0 002 2h2a2 2 0 002-2zm0 0V9a2 2 0 012-2h2a2 2 0 012 2v10m-6 0a2 2 0 002 2h2a2 2 0 002-2m0 0V5a2 2 0 012-2h2a2 2 0 012 2v14a2 2 0 01-2 2h-2a2 2 0 01-2-2z",
  },
  {
    to: "/analysts",
    label: "Analysts",
    icon: "M17 20h5v-2a3 3 0 00-5.356-1.857M17 20H7m10 0v-2c0-.656-.126-1.283-.356-1.857M7 20H2v-2a3 3 0 015.356-1.857M7 20v-2c0-.656.126-1.283.356-1.857m0 0a5.002 5.002 0 019.288 0M15 7a3 3 0 11-6 0 3 3 0 016 0zm6 3a2 2 0 11-4 0 2 2 0 014 0zM7 10a2 2 0 11-4 0 2 2 0 014 0z",
  },
  {
    to: "/brokers",
    label: "Brokers",
    icon: "M19 21V5a2 2 0 00-2-2H7a2 2 0 00-2 2v16m14 0h2m-2 0h-5m-9 0H3m2 0h5M9 7h1m-1 4h1m4-4h1m-1 4h1m-5 10h3v-4H9v4z",
  },
];

export default function Sidebar() {
  const { user, signOut } = useAuth();
  const [expanded, setExpanded] = useState(false);

  const name = user?.user_metadata?.full_name || user?.email || "User";
  // First + last name initials (falls back to first two chars for single-word / email).
  const parts = name.trim().split(/\s+/);
  const initials = (
    parts.length > 1
      ? parts[0][0] + parts[parts.length - 1][0]
      : name.slice(0, 2)
  ).toUpperCase();

  return (
    <aside
      className={`relative h-full flex flex-col justify-between p-4 rounded-2xl bg-white/5 backdrop-blur-xl border border-white/10 shadow-2xl transition-all duration-300 ease-out z-20 ${
        expanded ? "w-64" : "w-20"
      }`}
    >
      {/* Chevron toggle — right edge center */}
      <button
        onClick={() => setExpanded(v => !v)}
        className="absolute -right-3 top-1/2 -translate-y-1/2 h-6 w-6 rounded-full bg-slate-900/80 border border-white/20 flex items-center justify-center text-slate-400 hover:text-emerald-400 transition-colors shadow-lg z-30"
        aria-label={expanded ? "Collapse sidebar" : "Expand sidebar"}
      >
        <svg
          className={`h-3.5 w-3.5 transition-transform duration-300 ${expanded ? "rotate-180" : ""}`}
          fill="none" viewBox="0 0 24 24" stroke="currentColor"
        >
          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2.5" d="M9 5l7 7-7 7" />
        </svg>
      </button>

      <div className="flex flex-col gap-8">
        {/* Logo */}
        <div className="flex items-center gap-4 px-2">
          <Logo size={40} />
          {expanded && (
            <span className="font-bold text-lg tracking-wide text-white">
              StockPilot
            </span>
          )}
        </div>

        {/* Nav */}
        <nav className="flex flex-col gap-2">
          {NAV.map(({ to, label, icon }) => (
            <NavLink
              key={to}
              to={to}
              data-tour={to === "/analysts" ? "analysts" : undefined}
              className={({ isActive }) =>
                `w-full flex items-center gap-4 p-3 rounded-xl transition-all duration-200 cursor-pointer border ${
                  isActive
                    ? "bg-emerald-500/15 border-emerald-500/30 text-emerald-400 font-semibold shadow-lg shadow-emerald-500/5"
                    : "bg-transparent border-transparent text-slate-400 hover:text-white hover:bg-white/5"
                }`
              }
            >
              <svg className="h-5 w-5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth="2" d={icon} />
              </svg>
              {expanded && <span className="text-sm tracking-wide">{label}</span>}
            </NavLink>
          ))}
        </nav>
      </div>

      {/* User footer */}
      <div className="flex items-center gap-3 p-2 rounded-xl bg-white/5 border border-white/5 overflow-hidden">
        {user?.user_metadata?.avatar_url ? (
          <img
            src={user.user_metadata.avatar_url}
            alt={name}
            className="h-9 w-9 shrink-0 rounded-lg object-cover border border-white/20 shadow-md"
          />
        ) : (
          <div className="h-9 w-9 shrink-0 rounded-lg bg-white/10 border border-white/20 flex items-center justify-center text-xs font-bold text-slate-300">
            {initials}
          </div>
        )}
        {expanded && (
          <div className="flex flex-col overflow-hidden flex-1 min-w-0">
            <span className="text-xs font-bold whitespace-nowrap text-slate-200 truncate">{name}</span>
            <button
              onClick={signOut}
              className="text-[10px] text-slate-400 hover:text-rose-400 transition-colors text-left tracking-wider"
            >
              Sign out
            </button>
          </div>
        )}
      </div>
    </aside>
  );
}
