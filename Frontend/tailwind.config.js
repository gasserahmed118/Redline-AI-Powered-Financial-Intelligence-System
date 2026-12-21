/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        display: [
          "Syne Variable",
          "Syne",
          "Segoe UI",
          "system-ui",
          "sans-serif",
        ],
        sans: [
          "DM Sans Variable",
          "DM Sans",
          "Segoe UI",
          "system-ui",
          "sans-serif",
        ],
      },
      colors: {
        ink: "var(--color-ink)",
        paper: "var(--color-paper)",
        amber: "var(--color-amber)",
        verified: "var(--color-verified)",
        conflict: "var(--color-conflict)",
        slate: "var(--color-slate)",
        surface: "var(--color-surface)",
        muted: "var(--color-muted)",
      },
      boxShadow: {
        line: "inset 0 1px 0 rgba(255,255,255,0.04)",
        card: "var(--shadow-card)",
      },
      borderRadius: {
        card: "var(--radius-card)",
      },
    },
  },
  plugins: [],
};
