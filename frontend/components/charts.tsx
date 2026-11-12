"use client";

import { type ReactNode, useCallback, useEffect, useRef, useState } from "react";

import { cx } from "@/components/ui";

/* Chart rules (dataviz skill): one axis per chart, thin marks with 4px rounded
   data-ends, 2px lines, recessive grid, hover tooltip on every mark, a legend
   whenever there are two or more series, text in ink tokens (never the series
   colour), and a table view a click away. */

export const SERIES = ["rgb(var(--s1))", "rgb(var(--s2))", "rgb(var(--s3))", "rgb(var(--s4))", "rgb(var(--s5))"];

// ── sizing + tooltip ─────────────────────────────────────────────────────

export function useWidth<T extends HTMLElement>(fallback = 600) {
  const ref = useRef<T>(null);
  const [width, setWidth] = useState(fallback);
  useEffect(() => {
    const el = ref.current;
    if (!el) return;
    const ro = new ResizeObserver(([entry]) => setWidth(Math.max(120, Math.floor(entry.contentRect.width))));
    ro.observe(el);
    return () => ro.disconnect();
  }, []);
  return [ref, width] as const;
}

type TipState = { x: number; y: number; content: ReactNode } | null;

export function useTip() {
  const [tip, setTip] = useState<TipState>(null);
  const show = useCallback((e: { clientX: number; clientY: number }, content: ReactNode) => {
    setTip({ x: e.clientX, y: e.clientY, content });
  }, []);
  const hide = useCallback(() => setTip(null), []);
  return { tip, show, hide };
}

export function Tip({ tip }: { tip: TipState }) {
  if (!tip) return null;
  const left = typeof window !== "undefined" && tip.x > window.innerWidth - 280;
  return (
    <div
      role="tooltip"
      className="pointer-events-none fixed z-50 max-w-[260px] rounded-md border border-line2 bg-panel2 px-3 py-2 text-[12px] leading-snug text-ink shadow-xl"
      style={{ left: left ? tip.x - 14 : tip.x + 14, top: tip.y + 14, transform: left ? "translateX(-100%)" : undefined }}
    >
      {tip.content}
    </div>
  );
}

export function TipRow({ label, value, swatch }: { label: ReactNode; value: ReactNode; swatch?: string }) {
  return (
    <div className="flex items-center justify-between gap-4">
      <span className="flex items-center gap-1.5 text-ink2">
        {swatch && <span className="h-2 w-2 rounded-sm" style={{ background: swatch }} />}
        {label}
      </span>
      <span className="num font-mono text-ink">{value}</span>
    </div>
  );
}

export function Legend({ items }: { items: { label: ReactNode; color: string; shape?: "dot" | "bar" | "line" }[] }) {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-ink2">
      {items.map((it, i) => (
        <li key={i} className="flex items-center gap-1.5">
          <span
            aria-hidden
            className={cx(it.shape === "line" ? "h-0.5 w-4" : it.shape === "bar" ? "h-2.5 w-2.5 rounded-sm" : "h-2 w-2 rounded-full")}
            style={{ background: it.color }}
          />
          {it.label}
        </li>
      ))}
    </ul>
  );
}

function ticks(lo: number, hi: number, n = 5): number[] {
  const step = niceStep((hi - lo) / n);
  const out: number[] = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(Number(v.toFixed(10)));
  return out;
}

function niceStep(raw: number): number {
  const p = Math.pow(10, Math.floor(Math.log10(raw)));
  const m = raw / p;
  return (m < 1.5 ? 1 : m < 3 ? 2 : m < 7 ? 5 : 10) * p;
}

// ── interval plot (point estimate + 95% CI per row) ──────────────────────

export type IntervalRow = {
  key: string;
  label: ReactNode;
  sub?: ReactNode;
  value: number | null;
  lo?: number | null;
  hi?: number | null;
  color?: string;
  tip?: ReactNode;
  strong?: boolean;
};

