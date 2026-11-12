"use client";

import { ArrowRight, Network, Quote, Search, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { ChartOrTable } from "@/components/charts";
import { FamilyGlyph, ForceGraph, familyOf } from "@/components/Graph";
import { KV } from "@/components/passage";
import { RunPicker } from "@/components/RunPicker";
import { Async, Badge, Card, CardTitle, EmptyState, LockNotice, PageHeader, PageSkeleton, ReasonChip, Segmented, SplitBadge, Stat, cx } from "@/components/ui";
import { enc, useApi, type GraphData, type GraphEdge, type GraphNode, type RunSummary } from "@/lib/api";
import { int, passageLabel, runLabel } from "@/lib/format";
import { systemLabel } from "@/lib/runs";

export default function GraphPage() {
  // useSearchParams needs a Suspense boundary under static export
  return (
    <Suspense fallback={<PageSkeleton />}>
      <GraphRoute />
    </Suspense>
  );
}

function graphHref(run: string, passage?: string | null) {
  return `/graph/?run=${enc(run)}${passage ? `&passage=${enc(passage)}` : ""}`;
}

function passageHref(run: string, id: string) {
  return `/passage/?run=${enc(run)}&id=${enc(id)}`;
}

function GraphRoute() {
  const params = useSearchParams();
  const router = useRouter();
  const run = params.get("run");
  const passage = params.get("passage");
  const runs = useApi<RunSummary[]>("/api/runs");
  const graph = useApi<GraphData>(run ? `/api/runs/${enc(run)}/graph${passage ? `?passage=${enc(passage)}` : ""}` : null);

  const picker = runs.data && runs.data.length > 0 && (
    <div className="w-full sm:w-80">
      <RunPicker runs={runs.data} value={run} onChange={(id) => id && router.push(graphHref(id))} label="Run" />
    </div>
  );

  return (
    <>
      <PageHeader
        eyebrow="Knowledge graph"
        title={run ? `Graph of run ${runLabel(run)}` : "Knowledge graph"}
        lead="Every triple that passed both checks, drawn as entities joined by relations. Shape and colour show the entity type; dashed lines were added by a retry."
        actions={picker}
      />
      {!run ? (
        <Async state={runs}>
          {(rs) => (
            <Card>
              <EmptyState title={rs.length ? "Choose a run to draw" : "No runs yet"} icon={<Network size={22} aria-hidden />}>
                {rs.length
                  ? "Pick a run in the menu above. The graph shows the triples that run kept."
                  : "Run the pipeline first; finished runs appear here."}
              </EmptyState>
            </Card>
          )}
        </Async>
      ) : (
        <Async state={graph}>{(g) => <GraphBody g={g} runId={run} passage={passage} />}</Async>
      )}
    </>
  );
}

// ── body ───────────────────────────────────────────────────────────────────

type Which = "all" | "first" | "retry";

function GraphBody({ g, runId, passage }: { g: GraphData; runId: string; passage: string | null }) {
  const [which, setWhich] = useState<Which>("all");
  const [selNode, setSelNode] = useState<string | null>(null);
  const [selEdge, setSelEdge] = useState<string | null>(null);
  const [focus, setFocus] = useState<string | null>(null);

  const nodeById = useMemo(() => new Map(g.nodes.map((n) => [n.id, n])), [g.nodes]);
  const edgeById = useMemo(() => new Map(g.edges.map((e) => [e.id, e])), [g.edges]);

  // stable arrays, so the layout only reruns when the filter changes
  const { nodes, edges } = useMemo(() => {
    if (which === "all") return { nodes: g.nodes, edges: g.edges };
    const es = g.edges.filter((e) => (which === "retry" ? e.attempt_index > 0 : e.attempt_index === 0));
    const keep = new Set(es.flatMap((e) => [e.source, e.target]));
    return { nodes: g.nodes.filter((n) => keep.has(n.id)), edges: es };
  }, [g, which]);

  const nRetry = g.edges.filter((e) => e.attempt_index > 0).length;
  const nGold = g.gold_available ? g.edges.filter((e) => e.gold?.exact).length : null;
  const nPassages = new Set(g.edges.map((e) => e.passage_id)).size;

  const pickNode = (id: string | null, centre = false) => {
    setSelNode(id);
    setSelEdge(null);
    if (centre) setFocus(id);
  };
  const pickEdge = (id: string) => {
    const e = edgeById.get(id);
    if (!e) return;
    setSelEdge(id);
    setSelNode((cur) => (cur === e.source || cur === e.target ? cur : e.source));
  };

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2 text-[13px] text-ink2">
        <SplitBadge split={g.run.split} heldOut={g.run.held_out} />
        <Badge>{systemLabel(g.run)}</Badge>
        <Link href={`/run/?id=${enc(runId)}`} className="link inline-flex items-center gap-1">
          Open run {runLabel(runId)} <ArrowRight size={13} aria-hidden />
        </Link>
      </div>

      {passage && (
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border border-focus/40 bg-focus/5 px-4 py-2.5 text-[13px] text-ink2">
          <span>
            Showing one passage only: <span className="font-mono text-ink">{passageLabel(passage)}</span>
          </span>
          <Link href={passageHref(runId, passage)} className="link">
            Read the passage
          </Link>
          <Link href={graphHref(runId)} className="link inline-flex items-center gap-1">
            <X size={12} aria-hidden /> Show the whole run
          </Link>
        </div>
      )}

      <section aria-label="Graph numbers" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <Stat label="Entities" value={int(g.nodes.length)} sub={`from ${int(nPassages)} passage${nPassages === 1 ? "" : "s"}`} />
        </Card>
        <Card>
          <Stat label="Relations kept" value={int(g.edges.length)} sub="triples that passed both checks" />
        </Card>
        <Card>
          <Stat label="Added by a retry" value={int(nRetry)} sub="dashed lines in the graph" tone="retry" />
        </Card>
        <Card>
          <Stat
            label="Match a gold pair"
            value={nGold == null ? "—" : int(nGold)}
            sub={g.run.held_out ? "locked: held-out test run" : nGold == null ? "no gold review for this run" : `of ${int(g.edges.length)} kept relations`}
            hint="A relation counts if its subject and object match a pair in BioRED's annotations. Gold is incomplete, so a miss is not proof of a hallucination."
          />
        </Card>
      </section>

      {g.nodes.length === 0 ? (
        <Card>
          <EmptyState title="Nothing to draw" icon={<Network size={22} aria-hidden />}>
            {passage ? "No triple from this passage passed both checks." : "This run kept no triples."}
          </EmptyState>
        </Card>
      ) : (
        <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_360px]">
          <Card>
            <CardTitle
              title="Graph"
              hint="Drag to pan, scroll or use the buttons to zoom. Click an entity to highlight its relations; click the background to clear."
              aside={
                <Segmented<Which>
                  label="Which relations"
                  value={which}
                  onChange={(v) => {
                    setWhich(v);
                    setSelNode(null);
                    setSelEdge(null);
                    setFocus(null);
                  }}
                  options={[
                    { value: "all", label: "all" },
                    { value: "first", label: "first try" },
                    { value: "retry", label: "retries" },
                  ]}
                />
              }
            />
            <NodeSearch nodes={nodes} onPick={(id) => pickNode(id, true)} />
            {edges.length === 0 ? (
              <EmptyState title="No relations match this filter" />
            ) : (
              <ChartOrTable
                label="knowledge graph"
                chart={
                  <ForceGraph
                    nodes={nodes}
                    edges={edges}
                    selected={selNode}
                    onSelect={(id) => pickNode(id)}
                    focus={focus}
                    height={passage ? 460 : 620}
                  />
                }
                table={<EdgeTable edges={edges} nodeById={nodeById} runId={runId} goldOn={g.gold_available} selected={selEdge} onPick={pickEdge} />}
              />
            )}
          </Card>

          <div className="xl:sticky xl:top-6">
            <SidePanel
              g={g}
              runId={runId}
              nodes={nodes}
              edges={edges}
              nodeById={nodeById}
              node={selNode ? nodeById.get(selNode) ?? null : null}
              edge={selEdge ? edgeById.get(selEdge) ?? null : null}
              onNode={(id) => pickNode(id, true)}
              onEdge={pickEdge}
              onClose={() => pickNode(null)}
            />
          </div>
        </div>
      )}
    </div>
  );
}

