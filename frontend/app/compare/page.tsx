"use client";

import { ArrowLeftRight, ArrowRight, GitCompareArrows, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { type ReactNode, Suspense, useCallback } from "react";

import { ChartOrTable, GroupedBars, IntervalPlot, SERIES } from "@/components/charts";
import { RunPicker } from "@/components/RunPicker";
import { Async, Badge, Card, CardTitle, EmptyState, PageHeader, PageSkeleton, ReasonChip, SplitBadge, Stat, cx } from "@/components/ui";
import { enc, useApi, type ArmTotals, type Compare, type Diff, type ReasonStats, type RetryPair, type RunSummary } from "@/lib/api";
import { dash, dateTime, int, pct, pval, runLabel, signed } from "@/lib/format";
import { ARM_COLOR, detectorLabel, systemLabel, thresholdLabel } from "@/lib/runs";

/** Fixed colours for "run A" and "run B" on this page. */
const A_COLOR = SERIES[0];
const B_COLOR = SERIES[1];

export default function ComparePage() {
  return (
    <>
      <PageHeader
        eyebrow="Compare runs"
        title="Put two runs side by side"
        lead="Pick any two runs. You see how their settings differ, how each failure reason fared, and, when the two runs were scored as a pair on the same failed triples, a fair head-to-head test."
      />
      <Suspense fallback={<PageSkeleton />}>
        <CompareBody />
      </Suspense>
    </>
  );
}

function CompareBody() {
  const params = useSearchParams();
  const router = useRouter();
  const a = params.get("a");
  const b = params.get("b");
  const runs = useApi<RunSummary[]>("/api/runs");

  const setRuns = useCallback(
    (next: { a?: string | null; b?: string | null }) => {
      const q = new URLSearchParams(params.toString());
      for (const [k, v] of Object.entries(next)) {
        if (v) q.set(k, v);
        else q.delete(k);
      }
      const s = q.toString();
      router.replace(s ? `/compare/?${s}` : "/compare/", { scroll: false });
    },
    [params, router],
  );

  const ready = a && b && a !== b;
  const cmp = useApi<Compare>(ready ? `/api/compare?a=${enc(a)}&b=${enc(b)}` : null);

  return (
    <div className="space-y-6">
      <Async
        state={runs}
        skeleton={<div className="skeleton h-24" aria-busy="true" aria-label="Loading runs" />}
      >
        {(list) =>
          list.length === 0 ? (
            <Card>
              <EmptyState title="No runs yet" icon={<GitCompareArrows size={22} aria-hidden />}>
                Run the pipeline at least twice, then come back to compare.
              </EmptyState>
            </Card>
          ) : (
            <Card>
              <div className="grid items-end gap-4 md:grid-cols-[minmax(0,1fr)_auto_minmax(0,1fr)]">
                <RunPicker runs={list} value={a} onChange={(id) => setRuns({ a: id })} label="Run A" />
                <button
                  type="button"
                  className="btn justify-center"
                  onClick={() => setRuns({ a: b, b: a })}
                  disabled={!a && !b}
                  aria-label="Swap run A and run B"
                  title="Swap run A and run B"
                >
                  <ArrowLeftRight size={14} aria-hidden /> <span className="md:sr-only">Swap</span>
                </button>
                <RunPicker runs={list} value={b} onChange={(id) => setRuns({ b: id })} label="Run B" />
              </div>
              {a && !list.some((r) => r.run_id === a) && <UnknownRun which="A" id={a} />}
              {b && !list.some((r) => r.run_id === b) && <UnknownRun which="B" id={b} />}
            </Card>
          )
        }
      </Async>

      {!a || !b ? (
        <Card>
          <EmptyState title="Choose two runs" icon={<GitCompareArrows size={22} aria-hidden />}>
            Pick run A and run B above. The page link updates as you choose, so you can share a comparison.
          </EmptyState>
        </Card>
      ) : a === b ? (
        <Card>
          <EmptyState title="That is the same run twice">Pick a different run for A or B.</EmptyState>
        </Card>
      ) : (
        <Async state={cmp}>{(c) => <CompareResult c={c} />}</Async>
      )}
    </div>
  );
}

function UnknownRun({ which, id }: { which: string; id: string }) {
  return (
    <p className="mt-3 text-[13px] text-reject" role="status">
      Run {which} <span className="font-mono">{id}</span> is not in the run list.
    </p>
  );
}

// ── result ────────────────────────────────────────────────────────────────

function CompareResult({ c }: { c: Compare }) {
  return (
    <div className="space-y-6">
      {!c.comparable && (
        <div role="alert" className="flex items-start gap-3 rounded-md border border-retry/40 bg-retry/5 p-4 text-sm text-ink2">
          <TriangleAlert size={16} className="mt-0.5 shrink-0 text-retry" aria-hidden />
          <div>
            <div className="font-medium text-ink">These runs used different data splits</div>
            Run A is on <span className="font-mono">{c.a.split ?? "?"}</span> and run B is on{" "}
            <span className="font-mono">{c.b.split ?? "?"}</span>. Any difference below mixes the method with the data, so do not
            read it as one method beating the other.
          </div>
        </div>
      )}
      <Glance a={c.a} b={c.b} />
      {c.paired ? <Paired pair={c.paired} a={c.a} b={c.b} /> : <NoPair />}
      <PerReason rows={c.per_reason} />
      <ConfigDiff diff={c.config_diff} />
    </div>
  );
}

// ── at a glance ──────────────────────────────────────────────────────────

function RunHead({ r, which, color }: { r: RunSummary; which: string; color: string }) {
  return (
    <div className="flex min-w-0 flex-col gap-1">
      <span className="flex items-center gap-1.5 font-mono text-2xs uppercase tracking-wider text-ink3">
        <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: color }} />
        Run {which}
      </span>
      <Link href={`/run/?id=${enc(r.run_id)}`} className="link inline-flex items-center gap-1 font-mono text-[13px] normal-case">
        {runLabel(r.run_id)} <ArrowRight size={12} aria-hidden />
      </Link>
      <span className="flex flex-wrap gap-1">
        <SplitBadge split={r.split} heldOut={r.held_out} />
        {!r.complete && <Badge tone="reject">incomplete</Badge>}
      </span>
    </div>
  );
}

