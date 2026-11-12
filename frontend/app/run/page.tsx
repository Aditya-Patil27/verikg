"use client";

import { ArrowLeft, FileSearch, GitCompareArrows, Network } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useState } from "react";

import { ChartOrTable, GroupedBars, SERIES } from "@/components/charts";
import { KV, terminationInfo } from "@/components/passage";
import {
  Async,
  Badge,
  Card,
  CardTitle,
  EmptyState,
  LockNotice,
  PageHeader,
  PageSkeleton,
  ReasonChip,
  Segmented,
  SplitBadge,
  Stat,
  cx,
} from "@/components/ui";
import { enc, useApi, type AblationArm, type CI, type Matcher, type MatcherScores, type PassageList, type RunDetail } from "@/lib/api";
import { compact, dash, dateTime, int, passageLabel, pct, plural, runLabel } from "@/lib/format";
import { detectorLabel, systemLabel } from "@/lib/runs";

export default function RunPage() {
  return (
    <Suspense fallback={<PageSkeleton />}>
      <RunFromQuery />
    </Suspense>
  );
}

function RunFromQuery() {
  const id = useSearchParams().get("id");
  if (!id)
    return (
      <>
        <PageHeader eyebrow="Run" title="No run selected" />
        <Card>
          <EmptyState title="Pick a run first" icon={<FileSearch size={22} aria-hidden />}>
            This page needs a run id in the address, like <code className="font-mono text-ink">/run/?id=run_2026_09_21_46af21</code>.{" "}
            <Link href="/runs/" className="link">
              Browse all runs
            </Link>
            .
          </EmptyState>
        </Card>
      </>
    );
  return <RunView id={id} />;
}

function RunView({ id }: { id: string }) {
  const run = useApi<RunDetail>(`/api/runs/${enc(id)}`);
  return (
    <>
      <PageHeader
        eyebrow={
          <Link href="/runs/" className="inline-flex items-center gap-1 hover:text-ink2">
            <ArrowLeft size={11} aria-hidden /> All runs
          </Link>
        }
        title={
          <span className="flex flex-wrap items-center gap-3">
            Run {runLabel(id)}
            {run.data && <SplitBadge split={run.data.summary.split} heldOut={run.data.summary.held_out} />}
          </span>
        }
        lead={
          run.data ? (
            <>
              {systemLabel(run.data.summary)} · detector {detectorLabel(run.data.summary)} ·{" "}
              {run.data.summary.verify.enabled ? `schema check ${run.data.summary.verify.backend ?? "on"}` : "schema check off"} ·{" "}
              <span className="font-mono text-[13px]">{id}</span>
            </>
          ) : (
            <span className="font-mono text-[13px]">{id}</span>
          )
        }
        actions={
          <>
            <Link href={`/graph/?run=${enc(id)}`} className="btn">
              <Network size={14} aria-hidden /> Knowledge graph
            </Link>
            <Link href={`/compare/?a=${enc(id)}`} className="btn">
              <GitCompareArrows size={14} aria-hidden /> Compare
            </Link>
          </>
        }
      />
      <Async state={run}>{(d) => <RunBody id={id} d={d} />}</Async>
    </>
  );
}

// The eval block carries a few fields lib/api.ts does not type; read them locally.
type EvalBlock = NonNullable<RunDetail["eval"]> & {
  n_passages?: number | null;
  bootstrap?: { resamples?: number; unit?: string; confidence?: number } | null;
};

