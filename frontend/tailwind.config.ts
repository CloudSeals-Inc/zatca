import type { Config } from "tailwindcss";

export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        canvas: "rgb(var(--canvas) / <alpha-value>)",
        surface: "rgb(var(--surface) / <alpha-value>)",
        ink: "rgb(var(--ink) / <alpha-value>)",
        muted: "rgb(var(--muted) / <alpha-value>)",
        line: "rgb(var(--line) / <alpha-value>)",
        cobalt: "rgb(var(--cobalt) / <alpha-value>)",
        cyan: "rgb(var(--cyan) / <alpha-value>)",
        critical: "rgb(var(--critical) / <alpha-value>)",
        warning: "rgb(var(--warning) / <alpha-value>)",
        success: "rgb(var(--success) / <alpha-value>)",
      },
      boxShadow: {
        panel: "0 16px 40px rgba(11, 21, 36, 0.07)",
        focus: "0 0 0 3px rgba(47, 107, 255, 0.24)",
      },
      borderRadius: {
        panel: "8px",
      },
      fontFamily: {
        sans: ["Inter", "ui-sans-serif", "system-ui", "-apple-system", "BlinkMacSystemFont", "Segoe UI", "sans-serif"],
        mono: ["SFMono-Regular", "Cascadia Code", "Roboto Mono", "monospace"],
      },
    },
  },
  plugins: [],
} satisfies Config;