// ── entity search ──────────────────────────────────────────────────────────

function NodeSearch({ nodes, onPick }: { nodes: GraphNode[]; onPick: (id: string) => void }) {
  const [q, setQ] = useState("");
  const hits = useMemo(() => {
    const t = q.trim().toLowerCase();
    if (!t) return [];
    return nodes
      .filter((n) => n.label.toLowerCase().includes(t))
      .sort((a, b) => b.degree - a.degree)
      .slice(0, 8);
  }, [q, nodes]);
  return (
    <div className="mb-3">
      <label className="relative block max-w-sm">
        <span className="sr-only">Find an entity</span>
        <Search size={14} className="pointer-events-none absolute left-2.5 top-1/2 -translate-y-1/2 text-ink3" aria-hidden />
        <input
          type="search"
          className="input w-full pl-8 text-[13px]"
          placeholder="Find an entity…"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </label>
      {q.trim() && (
        <ul className="mt-2 flex flex-wrap gap-1.5" aria-label="Matching entities">
          {hits.length === 0 ? (
            <li className="text-[12px] text-ink3">No entity matches “{q.trim()}”.</li>
          ) : (
            hits.map((n) => (
              <li key={n.id}>
                <button
                  type="button"
                  className="inline-flex items-center gap-1.5 rounded border border-line2 bg-bg px-2 py-1 text-[12px] text-ink hover:border-focus"
                  onClick={() => {
                    onPick(n.id);
                    setQ("");
                  }}
                >
                  <FamilyGlyph type={n.type} size={10} /> {n.label}
                  <span className="font-mono text-2xs text-ink3">{n.degree}</span>
                </button>
              </li>
            ))
          )}
        </ul>
      )}
    </div>
  );
}

