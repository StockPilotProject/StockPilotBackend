/**
 * StockPilot brand mark — "SP" monogram on a dark glass badge with an
 * emerald glow. Reusable at any size.
 */
export default function Logo({ size = 40, glow = true, className = "" }) {
  return (
    <div
      className={`relative shrink-0 rounded-xl flex items-center justify-center overflow-hidden select-none group ${className}`}
      style={{
        width: size,
        height: size,
        background: "linear-gradient(135deg, #0c1622 0%, #060d14 100%)",
        border: "1px solid rgba(52, 211, 153, 0.28)",
        boxShadow: glow
          ? "0 0 22px rgba(16,185,129,0.22), inset 0 1px 0 rgba(255,255,255,0.06)"
          : "inset 0 1px 0 rgba(255,255,255,0.06)",
      }}
    >
      {/* faint diagonal sheen */}
      <div className="absolute inset-0 bg-gradient-to-br from-emerald-400/[0.04] to-transparent" />

      <span
        className="relative font-bold tracking-tight"
        style={{
          color: "#34d399",
          fontSize: Math.round(size * 0.4),
          lineHeight: 1,
        }}
      >
        SP
      </span>

      {/* base reflection line */}
      <div className="absolute bottom-0 inset-x-0 h-px bg-gradient-to-r from-transparent via-emerald-400/25 to-transparent" />
    </div>
  );
}