type GlanceRow = { label: string; hint?: string; a: ReactNode; b: ReactNode; diff?: ReactNode; same?: boolean };

function f1Of(r: RunSummary) {
  return r.eval?.exact?.f1 ?? null;
}

function Glance({ a, b }: { a: RunSummary; b: RunSummary }) {
  const num = (label: string, pick: (r: RunSummary) => number | null, hint?: string): GlanceRow => {
    const va = pick(a);
    const vb = pick(b);
    return {
      label,
      hint,
      a: int(va),
      b: int(vb),
      diff: va != null && vb != null ? signed(vb - va) : dash,
      same: va === vb,
    };
  };
  const txt = (label: string, pick: (r: RunSummary) => string | null): GlanceRow => {
    const va = pick(a) ?? dash;
    const vb = pick(b) ?? dash;
    return { label, a: va, b: vb, same: va === vb };
  };
  const fa = f1Of(a);
  const fb = f1Of(b);
  const evalRows: GlanceRow[] =
    fa || fb
      ? [
          {
            label: "F1 against gold (pair match)",
            hint: "Kept triples scored against BioRED gold; a triple counts if its subject and object match a gold pair.",
            a: fa ? pct(fa.value) : dash,
            b: fb ? pct(fb.value) : dash,
            diff: fa?.value != null && fb?.value != null ? `${signed((fb.value - fa.value) * 100, 1)} pts` : dash,
            same: fa?.value === fb?.value,
          },
        ]
      : [];

  const rows: GlanceRow[] = [
    txt("Created", (r) => dateTime(r.created_at)),
    txt("Retry", systemLabel),
    txt("Model", (r) => r.model_id),
    txt("Provider", (r) => r.provider),
    txt("Detector", detectorLabel),
    txt("Verifier", (r) => (r.verify.enabled ? `${r.verify.backend ?? "?"}${r.verify.constraints ? ` · ${r.verify.constraints}` : ""}` : "off")),
    num("Passages", (r) => r.counts.passages),
    num("First-try triples", (r) => r.counts.attempt0),
    num("Failed on first try", (r) => r.counts.failed_attempt0),
    num("Rescued by retry", (r) => r.counts.recovered),
    num("Kept in the graph", (r) => r.counts.final_accepted),
    num("Input tokens", (r) => r.tokens.input),
    num("Output tokens", (r) => r.tokens.output),
    num("Extra tokens spent on retries", (r) => r.tokens.retry_extra),
    ...evalRows,
  ];

  return (
    <Card>
      <CardTitle title="At a glance" hint="Totals each run wrote for itself. Rows where the two runs differ are in full ink. B − A is run B minus run A." />
      <div className="overflow-x-auto">
        <table className="w-full min-w-[620px] text-[13px]">
          <caption className="sr-only">Run A and run B summary, side by side</caption>
          <thead>
            <tr>
              <th className="th w-[28%]" scope="col">
                <span className="sr-only">Measure</span>
              </th>
              <th className="th normal-case tracking-normal" scope="col">
                <RunHead r={a} which="A" color={A_COLOR} />
              </th>
              <th className="th normal-case tracking-normal" scope="col">
                <RunHead r={b} which="B" color={B_COLOR} />
              </th>
              <th className="th text-right align-bottom" scope="col">
                B − A
              </th>
            </tr>
          </thead>
          <tbody>
            {rows.map((r) => (
              <tr key={r.label}>
                <th scope="row" className="td text-left font-normal text-ink2" title={r.hint}>
                  {r.label}
                </th>
                <td className={cx("td num font-mono", r.same ? "text-ink3" : "text-ink")}>{r.a}</td>
                <td className={cx("td num font-mono", r.same ? "text-ink3" : "text-ink")}>{r.b}</td>
                <td className="td num text-right font-mono text-ink2">{r.diff ?? ""}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

// ── paired retry result ──────────────────────────────────────────────────

const flipDiff = (d: Diff): Diff => ({ value: -d.value, ci_low: -d.ci_high, ci_high: -d.ci_low });

/** score_paired picks its own A/B order. Turn the pair round so "A" always means the run picked as A here. */
function orient(p: RetryPair & { source?: string }, aId: string): RetryPair & { source?: string } {
  if (p.a.run === aId) return p;
  const counts: Record<string, number> = {};
  for (const [k, n] of Object.entries(p.calls.per_root_difference_counts ?? {})) counts[String(-Number(k))] = n;
  return {
    ...p,
    a: p.b,
    b: p.a,
    totals: { a: p.totals.b, b: p.totals.a },
    tokens: { difference: flipDiff(p.tokens.difference) },
    calls: {
      difference: flipDiff(p.calls.difference),
      sign_test: { ...p.calls.sign_test, n_plus: p.calls.sign_test.n_minus, n_minus: p.calls.sign_test.n_plus },
      per_root_difference_counts: counts,
    },
    recovery: { ...p.recovery, a_only: p.recovery.b_only, b_only: p.recovery.a_only },
  };
}

function domainOf(vals: number[]): [number, number] {
  const lo = Math.min(0, ...vals);
  const hi = Math.max(0, ...vals);
  const pad = (hi - lo) * 0.08 || 1;
  return [lo - pad, hi + pad];
}

function NoPair() {
  return (
    <Card>
      <CardTitle title="Head-to-head test" />
      <EmptyState title="No paired score for these two runs">
        A fair head-to-head needs both runs scored together on the same failed triples (scripts/score_paired.py). These two were
        not, so only their separate totals are shown.
      </EmptyState>
    </Card>
  );
}

function Paired({ pair, a, b }: { pair: RetryPair & { source?: string }; a: RunSummary; b: RunSummary }) {
  const p = orient(pair, a.run_id);
  const ta = p.totals.a;
  const tb = p.totals.b;
  const armA = p.a.arm;
  const armB = p.b.arm;
  const colorA = ARM_COLOR[armA] ?? A_COLOR;
  const colorB = ARM_COLOR[armB] ?? B_COLOR;
  const st = p.calls.sign_test;
  const diffRow = (key: string, d: Diff, fmt: (n: number) => string) => ({
    key,
    label: <span className="capitalize">{`${armA} minus ${armB}`}</span>,
    sub: thresholdLabel(p.detect_threshold),
    value: d.value,
    lo: d.ci_low,
    hi: d.ci_high,
    color: colorB,
    tip: (
      <div className="space-y-0.5">
        <div className="font-medium capitalize text-ink">{`${armA} minus ${armB}`}</div>
        <div className="text-ink2">
          {fmt(d.value)} (95% CI {fmt(d.ci_low)} to {fmt(d.ci_high)})
        </div>
      </div>
    ),
  });
  const callRow = diffRow("calls", p.calls.difference, (n) => signed(n));
  const tokRow = diffRow("tokens", p.tokens.difference, (n) => signed(n));
  const perRoot = Object.entries(p.calls.per_root_difference_counts ?? {})
    .map(([k, n]) => [Number(k), n] as const)
    .sort((x, y) => x[0] - y[0]);

  return (
    <Card>
      <CardTitle
        title="Head-to-head on the same failed triples"
        hint="Both runs retried the same failed triples with the same budget, so differences come from the retry prompt alone. Intervals resample passages 1,000 times."
        aside={
          <span className="flex flex-wrap items-center gap-1.5">
            <Badge>{thresholdLabel(p.detect_threshold)}</Badge>
            {pair.source && <Badge title="Aggregate file this came from">{pair.source}</Badge>}
          </span>
        }
      />
      <p className="mb-4 text-[13px] text-ink2">
        Run A retried with the{" "}
        <span className="font-medium capitalize" style={{ color: colorA }}>
          {armA}
        </span>{" "}
        prompt, run B with the{" "}
        <span className="font-medium capitalize" style={{ color: colorB }}>
          {armB}
        </span>{" "}
        prompt. “A minus B” below means run A’s number minus run B’s.
      </p>

      <section aria-label="Paired headline numbers" className="mb-6 grid gap-4 sm:grid-cols-3">
        <Stat
          label="Failed triples rescued"
          value={
            <>
              {int(ta.n_recovered_roots)}
              <span className="text-ink3"> vs {int(tb.n_recovered_roots)}</span>
            </>
          }
          sub={`A vs B, of ${int(ta.n_roots)} failed triples · ${pval(p.recovery.p_exact)}`}
          hint="Failed triples that a retry turned into a triple passing every check. The p-value is an exact McNemar test on the triples only one arm rescued."
          tone="accept"
        />
        <Stat
          label="Model calls, A minus B"
          value={signed(p.calls.difference.value)}
          sub={`95% CI ${signed(p.calls.difference.ci_low)} to ${signed(p.calls.difference.ci_high)}`}
          hint="Negative means run A needed fewer model calls in total."
        />
        <Stat
          label="Tokens, A minus B"
          value={`${signed(p.tokens.difference.value / 1000, 1)}k`}
          sub={`95% CI ${signed(p.tokens.difference.ci_low / 1000, 1)}k to ${signed(p.tokens.difference.ci_high / 1000, 1)}k`}
          hint="Tokens are what a retry costs. Negative means run A was cheaper."
        />
      </section>

      <div className="grid gap-6 lg:grid-cols-2">
        <div>
          <h3 className="mb-1 text-[14px] font-medium text-ink">Extra model calls: A minus B</h3>
          <p className="mb-3 text-[12.5px] text-ink2">Left of zero = run A needed fewer calls.</p>
          <ChartOrTable
            label="call difference"
            chart={
              <IntervalPlot
                rows={[callRow]}
                domain={domainOf([callRow.lo, callRow.hi])}
                reference={{ value: 0, label: "no difference" }}
                format={(n) => signed(n)}
                axisLabel="calls"
              />
            }
            table={<DiffTable d={p.calls.difference} fmt={(n) => signed(n)} unit="calls" />}
          />
        </div>
        <div>
          <h3 className="mb-1 text-[14px] font-medium text-ink">Extra tokens: A minus B</h3>
          <p className="mb-3 text-[12.5px] text-ink2">Left of zero = run A was cheaper.</p>
          <ChartOrTable
            label="token difference"
            chart={
              <IntervalPlot
                rows={[tokRow]}
                domain={domainOf([tokRow.lo, tokRow.hi])}
                reference={{ value: 0, label: "no difference" }}
                format={(n) => `${signed(Math.round(n / 1000))}k`}
                axisLabel="tokens"
              />
            }
            table={<DiffTable d={p.tokens.difference} fmt={(n) => signed(n)} unit="tokens" />}
          />
        </div>
      </div>

      <div className="mt-6 grid gap-6 xl:grid-cols-[minmax(0,1.2fr)_minmax(0,1fr)]">
        <div>
          <h3 className="mb-1 text-[14px] font-medium text-ink">Which failed triples got rescued</h3>
          <p className="mb-3 text-[12.5px] text-ink2">Each failed triple is tried under both arms. “Only A” counts triples run A rescued and run B did not.</p>
          <div className="overflow-x-auto">
            <table className="w-full min-w-[440px] text-[13px]">
              <thead>
                <tr>
                  <th className="th text-right" scope="col">Both</th>
                  <th className="th text-right" scope="col">Only A</th>
                  <th className="th text-right" scope="col">Only B</th>
                  <th className="th text-right" scope="col">Neither</th>
                  <th className="th text-right" scope="col">McNemar exact</th>
                </tr>
              </thead>
              <tbody>
                <tr>
                  <td className="td num text-right font-mono">{int(p.recovery.both)}</td>
                  <td className="td num text-right font-mono text-ink">{int(p.recovery.a_only)}</td>
                  <td className="td num text-right font-mono text-ink">{int(p.recovery.b_only)}</td>
                  <td className="td num text-right font-mono text-ink3">{int(p.recovery.neither)}</td>
                  <td className={cx("td num text-right font-mono", p.recovery.p_exact < 0.05 ? "text-ink" : "text-ink3")}>{pval(p.recovery.p_exact)}</td>
                </tr>
              </tbody>
            </table>
          </div>

          <h3 className="mb-1 mt-6 text-[14px] font-medium text-ink">Sign test on model calls</h3>
          <p className="mb-3 text-[12.5px] text-ink2">
            For each failed triple, did run A use more calls than run B, fewer, or the same? Ties are left out of the test.
          </p>
          <dl className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <MiniStat label="A used more" value={int(st.n_plus)} />
            <MiniStat label="A used fewer" value={int(st.n_minus)} />
            <MiniStat label="Same" value={int(st.n_ties)} />
            <MiniStat label="Two-sided" value={pval(st.p_two_sided)} />
          </dl>
        </div>

        <div>
          <h3 className="mb-1 text-[14px] font-medium text-ink">Totals per arm</h3>
          <p className="mb-3 text-[12.5px] text-ink2">Summed over every failed triple in the pair.</p>
          <TotalsTable ta={ta} tb={tb} armA={armA} armB={armB} colorA={colorA} colorB={colorB} />
        </div>
      </div>

      {perRoot.length > 0 && (
        <div className="mt-6">
          <h3 className="mb-1 text-[14px] font-medium text-ink">Calls per failed triple, A minus B</h3>
          <p className="mb-3 text-[12.5px] text-ink2">How many failed triples had each difference in model calls. Negative = run A used fewer.</p>
          <ChartOrTable
            label="per-triple call differences"
            chart={
              <GroupedBars
                groups={perRoot.map(([d, n]) => ({ key: String(d), label: `${signed(d)} calls`, values: [n] }))}
                series={[{ label: "failed triples", color: colorA }]}
                labelWidth={90}
              />
            }
            table={
              <table className="w-full text-[13px]">
                <thead>
                  <tr>
                    <th className="th" scope="col">Calls, A minus B</th>
                    <th className="th text-right" scope="col">Failed triples</th>
                  </tr>
                </thead>
                <tbody>
                  {perRoot.map(([d, n]) => (
                    <tr key={d}>
                      <td className="td num font-mono">{signed(d)}</td>
                      <td className="td num text-right font-mono text-ink">{int(n)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            }
          />
        </div>
      )}
    </Card>
  );
}

function MiniStat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="rounded-md border border-line bg-bg px-3 py-2">
      <dt className="text-[12px] text-ink3">{label}</dt>
      <dd className="num font-mono text-[15px] text-ink">{value}</dd>
    </div>
  );
}

function DiffTable({ d, fmt, unit }: { d: Diff; fmt: (n: number) => string; unit: string }) {
  return (
    <table className="w-full text-[13px]">
      <thead>
        <tr>
          <th className="th" scope="col">Measure</th>
          <th className="th text-right" scope="col">A minus B</th>
          <th className="th text-right" scope="col">95% CI</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td className="td">{unit}</td>
          <td className="td num text-right font-mono text-ink">{fmt(d.value)}</td>
          <td className="td num text-right font-mono">
            {fmt(d.ci_low)} to {fmt(d.ci_high)}
          </td>
        </tr>
      </tbody>
    </table>
  );
}

function TotalsTable({
  ta,
  tb,
  armA,
  armB,
  colorA,
  colorB,
}: {
  ta: ArmTotals;
  tb: ArmTotals;
  armA: string;
  armB: string;
  colorA: string;
  colorB: string;
}) {
  const rows: [string, keyof ArmTotals][] = [
    ["Failed triples", "n_roots"],
    ["Rescued", "n_recovered_roots"],
    ["Accepted retry chains", "n_accepted_chains"],
    ["Model calls", "calls"],
    ["API calls (not cached)", "api_calls"],
    ["Input tokens", "input_tokens"],
    ["Output tokens", "output_tokens"],
    ["All tokens", "tokens"],
  ];
  const head = (which: string, arm: string, color: string) => (
    <span className="inline-flex items-center gap-1.5">
      <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: color }} />
      {which} · <span className="capitalize">{arm}</span>
    </span>
  );
  return (
    <div className="overflow-x-auto">
      <table className="w-full text-[13px]">
        <thead>
          <tr>
            <th className="th" scope="col">
              <span className="sr-only">Measure</span>
            </th>
            <th className="th text-right normal-case" scope="col">{head("A", armA, colorA)}</th>
            <th className="th text-right normal-case" scope="col">{head("B", armB, colorB)}</th>
          </tr>
        </thead>
        <tbody>
          {rows.map(([label, k]) => (
            <tr key={k}>
              <th scope="row" className="td text-left font-normal text-ink2">{label}</th>
              <td className="td num text-right font-mono text-ink">{int(ta[k])}</td>
              <td className="td num text-right font-mono text-ink">{int(tb[k])}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

// ── per reason ───────────────────────────────────────────────────────────

function rate(s: ReasonStats | null): string {
  return s && s.attempts > 0 ? pct(s.recoveries / s.attempts, 0) : dash;
}

function PerReason({ rows }: { rows: Compare["per_reason"] }) {
  const active = (s: ReasonStats | null) => !!s && (s.attempts > 0 || s.chains > 0);
  const shown = rows.filter((r) => active(r.a) || active(r.b));
  const hidden = rows.length - shown.length;
  return (
    <Card>
      <CardTitle
        title="Retries by failure reason"
        hint="Each retry attempt is triggered by the reason the previous try failed. Attempts = retries sent for that reason; passed = retries whose triple then passed both checks; chains = failed first-try triples whose first failure was this reason."
      />
      {shown.length === 0 ? (
        <EmptyState title="Neither run retried anything">Both runs had no retry attempts, or did not write per-reason results.</EmptyState>
      ) : (
        <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.2fr)]">
          <ChartOrTable
            label="retries passed per reason"
            chart={
              <GroupedBars
                groups={shown.map((r) => ({
                  key: r.reason,
                  label: r.reason,
                  values: [r.a?.recoveries ?? 0, r.b?.recoveries ?? 0],
                  tip: (
                    <div className="space-y-0.5">
                      <div className="font-mono font-medium">{r.reason}</div>
                      <div className="text-ink2">
                        A: {int(r.a?.recoveries ?? 0)} of {int(r.a?.attempts ?? 0)} retries passed
                      </div>
                      <div className="text-ink2">
                        B: {int(r.b?.recoveries ?? 0)} of {int(r.b?.attempts ?? 0)} retries passed
                      </div>
                    </div>
                  ),
                }))}
                series={[
                  { label: "Run A: retries that passed", color: A_COLOR },
                  { label: "Run B: retries that passed", color: B_COLOR },
                ]}
              />
            }
            table={<ReasonTable rows={shown} />}
          />
          <ReasonTable rows={shown} />
        </div>
      )}
      {shown.length > 0 && hidden > 0 && (
        <p className="mt-3 text-[12px] text-ink3">
          {hidden} reason{hidden === 1 ? "" : "s"} with no retries in either run {hidden === 1 ? "is" : "are"} not shown.
        </p>
      )}
    </Card>
  );
}

function ReasonTable({ rows }: { rows: Compare["per_reason"] }) {
  const cells = (s: ReasonStats | null) => (
    <>
      <td className="td num text-right font-mono">{s ? `${int(s.recoveries)}/${int(s.attempts)}` : dash}</td>
      <td className="td num text-right font-mono text-ink">{rate(s)}</td>
      <td className="td num text-right font-mono">{s ? `${int(s.chains_recovered)}/${int(s.chains)}` : dash}</td>
    </>
  );
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[640px] text-[13px]">
        <thead>
          <tr>
            <th className="th" scope="col" rowSpan={2}>Reason</th>
            <th className="th border-b border-line text-center" scope="colgroup" colSpan={3}>Run A</th>
            <th className="th border-b border-line text-center" scope="colgroup" colSpan={3}>Run B</th>
          </tr>
          <tr>
            <RunSubHeads />
            <RunSubHeads />
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={r.reason}>
              <th scope="row" className="td text-left font-normal">
                <ReasonChip code={r.reason} />
              </th>
              {cells(r.a)}
              {cells(r.b)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

/** Sub-header cells for one run's column group. */
function RunSubHeads() {
  return (
    <>
      <th className="th text-right" scope="col" title="Retries that passed / retries sent">Passed</th>
      <th className="th text-right" scope="col">Rate</th>
      <th className="th text-right" scope="col" title="Chains rescued / chains started with this reason">Chains</th>
    </>
  );
}

// ── config diff ──────────────────────────────────────────────────────────

function show(v: unknown): string {
  if (v === undefined || v === null) return dash;
  if (typeof v === "string") return v;
  return JSON.stringify(v);
}

function ConfigDiff({ diff }: { diff: Compare["config_diff"] }) {
  return (
    <Card>
      <CardTitle
        title="Settings that differ"
        hint="Each run's config.json, flattened to dotted keys. Only keys whose value differs are listed. A dash means the key is missing from that run."
        aside={<Badge>{diff.length} key{diff.length === 1 ? "" : "s"}</Badge>}
      />
      {diff.length === 0 ? (
        <EmptyState title="Same settings">The two runs share every config value.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[620px] text-[13px]">
            <thead>
              <tr>
                <th className="th" scope="col">Setting</th>
                <th className="th" scope="col">Run A</th>
                <th className="th" scope="col">Run B</th>
              </tr>
            </thead>
            <tbody>
              {diff.map((d) => (
                <tr key={d.key}>
                  <th scope="row" className="td text-left font-mono font-normal text-ink2">{d.key}</th>
                  <td className="td break-all font-mono text-ink">{show(d.a)}</td>
                  <td className="td break-all font-mono text-ink">{show(d.b)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