function RunBody({ id, d }: { id: string; d: RunDetail }) {
  const s = d.summary;
  const c = s.counts;
  return (
    <div className="space-y-6">
      {!s.complete && (
        <p role="status" className="flex items-center gap-2 rounded-md border border-reject/40 bg-reject/5 px-4 py-3 text-[13px] text-ink2">
          <Badge tone="reject">incomplete</Badge> This run has no results file, so counts and scores are missing. It may have stopped early.
        </p>
      )}

      <section aria-label="Run counts" className="grid gap-4 sm:grid-cols-3 xl:grid-cols-5">
        <Card>
          <Stat label="Passages read" value={int(c.passages)} sub="abstracts from the split" />
        </Card>
        <Card>
          <Stat label="First-try triples" value={int(c.attempt0)} sub="extracted before any retry" />
        </Card>
        <Card>
          <Stat
            label="Failed a check"
            value={int(c.failed_attempt0)}
            sub={c.attempt0 ? `${pct((c.failed_attempt0 ?? 0) / c.attempt0, 0)} of first-try triples` : undefined}
            tone="reject"
          />
        </Card>
        <Card>
          <Stat
            label="Rescued by retry"
            value={int(c.recovered)}
            sub={c.failed_attempt0 ? `${pct((c.recovered ?? 0) / c.failed_attempt0, 0)} of failed triples` : undefined}
            hint="A failed triple counts as rescued when a retry produced a triple that passed every check."
            tone="accept"
          />
        </Card>
        <Card>
          <Stat label="Kept in the graph" value={int(c.final_accepted)} sub="passed both checks" />
        </Card>
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <SettingsCard d={d} />
        <EvalCard ev={d.eval as EvalBlock | null} heldOut={s.held_out} />
      </div>

      {(d.per_reason || d.terminations) && (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1.4fr)_minmax(0,1fr)]">
          {d.per_reason && <ReasonsCard perReason={d.per_reason} />}
          {d.terminations && <TerminationsCard terminations={d.terminations} />}
        </div>
      )}

      {d.vsh && <VshCard vsh={d.vsh} />}

      {d.ablations?.arms && Object.keys(d.ablations.arms).length > 0 && <AblationsCard ablations={d.ablations} />}

      <PassagesCard id={id} heldOut={s.held_out} />
    </div>
  );
}

// ── settings ────────────────────────────────────────────────────────────

function flatten(prefix: string, value: unknown, out: [string, unknown][]) {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    for (const [k, v] of Object.entries(value as Record<string, unknown>)) flatten(prefix ? `${prefix}.${k}` : k, v, out);
  } else out.push([prefix, value]);
  return out;
}

function show(v: unknown): string {
  if (v == null) return dash;
  if (typeof v === "string") return v;
  return JSON.stringify(v);
}

function num(v: unknown): number | null {
  return typeof v === "number" ? v : null;
}

