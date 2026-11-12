"use client";

import { CircleAlert, CircleCheck, CircleHelp, CircleX, Lock, RefreshCw } from "lucide-react";
import Link from "next/link";
import { type ReactNode, useId, useState } from "react";

import { useReasons } from "@/lib/reasons";

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(" ");
}

// ── page furniture ───────────────────────────────────────────────────────

export function PageHeader({
  eyebrow,
  title,
  lead,
  actions,
}: {
  eyebrow?: ReactNode;
  title: ReactNode;
  lead?: ReactNode;
  actions?: ReactNode;
}) {
  return (
    <header className="mb-6 flex flex-wrap items-end justify-between gap-4">
      <div className="min-w-0 max-w-3xl">
        {eyebrow && <div className="eyebrow mb-2">{eyebrow}</div>}
        <h1 className="text-2xl font-semibold tracking-tight text-ink sm:text-[28px]">{title}</h1>
        {lead && <p className="mt-2 text-[15px] leading-relaxed text-ink2">{lead}</p>}
      </div>
      {actions && <div className="flex flex-wrap items-center gap-2">{actions}</div>}
    </header>
  );
}

export function Card({ children, className, id }: { children: ReactNode; className?: string; id?: string }) {
  return (
    <section id={id} className={cx("card p-5", className)}>
      {children}
    </section>
  );
}

export function CardTitle({ title, hint, aside }: { title: ReactNode; hint?: ReactNode; aside?: ReactNode }) {
  return (
    <div className="mb-4 flex items-start justify-between gap-3">
      <h2 className="flex items-center gap-1.5 text-[15px] font-semibold text-ink">
        {title}
        {hint && <Hint>{hint}</Hint>}
      </h2>
      {aside}
    </div>
  );
}