// ── details panel ──────────────────────────────────────────────────────────

function GoldFlag({ e, goldOn, heldOut }: { e: GraphEdge; goldOn: boolean; heldOut: boolean }) {
  if (heldOut) return <Badge tone="retry">locked</Badge>;
  if (!goldOn) return <span className="text-ink3">no review</span>;
  if (!e.gold) return <Badge>not scored</Badge>;
  if (e.gold["exact+rel"]) return <Badge tone="accept">in gold</Badge>;
  if (e.gold.exact) return <Badge tone="info">gold pair, other relation</Badge>;
  return <Badge>not in gold</Badge>;
}

function EdgeLine({ e, nodeById }: { e: GraphEdge; nodeById: Map<string, GraphNode> }) {
  const s = nodeById.get(e.source), t = nodeById.get(e.target);
  return (
    <span className="flex flex-wrap items-center gap-x-1.5 gap-y-0.5">
      <span className="inline-flex items-center gap-1 text-ink">
        <FamilyGlyph type={s?.type ?? null} size={10} /> {s?.label ?? e.source}
      </span>
      <span className="font-mono text-[12px] text-focus">{e.predicate}</span>
      <span className="inline-flex items-center gap-1 text-ink">
        <FamilyGlyph type={t?.type ?? null} size={10} /> {t?.label ?? e.target}
      </span>
    </span>
  );
}

function SidePanel({
  g,
  runId,
  nodes,
  edges,
  nodeById,
  node,
  edge,
  onNode,
  onEdge,
  onClose,
}: {
  g: GraphData;
  runId: string;
  nodes: GraphNode[];
  edges: GraphEdge[];
  nodeById: Map<string, GraphNode>;
  node: GraphNode | null;
  edge: GraphEdge | null;
  onNode: (id: string) => void;
  onEdge: (id: string) => void;
  onClose: () => void;
}) {
  const touching = useMemo(() => (node ? edges.filter((e) => e.source === node.id || e.target === node.id) : []), [node, edges]);
  const hubs = useMemo(() => [...nodes].sort((a, b) => b.degree - a.degree).slice(0, 10), [nodes]);

  if (!node) {
    return (
      <Card>
        <CardTitle title="Details" />
        <p className="mb-4 text-[13px] text-ink2">Click an entity in the graph, or pick one of the most connected below.</p>
        <h3 className="eyebrow mb-2">Most connected</h3>
        <ul className="space-y-1">
          {hubs.map((n) => (
            <li key={n.id}>
              <button
                type="button"
                onClick={() => onNode(n.id)}
                className="flex w-full items-center justify-between gap-2 rounded px-2 py-1.5 text-left text-[13px] hover:bg-panel2"
              >
                <span className="flex min-w-0 items-center gap-1.5 text-ink">
                  <FamilyGlyph type={n.type} /> <span className="truncate">{n.label}</span>
                </span>
                <span className="num shrink-0 font-mono text-2xs text-ink3">{n.degree} rel.</span>
              </button>
            </li>
          ))}
        </ul>
      </Card>
    );
  }

  const fam = familyOf(node.type);
  return (
    <Card>
      <div className="mb-3 flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="eyebrow mb-1">Entity</div>
          <h2 className="flex items-center gap-2 text-[16px] font-semibold text-ink">
            <FamilyGlyph type={node.type} size={14} />
            <span className="break-words">{node.label}</span>
          </h2>
        </div>
        <button type="button" className="btn px-2" aria-label="Clear selection" onClick={onClose}>
          <X size={14} aria-hidden />
        </button>
      </div>
      <KV k="Type" v={node.type ?? `untyped (${fam.label.toLowerCase()})`} />
      <KV k="Relations" v={int(node.degree)} />
      <KV k="Passages" v={int(node.n_passages)} />

      {edge && <EdgeDetail e={edge} g={g} runId={runId} nodeById={nodeById} />}

      <h3 className="eyebrow mb-2 mt-5">Relations ({touching.length})</h3>
      <ul className="max-h-[360px] space-y-1 overflow-y-auto pr-1">
        {touching.map((e) => (
          <li key={e.id}>
            <button
              type="button"
              aria-pressed={e.id === edge?.id}
              onClick={() => onEdge(e.id)}
              className={cx(
                "w-full rounded px-2 py-1.5 text-left text-[13px] transition-colors",
                e.id === edge?.id ? "bg-focus/10" : "hover:bg-panel2",
                e.attempt_index > 0 && "border-l-2 border-dashed border-retry",
              )}
            >
              <EdgeLine e={e} nodeById={nodeById} />
            </button>
          </li>
        ))}
      </ul>
    </Card>
  );
}

