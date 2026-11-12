"use client";

import {
  BookOpen,
  FlaskConical,
  Gauge,
  GitCompareArrows,
  LayoutDashboard,
  Menu,
  Moon,
  Network,
  Rows3,
  Sun,
  X,
} from "lucide-react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { type ReactNode, useEffect, useState } from "react";

import { cx } from "@/components/ui";
import { useApi } from "@/lib/api";

const NAV = [
  { href: "/", label: "Overview", icon: LayoutDashboard, match: (p: string) => p === "/" },
  { href: "/runs/", label: "Runs", icon: Rows3, match: (p: string) => /^\/(runs|run|passage)\//.test(p) },
  { href: "/graph/", label: "Knowledge graph", icon: Network, match: (p: string) => p.startsWith("/graph") },
  { href: "/compare/", label: "Compare runs", icon: GitCompareArrows, match: (p: string) => p.startsWith("/compare") },
  { href: "/detector/", label: "Detector", icon: Gauge, match: (p: string) => p.startsWith("/detector") },
  { href: "/check/", label: "Try a triple", icon: FlaskConical, match: (p: string) => p.startsWith("/check") },
  { href: "/reasons/", label: "Reason codes", icon: BookOpen, match: (p: string) => p.startsWith("/reasons") },
];

function useTheme() {
  const [theme, setTheme] = useState<"dark" | "light">("dark");
  useEffect(() => {
    setTheme(document.documentElement.dataset.theme === "light" ? "light" : "dark");
  }, []);
  const toggle = () => {
    const next = theme === "dark" ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try {
      localStorage.setItem("verikg-theme", next);
    } catch {
      /* private window: the choice just isn't remembered */
    }
    setTheme(next);
  };
  return { theme, toggle };
}

function ApiStatus() {
  const { data, error } = useApi<{ ok: boolean; runs: number }>("/api/health");
  const state = error ? "down" : data ? "up" : "wait";
  return (
    <div className="flex items-center gap-2 font-mono text-[11px] text-ink3" role="status">
      <span
        aria-hidden
        className={cx("h-1.5 w-1.5 rounded-full", state === "up" ? "bg-accept" : state === "down" ? "bg-reject" : "bg-ink3")}
      />
      {state === "up" ? `API connected · ${data!.runs} runs` : state === "down" ? "API offline" : "Connecting…"}
    </div>
  );
}

export function Shell({ children }: { children: ReactNode }) {
  const path = usePathname() || "/";
  const { theme, toggle } = useTheme();
  const [open, setOpen] = useState(false);
  useEffect(() => setOpen(false), [path]);

  const nav = (
    <nav aria-label="Main" className="flex flex-col gap-0.5">
      {NAV.map(({ href, label, icon: Icon, match }) => {
        const active = match(path);
        return (
          <Link
            key={href}
            href={href}
            aria-current={active ? "page" : undefined}
            className={cx(
              "flex items-center gap-3 rounded-md px-3 py-2 text-[14px] transition-colors",
              active ? "bg-panel2 font-medium text-ink" : "text-ink2 hover:bg-panel2/60 hover:text-ink",
            )}
          >
            <Icon size={16} aria-hidden className={active ? "text-focus" : undefined} />
            {label}
          </Link>
        );
      })}
    </nav>
  );

  const brand = (
    <Link href="/" className="flex items-baseline gap-0.5 text-[20px] font-bold tracking-tight text-ink">
      Veri<span className="text-accept">KG</span>
    </Link>
  );

  const themeButton = (
    <button
      type="button"
      onClick={toggle}
      className="btn px-2"
      aria-label={theme === "dark" ? "Switch to light theme" : "Switch to dark theme"}
      title={theme === "dark" ? "Light theme" : "Dark theme"}
    >
      {theme === "dark" ? <Sun size={15} aria-hidden /> : <Moon size={15} aria-hidden />}
    </button>
  );

  return (
    <div className="min-h-screen lg:grid lg:grid-cols-[232px_1fr]">
      <a href="#main" className="sr-only focus:not-sr-only focus:fixed focus:left-3 focus:top-3 focus:z-50 focus:rounded focus:bg-panel focus:px-3 focus:py-2">
        Skip to content
      </a>

      {/* desktop sidebar */}
      <aside className="sticky top-0 hidden h-screen flex-col border-r border-line bg-panel px-3 py-5 lg:flex">
        <div className="mb-1 px-3">{brand}</div>
        <p className="mb-6 px-3 text-[12px] leading-snug text-ink3">Verified knowledge-graph extraction from biomedical text</p>
        {nav}
        <div className="mt-auto space-y-3 px-3">
          <ApiStatus />
          <div className="flex items-center justify-between">
            <span className="font-mono text-[11px] text-ink3">Read-only · local</span>
            {themeButton}
          </div>
        </div>
      </aside>

      {/* mobile top bar */}
      <div className="sticky top-0 z-30 flex items-center justify-between border-b border-line bg-panel px-4 py-3 lg:hidden">
        {brand}
        <div className="flex items-center gap-2">
          {themeButton}
          <button type="button" className="btn px-2" aria-label={open ? "Close menu" : "Open menu"} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
            {open ? <X size={16} aria-hidden /> : <Menu size={16} aria-hidden />}
          </button>
        </div>
      </div>
      {open && (
        <div className="border-b border-line bg-panel px-3 py-3 lg:hidden">
          {nav}
          <div className="mt-3 px-3">
            <ApiStatus />
          </div>
        </div>
      )}

      <main id="main" className="min-w-0 px-4 py-6 sm:px-6 lg:px-10 lg:py-8">
        <div className="mx-auto max-w-[1240px]">{children}</div>
      </main>
    </div>
  );
}