/** A "?" that explains the thing next to it, on hover and on keyboard focus. */
export function Hint({ children, label = "What is this?" }: { children: ReactNode; label?: string }) {
  const id = useId();
  const [open, setOpen] = useState(false);
  return (
    <span className="relative inline-flex" onMouseEnter={() => setOpen(true)} onMouseLeave={() => setOpen(false)}>
      <button
        type="button"
        aria-label={label}
        aria-describedby={open ? id : undefined}
        aria-expanded={open}
        onClick={() => setOpen((o) => !o)}
        onFocus={() => setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={(e) => e.key === "Escape" && setOpen(false)}
        className="rounded-full text-ink3 transition-colors hover:text-ink2"
      >
        <CircleHelp size={14} aria-hidden />
      </button>
      {open && (
        <span
          id={id}
          role="tooltip"
          className="absolute left-1/2 top-full z-40 mt-2 w-72 -translate-x-1/2 rounded-md border border-line2 bg-panel2 p-3 text-left text-[13px] font-normal leading-relaxed text-ink2 shadow-lg"
        >
          {children}
        </span>
      )}
    </span>
  );
}

// ── badges and status ────────────────────────────────────────────────────

type Tone = "neutral" | "accept" | "reject" | "retry" | "info";

const TONES: Record<Tone, string> = {
  neutral: "border-line2 text-ink2 bg-panel2",
  accept: "border-accept/40 text-accept bg-accept/10",
  reject: "border-reject/40 text-reject bg-reject/10",
  retry: "border-retry/40 text-retry bg-retry/10",
  info: "border-focus/40 text-focus bg-focus/10",
};

export function Badge({ tone = "neutral", children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span
      title={title}
      className={cx(
        "inline-flex items-center gap-1 whitespace-nowrap rounded border px-1.5 py-0.5 font-mono text-2xs font-medium",
        TONES[tone],
      )}
    >
      {children}
    </span>
  );
}

/** Pass / fail always carries an icon and a word, never colour alone. */
export function Decision({ decision, size = "sm" }: { decision: string | null | undefined; size?: "sm" | "lg" }) {
  const big = size === "lg";
  if (decision === "pass")
    return (
      <span className={cx("inline-flex items-center gap-1.5 font-semibold text-accept", big ? "text-lg" : "text-sm")}>
        <CircleCheck size={big ? 22 : 15} aria-hidden /> Pass
      </span>
    );
  if (decision === "fail")
    return (
      <span className={cx("inline-flex items-center gap-1.5 font-semibold text-reject", big ? "text-lg" : "text-sm")}>
        <CircleX size={big ? 22 : 15} aria-hidden /> Fail
      </span>
    );
  return <span className="text-sm text-ink3">{decision ?? "not judged"}</span>;
}

export function SplitBadge({ split, heldOut }: { split: string | null; heldOut: boolean }) {
  if (heldOut)
    return (
      <Badge tone="retry" title="Held-out test split: gold is never shown (ADR-007)">
        <Lock size={11} aria-hidden /> {split ?? "test"}
      </Badge>
    );
  return <Badge>{split ?? "?"}</Badge>;
}

export function ReasonChip({ code, linked = true }: { code: string | null | undefined; linked?: boolean }) {
  const reasons = useReasons();
  if (!code) return null;
  const meta = reasons?.[code];
  const chip = (
    <span
      title={meta ? `${meta.meaning} (from ${meta.emitter})` : code}
      className="inline-flex items-center rounded border border-reject/40 bg-reject/10 px-1.5 py-0.5 font-mono text-2xs font-medium text-reject"
    >
      {code}
    </span>
  );
  return linked ? (
    <Link href={`/reasons/#${code}`} className="rounded hover:opacity-80">
      {chip}
    </Link>
  ) : (
    chip
  );
}

// ── numbers ──────────────────────────────────────────────────────────────

export function Stat({
  label,
  value,
  sub,
  hint,
  tone,
}: {
  label: ReactNode;
  value: ReactNode;
  sub?: ReactNode;
  hint?: ReactNode;
  tone?: "accept" | "reject" | "retry";
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <div className="flex items-center gap-1.5 text-[13px] text-ink2">
        {label}
        {hint && <Hint>{hint}</Hint>}
      </div>
      <div
        className={cx(
          "num text-[28px] font-semibold leading-none tracking-tight",
          tone === "accept" ? "text-accept" : tone === "reject" ? "text-reject" : tone === "retry" ? "text-retry" : "text-ink",
        )}
      >
        {value}
      </div>
      {sub && <div className="text-[12px] text-ink3">{sub}</div>}
    </div>
  );
}

export function Segmented<T extends string>({
  value,
  options,
  onChange,
  label,
}: {
  value: T;
  options: { value: T; label: ReactNode }[];
  onChange: (v: T) => void;
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="inline-flex rounded-md border border-line2 bg-bg p-0.5">
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={o.value === value}
          onClick={() => onChange(o.value)}
          className={cx(
            "rounded px-2.5 py-1 font-mono text-[12px] font-medium transition-colors",
            o.value === value ? "bg-ink text-bg" : "text-ink2 hover:text-ink",
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

// ── loading / empty / error ──────────────────────────────────────────────

export function Skeleton({ className }: { className?: string }) {
  return <div className={cx("skeleton", className)} />;
}

export function PageSkeleton() {
  return (
    <div aria-busy="true" aria-label="Loading" className="space-y-6">
      <div className="space-y-3">
        <Skeleton className="h-3 w-24" />
        <Skeleton className="h-8 w-80" />
        <Skeleton className="h-4 w-[32rem] max-w-full" />
      </div>
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        {[0, 1, 2, 3].map((i) => (
          <Skeleton key={i} className="h-24" />
        ))}
      </div>
      <Skeleton className="h-72" />
    </div>
  );
}

export function ErrorState({ error, onRetry }: { error: Error; onRetry?: () => void }) {
  const offline = error instanceof TypeError;
  return (
    <div role="alert" className="card flex flex-col items-start gap-3 border-reject/40 p-6">
      <div className="flex items-center gap-2 font-semibold text-reject">
        <CircleAlert size={18} aria-hidden /> {offline ? "Can't reach the VeriKG API" : "Something went wrong"}
      </div>
      <p className="max-w-2xl text-sm text-ink2">
        {offline ? (
          <>
            The dashboard reads from the local API. Start it with <code className="font-mono text-ink">make serve</code>{" "}
            (or <code className="font-mono text-ink">uv run --extra api verikg serve</code>), then retry.
          </>
        ) : (
          error.message
        )}
      </p>
      {onRetry && (
        <button type="button" className="btn" onClick={onRetry}>
          <RefreshCw size={14} aria-hidden /> Retry
        </button>
      )}
    </div>
  );
}

export function EmptyState({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div role="status" className="flex flex-col items-center gap-2 px-6 py-10 text-center">
      {icon && <div className="text-ink3">{icon}</div>}
      <div className="font-medium text-ink">{title}</div>
      {children && <div className="max-w-md text-sm text-ink2">{children}</div>}
    </div>
  );
}

export function LockNotice({ children }: { children?: ReactNode }) {
  return (
    <div className="flex items-start gap-3 rounded-md border border-retry/40 bg-retry/5 p-4 text-sm text-ink2">
      <Lock size={16} className="mt-0.5 shrink-0 text-retry" aria-hidden />
      <div>
        <div className="font-medium text-ink">Gold is locked for this run</div>
        {children ?? "This is a held-out test run. Reference answers are never shown here, so nobody can tune against them (ADR-007)."}
      </div>
    </div>
  );
}

/** Renders loading / error states and hands the data to children once it is there. */
export function Async<T>({
  state,
  children,
  skeleton,
}: {
  state: { data: T | null; error: Error | null; loading: boolean; reload?: () => void };
  children: (data: T) => ReactNode;
  skeleton?: ReactNode;
}) {
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (state.data === null) return <>{skeleton ?? <PageSkeleton />}</>;
  return <>{children(state.data)}</>;
}