function EdgeDetail({ e, g, runId, nodeById }: { e: GraphEdge; g: GraphData; runId: string; nodeById: Map<string, GraphNode> }) {
  return (
    <div className="mt-5 rounded-md border border-focus/40 bg-bg p-3">
      <div className="eyebrow mb-2">Selected relation</div>
      <div className="text-[14px]">
        <EdgeLine e={e} nodeById={nodeById} />
      </div>
      {e.span_text && (
        <blockquote className="mt-3 flex gap-2 text-[13px] leading-relaxed text-ink2">
          <Quote size={13} className="mt-1 shrink-0 text-ink3" aria-hidden />
          <span>{e.span_text}</span>
        </blockquote>
      )}
      <div className="mt-3">
        <KV k="Predicate" v={e.predicate} />
        <KV k="From" v={e.attempt_index === 0 ? "first try" : `retry #${e.attempt_index}`} />
        {e.triggering_reason && <KV k="Retried because of" v={<ReasonChip code={e.triggering_reason} />} />}
        <KV k="Gold" v={<GoldFlag e={e} goldOn={g.gold_available} heldOut={g.run.held_out} />} />
        <KV
          k="Passage"
          v={
            <Link href={passageHref(runId, e.passage_id)} className="link">
              {passageLabel(e.passage_id)}
            </Link>
          }
        />
      </div>
      {g.run.held_out && (
        <div className="mt-3">
          <LockNotice />
        </div>
      )}
    </div>
  );
}

// ── table view (the accessible twin of the graph) ──────────────────────────

const TABLE_CAP = 500;

function EdgeTable({
  edges,
  nodeById,
  runId,
  goldOn,
  selected,
  onPick,
}: {
  edges: GraphEdge[];
  nodeById: Map<string, GraphNode>;
  runId: string;
  goldOn: boolean;
  selected: string | null;
  onPick: (id: string) => void;
}) {
  const shown = edges.slice(0, TABLE_CAP);
  return (
    <>
      <table className="w-full min-w-[720px] text-[13px]">
        <thead>
          <tr>
            <th className="th">Subject</th>
            <th className="th">Relation</th>
            <th className="th">Object</th>
            <th className="th">From</th>
            {goldOn && <th className="th">Gold</th>}
            <th className="th">Passage</th>
          </tr>
        </thead>
        <tbody>
          {shown.map((e) => {
            const s = nodeById.get(e.source), t = nodeById.get(e.target);
            return (
              <tr key={e.id} className={cx(e.id === selected && "bg-focus/10")}>
                <td className="td text-ink">{s?.label ?? e.source}</td>
                <td className="td">
                  <button type="button" className="link font-mono" onClick={() => onPick(e.id)} aria-pressed={e.id === selected}>
                    {e.predicate}
                  </button>
                </td>
                <td className="td text-ink">{t?.label ?? e.target}</td>
                <td className="td font-mono text-2xs text-ink2">{e.attempt_index === 0 ? "first try" : `retry #${e.attempt_index}`}</td>
                {goldOn && (
                  <td className="td">
                    <GoldFlag e={e} goldOn={goldOn} heldOut={false} />
                  </td>
                )}
                <td className="td">
                  <Link href={passageHref(runId, e.passage_id)} className="link font-mono text-2xs">
                    {passageLabel(e.passage_id)}
                  </Link>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {edges.length > TABLE_CAP && (
        <p className="mt-2 text-[12px] text-ink3">
          Showing the first {int(TABLE_CAP)} of {int(edges.length)} relations. Filter by passage or use the graph search to narrow it down.
        </p>
      )}
    </>
  );
}
