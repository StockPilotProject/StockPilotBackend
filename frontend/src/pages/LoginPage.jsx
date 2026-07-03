import { useState } from "react";
import { useAuth } from "../context/AuthContext";
import Logo from "../components/Logo";

const GoogleIcon = () => (
  <svg className="w-5 h-5 shrink-0" viewBox="0 0 24 24">
    <path fill="#4285F4" d="M22.56 12.25c0-.78-.07-1.53-.2-2.25H12v4.26h5.92c-.26 1.37-1.04 2.53-2.21 3.31v2.77h3.57c2.08-1.92 3.28-4.74 3.28-8.09z" />
    <path fill="#34A853" d="M12 23c2.97 0 5.46-.98 7.28-2.66l-3.57-2.77c-.98.66-2.23 1.06-3.71 1.06-2.86 0-5.29-1.93-6.16-4.53H2.18v2.84C3.99 20.53 7.7 23 12 23z" />
    <path fill="#FBBC05" d="M5.84 14.09c-.22-.66-.35-1.36-.35-2.09s.13-1.43.35-2.09V7.07H2.18C1.43 8.55 1 10.22 1 12s.43 3.45 1.18 4.93l3.66-2.84z" />
    <path fill="#EA4335" d="M12 5.38c1.62 0 3.06.56 4.21 1.64l3.15-3.15C17.45 2.09 14.97 1 12 1 7.7 1 3.99 3.47 2.18 7.07l3.66 2.84c.87-2.6 3.3-4.53 6.16-4.53z" />
  </svg>
);

export default function LoginPage() {
  const { signInWithGoogle, signInWithEmail, signUpWithEmail } = useAuth();

  const [mode, setMode] = useState("signin"); // "signin" | "signup"
  const [firstName, setFirstName] = useState("");
  const [lastName, setLastName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const [sent, setSent] = useState(false);

  const isSignup = mode === "signup";
  const canSubmit = email && password && (!isSignup || (firstName.trim() && lastName.trim()));

  async function handleEmailSubmit(e) {
    e.preventDefault();
    if (!canSubmit || busy) return;
    setBusy(true);
    setError(null);
    try {
      if (isSignup) {
        const fullName = `${firstName.trim()} ${lastName.trim()}`;
        const { error, needsConfirmation } = await signUpWithEmail(email, password, fullName);
        if (error) setError(error.message);
        else if (needsConfirmation) setSent(true);
      } else {
        const { error } = await signInWithEmail(email, password);
        if (error) setError(error.message);
      }
    } finally {
      setBusy(false);
    }
  }

  function switchMode() {
    setMode(isSignup ? "signin" : "signup");
    setError(null);
    setSent(false);
  }

  async function handleOAuth(fn) {
    setError(null);
    // OAuth normally redirects away; an error here means the provider isn't
    // configured in Supabase.
    const { error } = (await fn()) || {};
    if (error) setError(error.message);
  }

  const inputCls =
    "w-full bg-slate-950/40 border border-white/10 rounded-xl px-4 py-2.5 text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-emerald-500/50 focus:ring-1 focus:ring-emerald-500/20 transition-all";

  return (
    <div className="h-screen flex items-center justify-center bg-gradient-to-tr from-slate-950 via-slate-900 to-emerald-950 px-4">
      <div className="w-full max-w-sm">
        <div className="flex flex-col items-center mb-8">
          <Logo size={56} className="mb-4" />
          <h1 className="text-2xl font-bold text-white tracking-tight">StockPilot</h1>
          <p className="text-sm text-slate-300 mt-2 text-center max-w-sm leading-relaxed">
            Track the analysts you follow, weighed against your own portfolio.
            Grounded evaluations with the reasoning behind them.
          </p>
        </div>

        <div className="rounded-2xl bg-white/5 backdrop-blur-xl border border-white/10 shadow-2xl p-6">
          {sent ? (
            <div className="text-center py-4">
              <div className="mx-auto w-11 h-11 rounded-full bg-emerald-500/15 border border-emerald-500/30 flex items-center justify-center mb-3">
                <svg className="w-5 h-5 text-emerald-400" fill="none" stroke="currentColor" strokeWidth={2} viewBox="0 0 24 24">
                  <path strokeLinecap="round" strokeLinejoin="round" d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z" />
                </svg>
              </div>
              <h2 className="text-sm font-semibold text-white mb-1">Check your inbox</h2>
              <p className="text-xs text-slate-400 leading-relaxed">
                We sent a confirmation link to <span className="text-slate-200">{email}</span>. Click it to activate your account.
              </p>
              <button
                onClick={() => { setSent(false); setMode("signin"); }}
                className="mt-4 text-xs text-emerald-400 hover:underline"
              >
                Back to sign in
              </button>
            </div>
          ) : (
            <>
              {/* Email / password */}
              <form onSubmit={handleEmailSubmit} className="flex flex-col gap-3">
                {isSignup && (
                  <div className="grid grid-cols-2 gap-2">
                    <input
                      className={inputCls}
                      type="text"
                      autoComplete="given-name"
                      placeholder="First name"
                      value={firstName}
                      onChange={(e) => setFirstName(e.target.value)}
                    />
                    <input
                      className={inputCls}
                      type="text"
                      autoComplete="family-name"
                      placeholder="Last name"
                      value={lastName}
                      onChange={(e) => setLastName(e.target.value)}
                    />
                  </div>
                )}
                <input
                  className={inputCls}
                  type="email"
                  autoComplete="email"
                  placeholder="Email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                />
                <input
                  className={inputCls}
                  type="password"
                  autoComplete={isSignup ? "new-password" : "current-password"}
                  placeholder="Password"
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                />

                {error && (
                  <p className="text-xs text-rose-400 leading-snug">{error}</p>
                )}

                <button
                  type="submit"
                  disabled={busy || !canSubmit}
                  className="w-full py-2.5 rounded-xl bg-emerald-500 hover:bg-emerald-400 disabled:opacity-40 disabled:cursor-not-allowed text-slate-950 font-bold text-sm tracking-wide shadow-lg shadow-emerald-500/10 active:scale-[0.99] transition-all"
                >
                  {busy ? "Please wait…" : isSignup ? "Create account" : "Sign in"}
                </button>
              </form>

              <p className="text-xs text-slate-400 text-center mt-3">
                {isSignup ? "Already have an account?" : "New to StockPilot?"}{" "}
                <button onClick={switchMode} className="text-emerald-400 hover:underline font-medium">
                  {isSignup ? "Sign in" : "Create one"}
                </button>
              </p>

              {/* Divider */}
              <div className="flex items-center gap-3 my-5">
                <span className="h-px flex-1 bg-white/10" />
                <span className="text-[10px] uppercase tracking-widest text-slate-500">or</span>
                <span className="h-px flex-1 bg-white/10" />
              </div>

              {/* OAuth */}
              <button
                onClick={() => handleOAuth(signInWithGoogle)}
                className="w-full flex items-center justify-center gap-3 bg-white/5 border border-white/10 hover:border-emerald-500/30 hover:bg-emerald-500/5 text-slate-200 font-medium text-sm rounded-xl px-4 py-3 transition-all duration-200"
              >
                <GoogleIcon />
                Continue with Google
              </button>
            </>
          )}
        </div>
      </div>
    </div>
  );
}
