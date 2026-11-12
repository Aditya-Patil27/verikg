"use client";

import {
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
  type SimulationLinkDatum,
  type SimulationNodeDatum,
} from "d3-force";
import { Maximize2, Minus, Plus } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";

import { SERIES, Tip, TipRow, useTip, useWidth } from "@/components/charts";
import { cx } from "@/components/ui";
import type { GraphEdge, GraphNode } from "@/lib/api";

// ── entity families: colour + shape, so identity never rests on hue alone ──

export type Shape = "circle" | "square" | "diamond" | "triangle" | "hexagon";
export type Family = { key: string; label: string; color: string; shape: Shape; types: string[] };

export const FAMILIES: Family[] = [
  { key: "disease", label: "Disease", color: SERIES[0], shape: "circle", types: ["Disease"] },
  { key: "gene", label: "Gene / protein", color: SERIES[1], shape: "square", types: ["Gene", "Protein"] },
  { key: "chem", label: "Chemical / drug", color: SERIES[2], shape: "diamond", types: ["Chemical", "Drug"] },
  { key: "variant", label: "Variant", color: SERIES[3], shape: "triangle", types: ["Variant"] },
  { key: "other", label: "Other / untyped", color: "rgb(var(--ink-3))", shape: "hexagon", types: [] },
];

export function familyOf(type: string | null | undefined): Family {
  return FAMILIES.find((f) => type && f.types.includes(type)) ?? FAMILIES[FAMILIES.length - 1];
}

export function shapePath(shape: Shape, r: number): string {
  switch (shape) {
    case "square": {
      const s = r * 0.9;
      return `M${-s},${-s}H${s}V${s}H${-s}Z`;
    }
    case "diamond": {
      const s = r * 1.25;
      return `M0,${-s}L${s},0L0,${s}L${-s},0Z`;
    }
    case "triangle": {
      const s = r * 1.3;
      return `M0,${-s}L${s * 0.95},${s * 0.65}L${-s * 0.95},${s * 0.65}Z`;
    }
    case "hexagon": {
      const pts = Array.from({ length: 6 }, (_, i) => {
        const a = (Math.PI / 3) * i + Math.PI / 6;
        return `${(Math.cos(a) * r * 1.1).toFixed(2)},${(Math.sin(a) * r * 1.1).toFixed(2)}`;
      });
      return `M${pts.join("L")}Z`;
    }
    default:
      return `M${-r},0A${r},${r} 0 1,0 ${r},0A${r},${r} 0 1,0 ${-r},0`;
  }
}

/** A small inline glyph so legends and tables show the same shape as the graph. */
export function FamilyGlyph({ type, size = 12 }: { type: string | null; size?: number }) {
  const f = familyOf(type);
  return (
    <svg width={size} height={size} viewBox="-7 -7 14 14" aria-hidden className="shrink-0">
      <path d={shapePath(f.shape, 5)} fill={f.color} />
    </svg>
  );
}

// ── layout ────────────────────────────────────────────────────────────────

type SimNode = SimulationNodeDatum & GraphNode & { r: number };
type SimLink = SimulationLinkDatum<SimNode> & { edge: GraphEdge };

function radius(degree: number) {
  return 3.5 + Math.sqrt(degree) * 2.2;
}

/** Runs the force layout to rest up front: no jiggling, and the same picture every load. */
function layout(nodes: GraphNode[], edges: GraphEdge[]) {
  const simNodes: SimNode[] = nodes.map((n) => ({ ...n, r: radius(n.degree) }));
  const ids = new Set(simNodes.map((n) => n.id));
  const simLinks: SimLink[] = edges
    .filter((e) => ids.has(e.source) && ids.has(e.target) && e.source !== e.target)
    .map((e) => ({ source: e.source, target: e.target, edge: e }));
  const sim = forceSimulation<SimNode>(simNodes)
    .force(
      "link",
      forceLink<SimNode, SimLink>(simLinks)
        .id((d) => d.id)
        .distance(34)
        .strength(0.9),
    )
    .force("charge", forceManyBody<SimNode>().strength(-55).distanceMax(260))
    .force("x", forceX<SimNode>(0).strength(0.045))
    .force("y", forceY<SimNode>(0).strength(0.06))
    .force(
      "collide",
      forceCollide<SimNode>().radius((d) => d.r + 3),
    )
    .stop();
  const ticks = Math.ceil(Math.log(sim.alphaMin()) / Math.log(1 - sim.alphaDecay()));
  for (let i = 0; i < ticks; i++) sim.tick();
  return { simNodes, simLinks };
}

// ── component ─────────────────────────────────────────────────────────────

type View = { k: number; x: number; y: number };