/** One shared x-axis; each row is a dot (estimate) on a 2px line (95% CI). */
export function IntervalPlot({
  rows,
  domain,
  reference,
  format,
  axisLabel,
  labelWidth = 168,
}: {
  rows: IntervalRow[];
  domain: [number, number];
  reference?: { value: number; label: string };
  format: (v: number) => string;
  axisLabel: string;
  labelWidth?: number;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const { tip, show, hide } = useTip();
  const narrow = width < 480;
  const lw = narrow ? 0 : labelWidth;
  const valW = 64;
  const plotW = Math.max(80, width - lw - valW - 16);
  const rowH = 34;
  const top = 6;
  const h = top + rows.length * rowH + 30;
  const x = (v: number) => lw + ((v - domain[0]) / (domain[1] - domain[0])) * plotW;
  const tk = ticks(domain[0], domain[1], narrow ? 3 : 5);

  return (
    <div ref={ref} className="relative w-full">
      {narrow && null}
      <svg width={width} height={h + (narrow ? rows.length * 16 : 0)} role="img" aria-label={axisLabel} className="block overflow-visible">
        {tk.map((t) => (
          <g key={t}>
            <line x1={x(t)} x2={x(t)} y1={top} y2={top + rows.length * rowH + (narrow ? rows.length * 16 : 0)} stroke="rgb(var(--line))" />
            <text
              x={x(t)}
              y={h - 14 + (narrow ? rows.length * 16 : 0)}
              textAnchor="middle"
              className="fill-ink3 font-mono text-[10px]"
            >
              {format(t)}
            </text>
          </g>
        ))}
        {reference && (
          <g>
            <line
              x1={x(reference.value)}
              x2={x(reference.value)}
              y1={top - 4}
              y2={top + rows.length * rowH + (narrow ? rows.length * 16 : 0)}
              stroke="rgb(var(--ink-3))"
              strokeDasharray="3 3"
            />
          </g>
        )}
        {rows.map((r, i) => {
          const off = narrow ? (i + 1) * 16 : 0;
          const cy = top + i * rowH + rowH / 2 + off;
          const color = r.color ?? "rgb(var(--ink-2))";
          const has = r.value != null;
          return (
            <g
              key={r.key}
              onMouseMove={(e) =>
                show(
                  e,
                  r.tip ?? (
                    <div className="space-y-0.5">
                      <div className="font-medium">{r.label}</div>
                      <TipRow label="estimate" value={has ? format(r.value!) : "—"} />
                      {r.lo != null && r.hi != null && <TipRow label="95% CI" value={`${format(r.lo)} – ${format(r.hi)}`} />}
                    </div>
                  ),
                )
              }
              onMouseLeave={hide}
            >
              <rect x={0} y={cy - rowH / 2 - (narrow ? 16 : 0)} width={width} height={rowH + (narrow ? 16 : 0)} fill="transparent" />
              {narrow ? (
                <text x={0} y={cy - 14} className="fill-ink2 text-[12px]">
                  {typeof r.label === "string" ? r.label : r.key}
                </text>
              ) : (
                <foreignObject x={0} y={cy - rowH / 2} width={lw - 12} height={rowH}>
                  <div className="flex h-full flex-col justify-center overflow-hidden text-[13px] leading-tight">
                    <span className={cx("truncate", r.strong ? "font-semibold text-ink" : "text-ink2")}>{r.label}</span>
                    {r.sub && <span className="truncate text-[11px] text-ink3">{r.sub}</span>}
                  </div>
                </foreignObject>
              )}
              {has && r.lo != null && r.hi != null && (
                <line x1={x(r.lo)} x2={x(r.hi)} y1={cy} y2={cy} stroke={color} strokeWidth={2} strokeLinecap="round" opacity={0.85} />
              )}
              {has && <circle cx={x(r.value!)} cy={cy} r={r.strong ? 5.5 : 4.5} fill={color} stroke="rgb(var(--panel))" strokeWidth={2} />}
              <text x={width - 4} y={cy + 4} textAnchor="end" className="num fill-ink font-mono text-[12px]">
                {has ? format(r.value!) : "—"}
              </text>
            </g>
          );
        })}
      </svg>
      {reference && (
        <div className="mt-1 text-[11px] text-ink3">
          Dashed line: {reference.label}. Bars are 95% bootstrap intervals.
        </div>
      )}
      <Tip tip={tip} />
    </div>
  );
}

// ── grouped horizontal bars (e.g. attempts vs recoveries per reason) ─────

export type BarGroup = { key: string; label: ReactNode; values: number[]; tip?: ReactNode };

export function GroupedBars({
  groups,
  series,
  labelWidth = 190,
}: {
  groups: BarGroup[];
  series: { label: string; color: string }[];
  labelWidth?: number;
}) {
  const [ref, width] = useWidth<HTMLDivElement>();
  const { tip, show, hide } = useTip();
  const narrow = width < 480;
  const lw = narrow ? 0 : labelWidth;
  const max = Math.max(1, ...groups.flatMap((g) => g.values));
  const plotW = Math.max(60, width - lw - 44);
  const barH = 9;
  const gap = 2;
  const groupH = series.length * (barH + gap) + 14 + (narrow ? 16 : 0);

  return (
    <div ref={ref} className="w-full">
      {series.length > 1 && (
        <div className="mb-3">
          <Legend items={series.map((s) => ({ label: s.label, color: s.color, shape: "bar" }))} />
        </div>
      )}
      <svg width={width} height={groups.length * groupH} role="img" aria-label="Bar chart" className="block">
        {groups.map((g, gi) => {
          const y0 = gi * groupH + (narrow ? 16 : 0);
          return (
            <g
              key={g.key}
              onMouseMove={(e) =>
                show(
                  e,
                  g.tip ?? (
                    <div className="space-y-0.5">
                      <div className="font-medium">{g.label}</div>
                      {series.map((s, i) => (
                        <TipRow key={s.label} label={s.label} value={g.values[i]} swatch={s.color} />
                      ))}
                    </div>
                  ),
                )
              }
              onMouseLeave={hide}
            >
              <rect x={0} y={y0 - (narrow ? 16 : 0)} width={width} height={groupH} fill="transparent" />
              {narrow ? (
                <text x={0} y={y0 - 4} className="fill-ink2 font-mono text-[11px]">
                  {typeof g.label === "string" ? g.label : g.key}
                </text>
              ) : (
                <foreignObject x={0} y={y0} width={lw - 10} height={series.length * (barH + gap)}>
                  <div className="flex h-full items-center truncate font-mono text-[12px] text-ink2">{g.label}</div>
                </foreignObject>
              )}
              {g.values.map((v, i) => {
                const w = (v / max) * plotW;
                const y = y0 + i * (barH + gap);
                return (
                  <g key={i}>
                    {v > 0 ? (
                      <path d={roundedRight(lw, y, Math.max(w, 3), barH, 4)} fill={series[i].color} />
                    ) : (
                      <line x1={lw} x2={lw} y1={y} y2={y + barH} stroke="rgb(var(--line-2))" />
                    )}
                    <text x={lw + Math.max(w, 0) + 6} y={y + barH - 1} className="num fill-ink2 font-mono text-[10px]">
                      {v}
                    </text>
                  </g>
                );
              })}
            </g>
          );
        })}
      </svg>
      <Tip tip={tip} />
    </div>
  );
}

/** A bar anchored at the left baseline with only its data-end rounded. */
function roundedRight(x: number, y: number, w: number, h: number, r: number): string {
  const rr = Math.min(r, w, h / 2);
  return `M${x},${y} H${x + w - rr} Q${x + w},${y} ${x + w},${y + rr} V${y + h - rr} Q${x + w},${y + h} ${x + w - rr},${y + h} H${x} Z`;
}

// ── score vs threshold meter ─────────────────────────────────────────────

export function ScoreMeter({
  score,
  threshold,
  label = "Detector score",
}: {
  score: number | null;
  threshold: number | null;
  label?: string;
}) {
  const s = score ?? 0;
  const pass = threshold != null && score != null && score >= threshold;
  return (
    <div className="w-full">
      <div className="mb-1.5 flex items-baseline justify-between text-[12px]">
        <span className="text-ink2">{label}</span>
        <span className="num font-mono text-ink">
          {score == null ? "—" : score.toFixed(3)}
          {threshold != null && <span className="text-ink3"> / needs ≥ {threshold.toFixed(3)}</span>}
        </span>
      </div>
      <div className="relative h-2 rounded-full bg-line">
        <div
          className={cx("absolute inset-y-0 left-0 rounded-full", pass ? "bg-accept" : "bg-reject")}
          style={{ width: `${Math.max(1.5, s * 100)}%` }}
        />
        {threshold != null && (
          <div className="absolute -inset-y-1 w-0.5 rounded bg-ink" style={{ left: `calc(${threshold * 100}% - 1px)` }} aria-hidden />
        )}
      </div>
      <div className="mt-1 flex justify-between font-mono text-[10px] text-ink3">
        <span>0 · contradicts</span>
        <span>1 · fully supported</span>
      </div>
    </div>
  );
}

// ── small line chart (training curves) ───────────────────────────────────

export function LineChart({
  series,
  xLabel,
  yDomain,
  format,
  height = 180,
  refLine,
}: {
  series: { key: string; label: string; color: string; points: { x: number; y: number }[]; dashed?: boolean }[];
  xLabel: string;
  yDomain: [number, number];
  format: (v: number) => string;
  height?: number;
  refLine?: { y: number; label: string };
}) {
  const [ref, width] = useWidth<HTMLDivElement>(320);
  const { tip, show, hide } = useTip();
  const pad = { l: 40, r: 12, t: 10, b: 28 };
  const xs = series.flatMap((s) => s.points.map((p) => p.x));
  const x0 = Math.min(...xs);
  const x1 = Math.max(...xs);
  const w = width - pad.l - pad.r;
  const h = height - pad.t - pad.b;
  const X = (v: number) => pad.l + (x1 === x0 ? w / 2 : ((v - x0) / (x1 - x0)) * w);
  const Y = (v: number) => pad.t + (1 - (v - yDomain[0]) / (yDomain[1] - yDomain[0])) * h;
  const yt = ticks(yDomain[0], yDomain[1], 4);
  const xt = Array.from(new Set(xs)).sort((a, b) => a - b);

  return (
    <div ref={ref} className="relative w-full">
      <svg
        width={width}
        height={height}
        role="img"
        aria-label={xLabel}
        onMouseLeave={hide}
        onMouseMove={(e) => {
          const box = (e.currentTarget as SVGSVGElement).getBoundingClientRect();
          const mx = e.clientX - box.left;
          const nearest = xt.reduce((a, b) => (Math.abs(X(b) - mx) < Math.abs(X(a) - mx) ? b : a), xt[0]);
          show(
            e,
            <div className="space-y-0.5">
              <div className="font-medium">
                {xLabel} {nearest}
              </div>
              {series.map((s) => {
                const p = s.points.find((q) => q.x === nearest);
                return p ? <TipRow key={s.key} label={s.label} value={format(p.y)} swatch={s.color} /> : null;
              })}
            </div>,
          );
        }}
      >
        {yt.map((t) => (
          <g key={t}>
            <line x1={pad.l} x2={width - pad.r} y1={Y(t)} y2={Y(t)} stroke="rgb(var(--line))" />
            <text x={pad.l - 6} y={Y(t) + 3} textAnchor="end" className="fill-ink3 font-mono text-[10px]">
              {format(t)}
            </text>
          </g>
        ))}
        {xt.map((t) => (
          <text key={t} x={X(t)} y={height - 10} textAnchor="middle" className="fill-ink3 font-mono text-[10px]">
            {t}
          </text>
        ))}
        {refLine && (
          <g>
            <line x1={pad.l} x2={width - pad.r} y1={Y(refLine.y)} y2={Y(refLine.y)} stroke="rgb(var(--ink-3))" strokeDasharray="3 3" />
            <text x={width - pad.r} y={Y(refLine.y) - 4} textAnchor="end" className="fill-ink3 text-[10px]">
              {refLine.label}
            </text>
          </g>
        )}
        {series.map((s) => (
          <g key={s.key}>
            <polyline
              points={s.points.map((p) => `${X(p.x)},${Y(p.y)}`).join(" ")}
              fill="none"
              stroke={s.color}
              strokeWidth={2}
              strokeLinejoin="round"
              strokeDasharray={s.dashed ? "4 3" : undefined}
            />
            {s.points.map((p) => (
              <circle key={p.x} cx={X(p.x)} cy={Y(p.y)} r={3.5} fill={s.color} stroke="rgb(var(--panel))" strokeWidth={2} />
            ))}
          </g>
        ))}
      </svg>
      <Tip tip={tip} />
    </div>
  );
}

/** A table toggle that sits next to each chart: the accessible view of the same numbers. */
export function ChartOrTable({ chart, table, label }: { chart: ReactNode; table: ReactNode; label: string }) {
  const [asTable, setAsTable] = useState(false);
  return (
    <div>
      <div className="mb-2 flex justify-end">
        <button type="button" className="font-mono text-[11px] text-ink3 hover:text-ink" onClick={() => setAsTable((t) => !t)} aria-pressed={asTable}>
          {asTable ? "Show chart" : "Show table"}
          <span className="sr-only"> for {label}</span>
        </button>
      </div>
      {asTable ? <div className="overflow-x-auto">{table}</div> : chart}
    </div>
  );
}