function SettingsCard({ d }: { d: RunDetail }) {
  const s = d.summary;
  const r = d.results ?? {};
  const rows = useMemo(() => flatten("", d.config ?? {}, []), [d.config]);
  return (
    <Card>
      <CardTitle title="Settings" hint="What this run was configured to do. The full config is the exact file the pipeline read; its hash identifies it." />
      <div>
        <KV k="Model" v={s.model_id ?? dash} />
        <KV k="Provider" v={s.provider ?? dash} />
        <KV k="Extraction prompt" v={s.prompt ?? dash} />
        <KV k="Detector" v={detectorLabel(s)} />
        {s.detect.model_id && <KV k="Detector model" v={<span className="break-all">{s.detect.model_id}</span>} />}
        <KV k="Schema check" v={s.verify.enabled ? `${s.verify.backend ?? "on"}${s.verify.constraints ? ` · ${s.verify.constraints}` : ""}` : "off"} />
        <KV k="Retry" v={systemLabel(s)} />
        <KV k="Tokens in / out" v={`${compact(s.tokens.input)} / ${compact(s.tokens.output)}`} />
        {s.tokens.retry_extra != null && <KV k="Extra tokens spent on retries" v={compact(s.tokens.retry_extra)} />}
        {num(r.extra_calls) != null && <KV k="Extra model calls for retries" v={int(num(r.extra_calls))} />}
        {num(r.n_format_repairs) != null && <KV k="Format repairs" v={int(num(r.n_format_repairs))} />}
        <KV k="Created" v={dateTime(s.created_at)} />
        <KV k="Config hash" v={<span className="break-all">{s.config_hash}</span>} />
        {s.research_grade != null && <KV k="Research grade" v={s.research_grade ? "yes" : "no"} />}
      </div>
      {rows.length > 0 && (
        <details className="mt-4 rounded-md border border-line">
          <summary className="cursor-pointer px-3 py-2 text-[13px] font-medium text-ink2 hover:text-ink">Full config ({rows.length} keys)</summary>
          <div className="max-h-96 overflow-auto border-t border-line">
            <table className="w-full text-[12px]">
              <caption className="sr-only">Full run configuration</caption>
              <thead>
                <tr>
                  <th scope="col" className="th">Key</th>
                  <th scope="col" className="th">Value</th>
                </tr>
              </thead>
              <tbody>
                {rows.map(([k, v]) => (
                  <tr key={k}>
                    <th scope="row" className="td text-left font-mono font-normal text-ink2">{k}</th>
                    <td className="td break-all font-mono text-ink">{show(v)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </details>
      )}
    </Card>
  );
}

// ── evaluation ──────────────────────────────────────────────────────────

const MATCHER_EXPLAIN: Record<string, string> = {
  exact: "subject and object match a gold pair",
  "exact+rel": "pair matches and the relation type matches too",
  relaxed: "looser name matching on the pair",
  contains: "one name contains the other",
  "contains+rel": "contains match plus the relation type",
};

function CiCell({ c }: { c: CI | null | undefined }) {
  if (c?.value == null) return <span className="text-ink3">{dash}</span>;
  return (
    <>
      <span className="text-ink">{pct(c.value)}</span>
      {c.ci_low != null && c.ci_high != null && (
        <span className="ml-1.5 text-2xs text-ink3">
          {pct(c.ci_low, 0)}–{pct(c.ci_high, 0)}
        </span>
      )}
    </>
  );
}

function EvalCard({ ev, heldOut }: { ev: EvalBlock | null; heldOut: boolean }) {
  const matchers = Object.entries(ev?.matchers ?? {}).filter((e): e is [string, MatcherScores] => e[1] != null);
  return (
    <Card>
      <CardTitle
        title="Scores against gold"
        hint="Precision = share of kept triples that match a gold relation. Recall = share of gold relations found. Ranges are 95% intervals from resampling passages."
      />
      {matchers.length === 0 ? (
        <EmptyState title="Not scored yet">This run has no evaluation file. Run the evaluator on it to see precision and recall.</EmptyState>
      ) : (
        <>
          <p className="mb-3 text-[12.5px] text-ink2">
            {ev?.scored_set === "kept" ? "Scored on kept triples only." : ev?.scored_set ? `Scored set: ${ev.scored_set}.` : null}
            {ev?.n_passages != null && ` ${plural(ev.n_passages, "passage")}.`}
            {ev?.bootstrap?.resamples != null && ` ${int(ev.bootstrap.resamples)} bootstrap resamples.`}
            {heldOut && " Held-out run: only these totals are shown."}
          </p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[460px] text-[13px]">
              <caption className="sr-only">Precision, recall and F1 by gold matcher</caption>
              <thead>
                <tr>
                  <th scope="col" className="th">Matcher</th>
                  <th scope="col" className="th text-right">Precision</th>
                  <th scope="col" className="th text-right">Recall</th>
                  <th scope="col" className="th text-right">F1</th>
                </tr>
              </thead>
              <tbody>
                {matchers.map(([name, m]) => (
                  <tr key={name}>
                    <th scope="row" className="td text-left font-normal">
                      <div className="font-mono font-medium text-ink">{name}</div>
                      {MATCHER_EXPLAIN[name] && <div className="text-[11.5px] text-ink3">{MATCHER_EXPLAIN[name]}</div>}
                    </th>
                    <td className="td num text-right font-mono"><CiCell c={m.pair_precision} /></td>
                    <td className="td num text-right font-mono"><CiCell c={m.relation_recall} /></td>
                    <td className="td num text-right font-mono"><CiCell c={m.f1} /></td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </>
      )}
    </Card>
  );
}

// ── per reason / terminations ───────────────────────────────────────────

function ReasonsCard({ perReason }: { perReason: NonNullable<RunDetail["per_reason"]> }) {
  const entries = Object.entries(perReason);
  const active = entries.filter(([, r]) => r.attempts || r.chains);
  const series = [
    { label: "failed triples (chains)", color: SERIES[0] },
    { label: "chains rescued", color: SERIES[2] },
  ];
  return (
    <Card>
      <CardTitle
        title="Failures by reason"
        hint="Each failed triple starts a retry chain tagged with the reason it failed. A chain is rescued when one of its retries passes every check. Attempts counts every retry sent for that reason, including retries inside other chains."
      />
      {active.length === 0 ? (
        <EmptyState title="No failures were retried">Every reason has zero attempts in this run.</EmptyState>
      ) : (
        <ChartOrTable
          label="failures by reason"
          chart={
            <GroupedBars
              series={series}
              groups={active.map(([code, r]) => ({ key: code, label: code, values: [r.chains, r.chains_recovered] }))}
            />
          }
          table={
            <table className="w-full min-w-[520px] text-[13px]">
              <caption className="sr-only">Retry statistics per failure reason</caption>
              <thead>
                <tr>
                  <th scope="col" className="th">Reason</th>
                  <th scope="col" className="th text-right">Chains</th>
                  <th scope="col" className="th text-right">Rescued</th>
                  <th scope="col" className="th text-right">Retry attempts</th>
                  <th scope="col" className="th text-right">Attempts that passed</th>
                </tr>
              </thead>
              <tbody>
                {entries.map(([code, r]) => (
                  <tr key={code} className={cx(!r.attempts && !r.chains && "text-ink3")}>
                    <th scope="row" className="td text-left font-normal">
                      <ReasonChip code={code} />
                    </th>
                    <td className="td num text-right font-mono">{int(r.chains)}</td>
                    <td className="td num text-right font-mono">{int(r.chains_recovered)}</td>
                    <td className="td num text-right font-mono">{int(r.attempts)}</td>
                    <td className="td num text-right font-mono">{int(r.recoveries)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          }
        />
      )}
    </Card>
  );
}

function TerminationsCard({ terminations }: { terminations: Record<string, number> }) {
  const entries = Object.entries(terminations).sort((a, b) => b[1] - a[1]);
  const total = entries.reduce((n, [, v]) => n + v, 0);
  const max = Math.max(1, ...entries.map(([, v]) => v));
  return (
    <Card>
      <CardTitle title="How retry chains ended" hint="Why each retry chain stopped. Only “Recovered” and “Repaired” end with a triple that passed." />
      {total === 0 ? (
        <EmptyState title="No retry chains">This run did not retry anything.</EmptyState>
      ) : (
        <table className="w-full text-[13px]">
          <caption className="sr-only">Retry chain endings, {total} chains in total</caption>
          <thead>
            <tr>
              <th scope="col" className="th">Ending</th>
              <th scope="col" className="th text-right">Chains</th>
            </tr>
          </thead>
          <tbody>
            {entries.map(([key, n]) => {
              const info = terminationInfo(key);
              return (
                <tr key={key} className={cx(n === 0 && "text-ink3")}>
                  <th scope="row" className="td text-left font-normal">
                    <div className="flex items-center gap-2">
                      <Badge tone={info.tone}>{info.label}</Badge>
                    </div>
                    {info.explain && n > 0 && <div className="mt-1 text-[11.5px] text-ink3">{info.explain}</div>}
                    {n > 0 && (
                      <div className="mt-1.5 h-1.5 rounded-full bg-line" aria-hidden>
                        <div
                          className={cx("h-full rounded-full", info.tone === "accept" ? "bg-accept" : info.tone === "reject" ? "bg-reject" : "bg-ink3")}
                          style={{ width: `${(n / max) * 100}%` }}
                        />
                      </div>
                    )}
                  </th>
                  <td className="td num text-right font-mono">
                    {int(n)}
                    {n > 0 && <span className="ml-1.5 text-2xs text-ink3">{pct(n / total, 0)}</span>}
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      )}
    </Card>
  );
}

// ── VSH ─────────────────────────────────────────────────────────────────

function VshCard({ vsh }: { vsh: NonNullable<RunDetail["vsh"]> }) {
  const keys = [...new Set([...Object.keys(vsh.vsh_rate ?? {}), ...Object.keys(vsh.gold_match ?? {})])];
  return (
    <Card>
      <CardTitle
        title="Rescued, but not in gold"
        hint="A rescued triple passes both checks. This asks how many of them also match the reference annotations, compared with first-try triples that passed. Gold is incomplete, so “not in gold” is not proof of a hallucination."
      />
      <p className="mb-3 text-[12.5px] text-ink2">
        {vsh.n_recovered != null && `${plural(vsh.n_recovered, "rescued triple")}`}
        {vsh.n_first_try_accepted != null && ` · ${plural(vsh.n_first_try_accepted, "first-try triple")} passed`}
      </p>
      {keys.length === 0 ? (
        <EmptyState title="No rates computed" />
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[620px] text-[13px]">
            <caption className="sr-only">Gold match of rescued versus first-try triples, by matcher</caption>
            <thead>
              <tr>
                <th scope="col" className="th">Matcher</th>
                <th scope="col" className="th text-right">Rescued, not in gold</th>
                <th scope="col" className="th text-right">Rescued in gold</th>
                <th scope="col" className="th text-right">First try in gold</th>
                <th scope="col" className="th text-right">Gap</th>
              </tr>
            </thead>
            <tbody>
              {keys.map((k) => {
                const rate = vsh.vsh_rate?.[k];
                const gm = vsh.gold_match?.[k];
                return (
                  <tr key={k}>
                    <th scope="row" className="td text-left font-mono font-medium text-ink">{k}</th>
                    <td className="td num text-right font-mono">
                      <CiCell c={rate} />
                      {rate?.matched != null && rate.total != null && (
                        <div className="text-2xs text-ink3">
                          {rate.matched}/{rate.total}
                        </div>
                      )}
                    </td>
                    <td className="td num text-right font-mono"><CiCell c={gm?.recovered} /></td>
                    <td className="td num text-right font-mono"><CiCell c={gm?.first_try} /></td>
                    <td className="td num text-right font-mono"><CiCell c={gm?.gap} /></td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
      {vsh.note && <p className="mt-3 text-[12px] leading-relaxed text-ink3">{vsh.note}</p>}
    </Card>
  );
}

// ── ablations ───────────────────────────────────────────────────────────

function AblationsCard({ ablations }: { ablations: NonNullable<RunDetail["ablations"]> }) {
  const [matcher, setMatcher] = useState<Matcher>("exact");
  const arms = Object.entries(ablations.arms) as [string, AblationArm][];
  return (
    <Card>
      <CardTitle
        title="What each stage adds"
        hint="Switch the stages on one at a time and score the kept triples against gold. Computed offline from this run's verdicts, so it costs no model calls."
        aside={
          <Segmented
            label="Gold matcher"
            value={matcher}
            onChange={setMatcher}
            options={[
              { value: "exact", label: "pair" },
              { value: "exact+rel", label: "pair + relation" },
            ]}
          />
        }
      />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[680px] text-[13px]">
          <caption className="sr-only">Ablation arms scored with the {matcher} matcher</caption>
          <thead>
            <tr>
              <th scope="col" className="th">Arm</th>
              <th scope="col" className="th">What is switched on</th>
              <th scope="col" className="th text-right">Triples kept</th>
              <th scope="col" className="th text-right">Precision</th>
              <th scope="col" className="th text-right">Recall</th>
              <th scope="col" className="th text-right">F1</th>
            </tr>
          </thead>
          <tbody>
            {arms.map(([k, a]) => (
              <tr key={k}>
                <th scope="row" className="td text-left font-mono font-medium text-ink">{k}</th>
                <td className="td text-ink2">{a.note}</td>
                <td className="td num text-right font-mono">{int(a.kept)}</td>
                <td className="td num text-right font-mono"><CiCell c={a[matcher]?.pair_precision} /></td>
                <td className="td num text-right font-mono"><CiCell c={a[matcher]?.relation_recall} /></td>
                <td className="td num text-right font-mono"><CiCell c={a[matcher]?.f1} /></td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {ablations.note && <p className="mt-3 text-[12px] leading-relaxed text-ink3">{ablations.note}</p>}
    </Card>
  );
}

// ── passages ────────────────────────────────────────────────────────────

type PassageFilter = "all" | "failed" | "recovered";

function PassagesCard({ id, heldOut }: { id: string; heldOut: boolean }) {
  const list = useApi<PassageList>(`/api/runs/${enc(id)}/passages`);
  return (
    <Card className="p-0">
      <div className="border-b border-line px-5 py-3">
        <h2 className="text-[15px] font-semibold text-ink">Passages</h2>
        <p className="mt-0.5 text-[12.5px] text-ink2">Open a passage to see each triple, its verdicts and its retry chain.</p>
      </div>
      <Async
        state={list}
        skeleton={
          <div aria-busy="true" aria-label="Loading passages" className="space-y-2 p-5">
            {[0, 1, 2, 3, 4].map((i) => (
              <div key={i} className="skeleton h-8" />
            ))}
          </div>
        }
      >
        {(l) => <PassageTable id={id} list={l} heldOut={heldOut} />}
      </Async>
    </Card>
  );
}

function PassageTable({ id, list, heldOut }: { id: string; list: PassageList; heldOut: boolean }) {
  const [filter, setFilter] = useState<PassageFilter>("all");
  const [query, setQuery] = useState("");
  const rows = useMemo(() => {
    const q = query.trim().toLowerCase();
    return list.passages.filter(
      (p) =>
        (filter === "all" || (filter === "failed" ? p.n_failed_roots > 0 : p.n_recovered > 0)) &&
        (!q || p.passage_id.toLowerCase().includes(q) || p.preview.toLowerCase().includes(q)),
    );
  }, [list.passages, filter, query]);

  if (list.passages.length === 0) return <EmptyState title="No passages">This run has no candidates on disk.</EmptyState>;

  return (
    <>
      <div className="flex flex-wrap items-end gap-3 px-5 py-3">
        <Segmented
          label="Show passages"
          value={filter}
          onChange={setFilter}
          options={[
            { value: "all", label: "all" },
            { value: "failed", label: "with failures" },
            { value: "recovered", label: "with rescues" },
          ]}
        />
        <label className="flex min-w-[200px] flex-1 flex-col gap-1 text-[12px] text-ink2 sm:max-w-xs">
          Search passages
          <input type="search" className="input py-1.5" placeholder="PMID or words in the text…" value={query} onChange={(e) => setQuery(e.target.value)} />
        </label>
        <span className="ml-auto pb-1.5 font-mono text-2xs text-ink3" aria-live="polite">
          {rows.length} of {list.passages.length}
        </span>
      </div>
      {heldOut && !list.gold_available && (
        <div className="px-5 pb-3">
          <LockNotice />
        </div>
      )}
      {rows.length === 0 ? (
        <EmptyState title="No passages match">Try another filter or clear the search.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[900px] text-[13px]">
            <caption className="sr-only">Passages in run {id}</caption>
            <thead>
              <tr>
                <th scope="col" className="th">Passage</th>
                <th scope="col" className="th">Text</th>
                <th scope="col" className="th text-right" title="Triples on the first try">First try</th>
                <th scope="col" className="th text-right" title="First-try triples that failed a check">Failed</th>
                <th scope="col" className="th text-right" title="Failed triples a retry rescued">Rescued</th>
                <th scope="col" className="th text-right" title="Fail verdicts across all attempts">Rejections</th>
                <th scope="col" className="th text-right" title="Triples kept in the graph">Kept</th>
                {list.gold_available && (
                  <th scope="col" className="th text-right" title="Gold relations found by a kept triple">Gold found</th>
                )}
              </tr>
            </thead>
            <tbody>
              {rows.map((p) => (
                <tr key={p.passage_id} className="hover:bg-panel2/50">
                  <th scope="row" className="td whitespace-nowrap text-left font-normal">
                    <Link href={`/passage/?run=${enc(id)}&id=${enc(p.passage_id)}`} className="link font-mono text-[12.5px] font-medium">
                      {passageLabel(p.passage_id)}
                    </Link>
                  </th>
                  <td className="td max-w-[420px] text-ink2">
                    <span className="line-clamp-2">{p.preview || dash}</span>
                  </td>
                  <td className="td num text-right font-mono">{int(p.n_attempt0)}</td>
                  <td className={cx("td num text-right font-mono", p.n_failed_roots > 0 && "text-reject")}>{int(p.n_failed_roots)}</td>
                  <td className={cx("td num text-right font-mono", p.n_recovered > 0 && "text-accept")}>{int(p.n_recovered)}</td>
                  <td className="td num text-right font-mono text-ink2">{int(p.n_rejections)}</td>
                  <td className="td num text-right font-mono text-ink">{int(p.n_kept)}</td>
                  {list.gold_available && (
                    <td className="td num text-right font-mono">
                      {p.gold ? (
                        <>
                          {p.gold.found}
                          <span className="text-ink3">/{p.gold.relations}</span>
                        </>
                      ) : (
                        dash
                      )}
                    </td>
                  )}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </>
  );
}
