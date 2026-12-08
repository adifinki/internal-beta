/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["IBM Plex Sans", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        mono: ["IBM Plex Mono", "ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      // Design tokens: see docs/ux-direction.md. Values live as CSS variables in index.css.
      colors: {
        base: "#0a0e17",
        "surface-0": "rgb(var(--surface-0) / <alpha-value>)",
        "surface-1": "rgb(var(--surface-1) / <alpha-value>)",
        "surface-2": "rgb(var(--surface-2) / <alpha-value>)",
        "surface-3": "rgb(var(--surface-3) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        "ink-1": "rgb(var(--ink-1) / <alpha-value>)",
        "ink-2": "rgb(var(--ink-2) / <alpha-value>)",
        "ink-3": "rgb(var(--ink-3) / <alpha-value>)",
        "ink-4": "rgb(var(--ink-4) / <alpha-value>)",
        accent: "rgb(var(--accent) / <alpha-value>)",
        gain: "rgb(var(--gain) / <alpha-value>)",
        loss: "rgb(var(--loss) / <alpha-value>)",
        caution: "rgb(var(--caution) / <alpha-value>)",
      },
      borderRadius: {
        "2xl": "16px",
        xl: "12px",
        lg: "10px",
      },
      boxShadow: {
        "card-hover": "0 8px 32px rgba(0,0,0,0.3)",
        "tab-active": "0 1px 3px rgba(0,0,0,0.2)",
        "glow-blue": "0 0 20px rgba(59,130,246,0.1)",
        "glow-green": "0 0 20px rgba(34,197,94,0.08)",
        "glow-red": "0 0 20px rgba(239,68,68,0.08)",
      },
    },
  },
  plugins: [],
};
