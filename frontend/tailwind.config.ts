import type { Config } from "tailwindcss";

// Every colour is a CSS variable set in app/globals.css, so the light and dark
// themes swap in one place and components are written against roles.
const v = (name: string) => `rgb(var(--${name}) / <alpha-value>)`;

export default {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  darkMode: ["selector", '[data-theme="dark"]'],
  theme: {
    extend: {
      colors: {
        bg: v("bg"),
        panel: v("panel"),
        panel2: v("panel-2"),
        line: v("line"),
        line2: v("line-2"),
        ink: v("ink"),
        ink2: v("ink-2"),
        ink3: v("ink-3"),
        accept: v("accept"),
        reject: v("reject"),
        retry: v("retry"),
        focus: v("focus"),
        s1: v("s1"),
        s2: v("s2"),
        s3: v("s3"),
        s4: v("s4"),
        s5: v("s5"),
      },
      fontFamily: {
        display: ["var(--font-display)", "Segoe UI", "system-ui", "sans-serif"],
        mono: ["var(--font-mono)", "ui-monospace", "Consolas", "monospace"],
      },
      fontSize: {
        "2xs": ["0.6875rem", { lineHeight: "1rem" }],
      },
      borderRadius: { DEFAULT: "6px" },
    },
  },
  plugins: [],
} satisfies Config;
