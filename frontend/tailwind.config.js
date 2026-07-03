/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      colors: {
        bg:        "var(--bg)",
        surface:   "var(--surface)",
        "surface-2": "var(--surface-2)",
        "surface-3": "var(--surface-3)",
        accent:    "var(--accent)",
        "accent-dim": "var(--accent-dim)",
        positive:  "var(--positive)",
        negative:  "var(--negative)",
        warning:   "var(--warning)",
        ink:       "var(--text)",
        muted:     "var(--text-muted)",
        faint:     "var(--text-faint)",
        border:    "var(--border)",
      },
      fontFamily: {
        sans:  ["'Geist Sans'", "ui-sans-serif", "system-ui", "sans-serif"],
        mono:  ["'Geist Mono'", "ui-monospace", "'SF Mono'", "monospace"],
      },
      borderColor: {
        DEFAULT: "var(--border)",
      },
    },
  },
  plugins: [],
}
