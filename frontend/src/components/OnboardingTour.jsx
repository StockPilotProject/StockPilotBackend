import { useState, useEffect, useLayoutEffect, useCallback } from "react";
import { useNavigate } from "react-router-dom";
import { useAuth } from "../context/AuthContext";

const STEPS = [
  {
    selector: '[data-tour="portfolio"]',
    title: "Build your portfolio",
    body: "Add the stocks you own here. StockPilot weighs each one against what your analysts are saying.",
  },
  {
    selector: '[data-tour="analysts"]',
    title: "Add your analysts",
    body: "Follow the analysts whose calls you track. StockPilot syncs their videos and pulls out their views on your stocks.",
    finishTo: "/analysts",
  },
];

const storageKey = (id) => `sp-onboarded:${id}`;
const TIP_W = 300;

export default function OnboardingTour() {
  const { user } = useAuth();
  const navigate = useNavigate();
  const [step, setStep] = useState(-1); // -1 = inactive
  const [rect, setRect] = useState(null);

  // Activate once, for first-time users, only on the chat screen (targets live there).
  useEffect(() => {
    if (!user) return;
    if (localStorage.getItem(storageKey(user.id))) return;
    if (window.location.pathname !== "/chat") return;
    const t = setTimeout(() => setStep(0), 450); // let the layout mount
    return () => clearTimeout(t);
  }, [user]);

  const active = step >= 0 && step < STEPS.length;
  const current = active ? STEPS[step] : null;
  const isLast = step === STEPS.length - 1;

  const measure = useCallback(() => {
    if (!current) return;
    const el = document.querySelector(current.selector);
    setRect(el ? el.getBoundingClientRect() : null);
  }, [current]);

  useLayoutEffect(() => {
    if (!active) return;
    measure();
    const onChange = () => measure();
    window.addEventListener("resize", onChange);
    window.addEventListener("scroll", onChange, true);
    const raf = requestAnimationFrame(measure);
    return () => {
      window.removeEventListener("resize", onChange);
      window.removeEventListener("scroll", onChange, true);
      cancelAnimationFrame(raf);
    };
  }, [active, step, measure]);

  const finish = useCallback((goTo) => {
    if (user) localStorage.setItem(storageKey(user.id), "1");
    setStep(-1);
    setRect(null);
    if (goTo) navigate(goTo);
  }, [user, navigate]);

  // Escape = skip the whole tour
  useEffect(() => {
    if (!active) return;
    const onKey = (e) => e.key === "Escape" && finish();
    window.addEventListener("keydown", onKey);
    return () => window.removeEventListener("keydown", onKey);
  }, [active, finish]);

  if (!active) return null;

  function advance() {
    if (isLast) finish(current.finishTo);
    else setStep((s) => s + 1);
  }
  function skipStep() {
    if (isLast) finish();
    else setStep((s) => s + 1);
  }

  // Tooltip placement: right of the target if there's room, else below.
  const pad = 8;
  let tipStyle = { left: "50%", top: "50%", transform: "translate(-50%, -50%)" };
  if (rect) {
    if (window.innerWidth - rect.right > TIP_W + 28) {
      tipStyle = { left: rect.right + 18, top: Math.max(16, rect.top + 20) };
    } else {
      tipStyle = {
        left: Math.min(Math.max(16, rect.left), window.innerWidth - TIP_W - 16),
        top: rect.bottom + 16,
      };
    }
  }

  return (
    <div className="fixed inset-0 z-[90]">
      {/* click blocker */}
      <div className="absolute inset-0" />

      {/* spotlight (or full dim if target missing) */}
      {rect ? (
        <div
          className="absolute rounded-2xl transition-all duration-300 ease-out"
          style={{
            left: rect.left - pad,
            top: rect.top - pad,
            width: rect.width + pad * 2,
            height: rect.height + pad * 2,
            boxShadow: "0 0 0 9999px rgba(3, 7, 12, 0.74)",
            border: "1.5px solid rgba(45, 212, 170, 0.65)",
            pointerEvents: "none",
          }}
        />
      ) : (
        <div className="absolute inset-0" style={{ background: "rgba(3,7,12,0.74)" }} />
      )}

      {/* tooltip */}
      <div
        className="absolute rounded-2xl bg-slate-900/95 backdrop-blur-xl border border-white/10 shadow-2xl p-5"
        style={{ width: TIP_W, maxWidth: "calc(100vw - 32px)", ...tipStyle }}
      >
        <span className="text-[10px] font-semibold uppercase tracking-widest text-emerald-400">
          Step {step + 1} of {STEPS.length}
        </span>
        <h3 className="text-base font-bold text-white mt-1.5 mb-1.5">{current.title}</h3>
        <p className="text-sm text-slate-300 leading-relaxed mb-4">{current.body}</p>

        <div className="flex items-center justify-between gap-2">
          <button
            onClick={() => finish()}
            className="text-xs text-slate-500 hover:text-slate-300 transition-colors"
          >
            Skip onboarding
          </button>
          <div className="flex items-center gap-1">
            <button
              onClick={skipStep}
              className="text-xs text-slate-400 hover:text-white transition-colors px-2.5 py-1.5"
            >
              Skip this step
            </button>
            <button
              onClick={advance}
              className="text-xs font-bold text-slate-950 bg-emerald-500 hover:bg-emerald-400 rounded-lg px-3.5 py-1.5 transition-colors"
            >
              {isLast ? "Finish" : "Next"}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