export function ForceGraph({
  nodes,
  edges,
  selected,
  onSelect,
  focus,
  height = 620,
}: {
  nodes: GraphNode[];
  edges: GraphEdge[];
  selected: string | null;
  onSelect: (id: string | null) => void;
  focus?: string | null;
  height?: number;
}) {
  const [wrapRef, width] = useWidth<HTMLDivElement>(900);
  const svgRef = useRef<SVGSVGElement>(null);
  const { tip, show, hide } = useTip();
  const { simNodes, simLinks } = useMemo(() => layout(nodes, edges), [nodes, edges]);

  const bounds = useMemo(() => {
    if (!simNodes.length) return { x0: -100, y0: -100, w: 200, h: 200 };
    let x0 = Infinity, y0 = Infinity, x1 = -Infinity, y1 = -Infinity;
    for (const n of simNodes) {
      x0 = Math.min(x0, n.x! - n.r);
      y0 = Math.min(y0, n.y! - n.r);
      x1 = Math.max(x1, n.x! + n.r);
      y1 = Math.max(y1, n.y! + n.r);
    }
    const pad = 24;
    return { x0: x0 - pad, y0: y0 - pad, w: x1 - x0 + pad * 2, h: y1 - y0 + pad * 2 };
  }, [simNodes]);

  // fit-to-view transform from graph space to screen space
  const fit = useCallback((): View => {
    const k = Math.min(width / bounds.w, height / bounds.h);
    return { k, x: (width - bounds.w * k) / 2 - bounds.x0 * k, y: (height - bounds.h * k) / 2 - bounds.y0 * k };
  }, [width, height, bounds]);

  const [view, setView] = useState<View>({ k: 1, x: 0, y: 0 });
  useEffect(() => setView(fit()), [fit]);

  // centre on a node picked from search
  useEffect(() => {
    if (!focus) return;
    const n = simNodes.find((d) => d.id === focus);
    if (!n) return;
    const k = Math.max(fit().k * 2.5, 1.6);
    setView({ k, x: width / 2 - n.x! * k, y: height / 2 - n.y! * k });
  }, [focus, simNodes, fit, width, height]);

  const zoomAt = useCallback((factor: number, cx: number, cy: number) => {
    setView((v) => {
      const k = Math.min(12, Math.max(0.15, v.k * factor));
      const f = k / v.k;
      return { k, x: cx - (cx - v.x) * f, y: cy - (cy - v.y) * f };
    });
  }, []);

  // wheel zoom needs a non-passive listener to stop the page scrolling
  useEffect(() => {
    const el = svgRef.current;
    if (!el) return;
    const onWheel = (e: WheelEvent) => {
      e.preventDefault();
      const r = el.getBoundingClientRect();
      zoomAt(e.deltaY < 0 ? 1.15 : 1 / 1.15, e.clientX - r.left, e.clientY - r.top);
    };
    el.addEventListener("wheel", onWheel, { passive: false });
    return () => el.removeEventListener("wheel", onWheel);
  }, [zoomAt]);

  const drag = useRef<{ x: number; y: number; vx: number; vy: number; moved: boolean } | null>(null);
  const onPointerDown = (e: React.PointerEvent) => {
    if ((e.target as Element).closest("[data-node]")) return;
    drag.current = { x: e.clientX, y: e.clientY, vx: view.x, vy: view.y, moved: false };
    (e.currentTarget as Element).setPointerCapture(e.pointerId);
  };
  const onPointerMove = (e: React.PointerEvent) => {
    const d = drag.current;
    if (!d) return;
    const dx = e.clientX - d.x, dy = e.clientY - d.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) d.moved = true;
    setView((v) => ({ ...v, x: d.vx + dx, y: d.vy + dy }));
  };
  const onPointerUp = () => {
    if (drag.current && !drag.current.moved) onSelect(null);
    drag.current = null;
  };

  const neighbours = useMemo(() => {
    if (!selected) return null;
    const s = new Set<string>([selected]);
    for (const l of simLinks) {
      const a = (l.source as SimNode).id, b = (l.target as SimNode).id;
      if (a === selected) s.add(b);
      if (b === selected) s.add(a);
    }
    return s;
  }, [selected, simLinks]);

  // label only what helps: the selection and its neighbours, or hubs once zoomed in
  const showLabel = (n: SimNode) => (neighbours ? neighbours.has(n.id) : n.degree >= 4 || view.k * n.r > 22);

  return (
    <div ref={wrapRef} className="relative overflow-hidden rounded-md border border-line bg-bg">
      <svg
        ref={svgRef}
        width={width}
        height={height}
        role="img"
        aria-label={`Knowledge graph with ${nodes.length} entities and ${edges.length} relations. Use the table view for a readable list.`}
        className="block cursor-grab touch-none select-none active:cursor-grabbing"
        onPointerDown={onPointerDown}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={() => (drag.current = null)}
      >
        <g transform={`translate(${view.x},${view.y}) scale(${view.k})`}>
          {simLinks.map((l) => {
            const s = l.source as SimNode, t = l.target as SimNode;
            const on = neighbours ? neighbours.has(s.id) && neighbours.has(t.id) && (s.id === selected || t.id === selected) : true;
            return (
              <line
                key={l.edge.id}
                x1={s.x}
                y1={s.y}
                x2={t.x}
                y2={t.y}
                stroke={on && neighbours ? "rgb(var(--ink-2))" : "rgb(var(--line-2))"}
                strokeWidth={(on && neighbours ? 1.6 : 1) / Math.sqrt(view.k)}
                strokeDasharray={l.edge.attempt_index > 0 ? `${4 / view.k} ${3 / view.k}` : undefined}
                opacity={on ? 1 : 0.18}
                onMouseEnter={(e) =>
                  show(
                    e,
                    <>
                      <div className="mb-1 font-medium text-ink">
                        {s.label} <span className="font-mono text-focus">{l.edge.predicate}</span> {t.label}
                      </div>
                      {l.edge.attempt_index > 0 && <TipRow label="Added by" value={`retry #${l.edge.attempt_index}`} />}
                    </>,
                  )
                }
                onMouseLeave={hide}
              />
            );
          })}
          {simNodes.map((n) => {
            const f = familyOf(n.type);
            const dim = neighbours && !neighbours.has(n.id);
            const isSel = n.id === selected;
            return (
              <g
                key={n.id}
                data-node
                transform={`translate(${n.x},${n.y})`}
                opacity={dim ? 0.22 : 1}
                className="cursor-pointer"
                tabIndex={-1}
                onClick={(e) => {
                  e.stopPropagation();
                  onSelect(isSel ? null : n.id);
                }}
                onMouseEnter={(e) =>
                  show(
                    e,
                    <>
                      <div className="mb-1 font-medium text-ink">{n.label}</div>
                      <TipRow label="Type" value={n.type ?? "untyped"} swatch={f.color} />
                      <TipRow label="Relations" value={n.degree} />
                      <TipRow label="Passages" value={n.n_passages} />
                    </>,
                  )
                }
                onMouseLeave={hide}
              >
                {/* larger invisible hit target than the mark */}
                <circle r={Math.max(n.r + 4, 9 / view.k)} fill="transparent" />
                <path
                  d={shapePath(f.shape, n.r)}
                  fill={f.color}
                  stroke={isSel ? "rgb(var(--ink))" : "rgb(var(--bg))"}
                  strokeWidth={(isSel ? 2.5 : 1.5) / Math.sqrt(view.k)}
                />
                {showLabel(n) && (
                  <text
                    y={n.r + 11 / view.k}
                    textAnchor="middle"
                    fontSize={11 / view.k}
                    fill="rgb(var(--ink))"
                    stroke="rgb(var(--bg))"
                    strokeWidth={3 / view.k}
                    paintOrder="stroke"
                    className="pointer-events-none font-display"
                  >
                    {n.label.length > 28 ? `${n.label.slice(0, 27)}…` : n.label}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </svg>

      <div className="absolute right-3 top-3 flex flex-col gap-1">
        <button type="button" className="btn px-2" aria-label="Zoom in" onClick={() => zoomAt(1.4, width / 2, height / 2)}>
          <Plus size={14} aria-hidden />
        </button>
        <button type="button" className="btn px-2" aria-label="Zoom out" onClick={() => zoomAt(1 / 1.4, width / 2, height / 2)}>
          <Minus size={14} aria-hidden />
        </button>
        <button type="button" className="btn px-2" aria-label="Fit graph to view" onClick={() => setView(fit())}>
          <Maximize2 size={14} aria-hidden />
        </button>
      </div>

      <div className="pointer-events-none absolute bottom-0 left-0 right-0 flex flex-wrap items-center justify-between gap-2 bg-gradient-to-t from-bg via-bg/80 to-transparent px-3 pb-2 pt-6">
        <FamilyLegend />
        <span className={cx("flex items-center gap-1.5 text-[12px] text-ink2")}>
          <svg width="22" height="6" aria-hidden>
            <line x1="0" y1="3" x2="22" y2="3" stroke="rgb(var(--ink-2))" strokeWidth="1.5" strokeDasharray="4 3" />
          </svg>
          added by a retry
        </span>
      </div>
      <Tip tip={tip} />
    </div>
  );
}

export function FamilyLegend() {
  return (
    <ul className="flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-ink2">
      {FAMILIES.map((f) => (
        <li key={f.key} className="flex items-center gap-1.5">
          <svg width="12" height="12" viewBox="-7 -7 14 14" aria-hidden>
            <path d={shapePath(f.shape, 5)} fill={f.color} />
          </svg>
          {f.label}
        </li>
      ))}
    </ul>
  );
}
