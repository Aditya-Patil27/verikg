"use client";

import { ArrowRight, Rows3 } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { Async, Badge, Card, EmptyState, PageHeader, Segmented, SplitBadge, cx } from "@/components/ui";
import { enc, useApi, type CI, type RunSummary } from "@/lib/api";
import { compact, dateTime, int, pct, runLabel } from "@/lib/format";
import { detectorLabel, systemLabel } from "@/lib/runs";

export default function RunsPage() {
  const runs = useApi<RunSummary[]>("/api/runs");
  return (
    <>
      <PageHeader
        eyebrow="Runs"
        title="Every pipeline run"
        lead="One row per run on disk, newest first. A run reads a set of abstracts, extracts triples, checks them and retries the failures. Open a run to see its settings, its scores and each passage it read."
      />
      <Async state={runs}>{(r) => <RunsBody runs={r} />}</Async>
    </>
  );
}

type SortKey = "newest" | "oldest" | "f1";

function f1Of(r: RunSummary): number | null {
  return r.eval?.exact?.f1?.value ?? null;
}

function RunsBody({ runs }: { runs: RunSummary[] }) {
  const splits = useMemo(() => [...new Set(runs.map((r) => r.split ?? "?"))].sort((a, b) => (a === "dev" ? -1 : b === "dev" ? 1 : a.localeCompare(b))), [runs]);
  const [split, setSplit] = useState("all");
  const [query, setQuery] = useState("");
  const [sort, setSort] = useState<SortKey>("newest");
  const [evaluatedOnly, setEvaluatedOnly] = useState(false);

  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    const out = runs.filter(
      (r) =>
        (split === "all" || (r.split ?? "?") === split) &&
        (!evaluatedOnly || r.eval) &&
        (!q || [r.run_id, r.system, r.arm, r.model_id, r.detect.backend].some((s) => s?.toLowerCase().includes(q))),
    );
    const time = (r: RunSummary) => (r.created_at ? Date.parse(r.created_at) : 0) || 0;
    if (sort === "newest") out.sort((a, b) => time(b) - time(a) || b.run_id.localeCompare(a.run_id));
    if (sort === "oldest") out.sort((a, b) => time(a) - time(b) || a.run_id.localeCompare(b.run_id));
    if (sort === "f1") out.sort((a, b) => (f1Of(b) ?? -1) - (f1Of(a) ?? -1));
    return out;
  }, [runs, split, query, sort, evaluatedOnly]);

  if (runs.length === 0)
    return (
      <Card>
        <EmptyState title="No runs yet" icon={<Rows3 size={22} aria-hidden />}>
          Run the pipeline once (for example <code className="font-mono text-ink">verikg run</code>) and its folder under{" "}
          <code className="font-mono text-ink">runs/</code> shows up here.
        </EmptyState>
      </Card>
    );

  return (
    <Card className="p-0">
      <div className="flex flex-wrap items-end gap-3 border-b border-line px-5 py-3">
        {splits.length > 1 && (
          <Segmented
            label="Data split"
            value={split}
            onChange={setSplit}
            options={[{ value: "all", label: "all" }, ...splits.map((s) => ({ value: s, label: s }))]}
          />
        )}
        <label className="flex min-w-[200px] flex-1 flex-col gap-1 text-[12px] text-ink2 sm:max-w-xs">
          Search
          <input
            type="search"
            className="input py-1.5"
            placeholder="run id, arm, model, detector…"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
          />
        </label>
        <label className="flex flex-col gap-1 text-[12px] text-ink2">
          Sort by
          <select className="input py-1.5" value={sort} onChange={(e) => setSort(e.target.value as SortKey)}>
            <option value="newest">Newest first</option>
            <option value="oldest">Oldest first</option>
            <option value="f1">Best F1 (pair match)</option>
          </select>
        </label>
        <label className="flex items-center gap-2 pb-1.5 text-[13px] text-ink2">
          <input type="checkbox" checked={evaluatedOnly} onChange={(e) => setEvaluatedOnly(e.target.checked)} className="accent-[rgb(var(--focus))]" />
          Scored against gold only
        </label>
        <span className="ml-auto pb-1.5 font-mono text-2xs text-ink3" aria-live="polite">
          {rows.length} of {runs.length} runs
        </span>
      </div>

      {rows.length === 0 ? (
        <EmptyState title="No runs match">Clear the search or pick another split.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[1080px] text-[13px]">
            <caption className="sr-only">Pipeline runs</caption>
            <thead>
              <tr>
                <th scope="col" className="th">Run</th>
                <th scope="col" className="th">Split</th>
                <th scope="col" className="th">System</th>
                <th scope="col" className="th">Detector</th>
                <th scope="col" className="th text-right">Passages</th>
                <th scope="col" className="th text-right" title="Triples on the model's first try">First try</th>
                <th scope="col" className="th text-right" title="First-try triples that failed a check">Failed</th>
                <th scope="col" className="th text-right" title="Failed triples a retry turned into a passing triple">Rescued</th>
                <th scope="col" className="th text-right" title="Triples that passed every check and entered the graph">Kept</th>
                <th scope="col" className="th text-right" title="Pair-match precision against gold, kept triples">Precision</th>
                <th scope="col" className="th text-right" title="Pair-match recall of gold relations">Recall</th>
                <th scope="col" className="th text-right" title="Pair-match F1 against gold">F1</th>
                <th scope="col" className="th text-right">Tokens</th>
                <th scope="col" className="th">Created</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <RunRow key={r.run_id} r={r} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}

function Score({ c }: { c: CI | null | undefined }) {
  if (c?.value == null) return <span className="text-ink3">—</span>;
  return (
    <span title={c.ci_low != null && c.ci_high != null ? `95% CI ${pct(c.ci_low)}–${pct(c.ci_high)}` : undefined} className="text-ink">
      {pct(c.value)}
    </span>
  );
}

function RunRow({ r }: { r: RunSummary }) {
  const ex = r.eval?.exact;
  const tokens = r.tokens.input != null || r.tokens.output != null ? (r.tokens.input ?? 0) + (r.tokens.output ?? 0) : null;
  return (
    <tr className="hover:bg-panel2/50">
      <th scope="row" className="td text-left font-normal">
        <Link href={`/run/?id=${enc(r.run_id)}`} className="link inline-flex items-center gap-1 font-mono font-medium">
          {runLabel(r.run_id)} <ArrowRight size={12} aria-hidden />
        </Link>
        <div className="mt-0.5 flex flex-wrap gap-1">
          {!r.complete && (
            <Badge tone="reject" title="No results.json: the run did not finish">
              incomplete
            </Badge>
          )}
          {r.research_grade === false && (
            <Badge title="Flagged as not research grade (stub judges or a short run)">not research grade</Badge>
          )}
        </div>
      </th>
      <td className="td">
        <SplitBadge split={r.split} heldOut={r.held_out} />
      </td>
      <td className="td">
        <div className="text-ink">{systemLabel(r)}</div>
        {r.model_id && <div className="truncate font-mono text-2xs text-ink3" title={r.model_id}>{r.model_id}</div>}
      </td>
      <td className="td font-mono text-[12px] text-ink2">{detectorLabel(r)}</td>
      <td className="td num text-right font-mono">{int(r.counts.passages)}</td>
      <td className="td num text-right font-mono">{int(r.counts.attempt0)}</td>
      <td className={cx("td num text-right font-mono", r.counts.failed_attempt0 ? "text-reject" : "")}>{int(r.counts.failed_attempt0)}</td>
      <td className={cx("td num text-right font-mono", r.counts.recovered ? "text-accept" : "")}>{int(r.counts.recovered)}</td>
      <td className="td num text-right font-mono text-ink">{int(r.counts.final_accepted)}</td>
      <td className="td num text-right font-mono"><Score c={ex?.pair_precision} /></td>
      <td className="td num text-right font-mono"><Score c={ex?.relation_recall} /></td>
      <td className="td num text-right font-mono font-medium"><Score c={ex?.f1} /></td>
      <td className="td num text-right font-mono text-ink2">{compact(tokens)}</td>
      <td className="td whitespace-nowrap text-ink2">{dateTime(r.created_at)}</td>
    </tr>
  );
}
