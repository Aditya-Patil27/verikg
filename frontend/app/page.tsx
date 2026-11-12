"use client";

import { ArrowRight, FileText, Network, RotateCcw, ScanSearch, ShieldCheck, TriangleAlert } from "lucide-react";
import Link from "next/link";
import { useMemo, useState } from "react";

import { ChartOrTable, IntervalPlot, Legend, SERIES } from "@/components/charts";
import { Async, Badge, Card, CardTitle, PageHeader, Segmented, Stat, cx } from "@/components/ui";
import { enc, useApi, type AblationArm, type Matcher, type Overview, type RetryPair, type RunDetail } from "@/lib/api";
import { dec, int, pct, pval, runLabel, signed } from "@/lib/format";
import { ARM_COLOR, ARM_EXPLAIN, pairTitle, thresholdLabel } from "@/lib/runs";

export default function OverviewPage() {
  const ov = useApi<Overview>("/api/overview");
  return (
    <>
      <PageHeader
        eyebrow="Overview"
        title="Can telling the model why it was wrong fix its mistakes?"
        lead={
          <>
            VeriKG reads biomedical abstracts and pulls out facts as triples, like{" "}
            <em className="not-italic text-ink">“aspirin · treats · headache”</em>. Every triple is checked twice. When a check
            fails, the model gets one more chance, and we measure whether a precise reason helps more than a vague one.
          </>
        }
      />
      <Async state={ov}>{(o) => <OverviewBody o={o} />}</Async>
    </>
  );
}

function OverviewBody({ o }: { o: Overview }) {
  const splits = Object.keys(o.retry).sort((a, b) => (a === "dev" ? -1 : b === "dev" ? 1 : a.localeCompare(b)));
  const [split, setSplit] = useState(splits[0] ?? "dev");
  const headlineId = o.retry.dev?.arms.find((a) => a.arm === "targeted" && a.detect_threshold === 0)?.run_id ?? null;
  const placebo = o.retry.dev?.pairs.find((p) => p.key.startsWith("targeted_vs_placebo"));
  const pubmed = o.detector?.pubmedbert;

  return (
    <div className="space-y-6">
      {headlineId && <Pipeline runId={headlineId} />}

      <section aria-label="Headline numbers" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        {placebo && (
          <>
            <Card>
              <Stat
                label="Triples rescued by retry"
                value={
                  <>
                    {placebo.totals.a.n_recovered_roots}
                    <span className="text-ink3"> vs {placebo.totals.b.n_recovered_roots}</span>
                  </>
                }
                sub={`targeted vs placebo, of ${placebo.totals.a.n_roots} failed triples · ${pval(placebo.recovery.p_exact)}`}
                hint="How many failed triples a retry turned into a triple that passed every check. Targeted retries name the reason; placebo retries only say “rejected”. The p-value is an exact McNemar test on the same failed triples."
                tone="accept"
              />
            </Card>
            <Card>
              <Stat
                label="Model calls, targeted minus placebo"
                value={signed(placebo.calls.difference.value)}
                sub={`95% CI ${signed(placebo.calls.difference.ci_low)} to ${signed(placebo.calls.difference.ci_high)} · ${pval(placebo.calls.sign_test.p_two_sided)}`}
                hint="Negative means targeted retries needed fewer model calls in total. The interval comes from resampling passages 1,000 times; the p-value is a sign test over failed triples."
              />
            </Card>
          </>
        )}
        {headlineId && <VshTile runId={headlineId} />}
        {pubmed && (
          <Card>
            <Stat
              label="Hallucination detector AUROC"
              value={dec(pubmed.auroc, 3)}
              sub={`PubMedBERT · 95% CI ${dec(pubmed.ci[0])}–${dec(pubmed.ci[1])} · 0.5 = coin flip`}
              hint="How well the detector's score ranks gold-matching triples above non-matching ones, on dev first-try triples. 1.0 is perfect, 0.5 is guessing."
            />
          </Card>
        )}
      </section>

      <Card>
        <CardTitle
          title="Retry arms, head to head"
          hint="Each comparison runs two arms on the same failed triples with the same retry budget, so the difference is down to the prompt alone."
          aside={
            splits.length > 1 && (
              <Segmented
                label="Data split"
                value={split}
                onChange={setSplit}
                options={splits.map((s) => ({ value: s, label: s === "test" ? "test 🔒" : s }))}
              />
            )
          }
        />
        <ArmGlossary />
        {o.retry[split] ? <RetrySection pairs={o.retry[split].pairs} split={split} /> : <p className="text-sm text-ink2">No paired runs for this split.</p>}
      </Card>

      {o.ablations.length > 0 && <Ablations ablations={o.ablations} />}

      {o.detector && <DetectorTeaser det={o.detector} />}

      <Caveats />
    </div>
  );
}

// ── pipeline strip ────────────────────────────────────────────────────────

function Pipeline({ runId }: { runId: string }) {
  const run = useApi<RunDetail>(`/api/runs/${enc(runId)}`);
  const c = run.data?.summary.counts;
  const steps = [
    { icon: FileText, title: "Read", value: c?.passages, unit: "abstracts", text: "PubMed passages from the BioRED dev split." },
    { icon: ScanSearch, title: "Extract", value: c?.attempt0, unit: "triples", text: "The model's first try, with a quoted evidence sentence for each." },
    { icon: ShieldCheck, title: "Check", value: c?.failed_attempt0, unit: "failed", text: "A hallucination check and a schema check judge every triple.", tone: "reject" },
    { icon: RotateCcw, title: "Retry", value: c?.recovered, unit: "rescued", text: "Failed triples go back to the model with the reason attached.", tone: "accept" },
    { icon: Network, title: "Graph", value: c?.final_accepted, unit: "kept", text: "Only triples that pass both checks enter the knowledge graph." },
  ] as const;
  return (
    <Card className="p-0">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b border-line px-5 py-3">
        <h2 className="text-[15px] font-semibold text-ink">How one run flows</h2>
        <Link href={`/run/?id=${enc(runId)}`} className="link inline-flex items-center gap-1 text-[13px]">
          Open run {runLabel(runId)} <ArrowRight size={13} aria-hidden />
        </Link>
      </div>
      <ol className="grid grid-cols-1 divide-y divide-line sm:grid-cols-5 sm:divide-x sm:divide-y-0">
        {steps.map((s, i) => (
          <li key={s.title} className="relative flex gap-3 px-5 py-4 sm:flex-col sm:gap-2">
            <div className="flex items-center gap-2">
              <span className="flex h-7 w-7 items-center justify-center rounded-md bg-panel2 text-ink2">
                <s.icon size={15} aria-hidden />
              </span>
              <span className="font-mono text-2xs text-ink3">0{i + 1}</span>
              <span className="text-[14px] font-medium text-ink">{s.title}</span>
            </div>
            <div className="min-w-0">
              <div
                className={cx(
                  "num text-[26px] font-semibold leading-tight",
                  "tone" in s && s.tone === "reject" ? "text-reject" : "tone" in s && s.tone === "accept" ? "text-accept" : "text-ink",
                )}
              >
                {s.value == null ? <span className="skeleton inline-block h-6 w-12 align-middle" /> : int(s.value)}
                <span className="ml-1.5 text-[13px] font-normal text-ink3">{s.unit}</span>
              </div>
              <p className="mt-1 text-[12.5px] leading-snug text-ink2">{s.text}</p>
            </div>
          </li>
        ))}
      </ol>
    </Card>
  );
}

function VshTile({ runId }: { runId: string }) {
  const run = useApi<RunDetail>(`/api/runs/${enc(runId)}`);
  const v = run.data?.vsh?.vsh_rate?.exact;
  const gm = run.data?.vsh?.gold_match?.exact;
  return (
    <Card>
      <Stat
        label="Rescued triples not found in gold"
        value={v ? pct(v.value, 0) : <span className="skeleton inline-block h-7 w-16" />}
        sub={
          v && gm
            ? `${v.matched}/${v.total} rescued · first-try triples match gold ${pct(gm.first_try.value, 0)} of the time`
            : "loading…"
        }
        hint="A rescued triple passes both checks, yet most do not match the reference annotations. Passing the checks is not the same as being right: this is the main limit of the method. Gold is also incomplete, so “not in gold” is not proof of a hallucination."
        tone="retry"
      />
    </Card>
  );
}

// ── retry pairs ───────────────────────────────────────────────────────────

function ArmGlossary() {
  return (
    <ul className="mb-5 grid gap-2 text-[13px] text-ink2 md:grid-cols-3">
      {(["targeted", "random", "placebo"] as const).map((arm) => (
        <li key={arm} className="flex gap-2 rounded-md border border-line bg-bg px-3 py-2">
          <span aria-hidden className="mt-1.5 h-2 w-2 shrink-0 rounded-full" style={{ background: ARM_COLOR[arm] }} />
          <span>{ARM_EXPLAIN[arm]}</span>
        </li>
      ))}
    </ul>
  );
}

function domainOf(vals: number[]): [number, number] {
  const lo = Math.min(0, ...vals), hi = Math.max(0, ...vals);
  const pad = (hi - lo) * 0.08 || 1;
  return [lo - pad, hi + pad];
}

function RetrySection({ pairs, split }: { pairs: RetryPair[]; split: string }) {
  const rows = (pick: (p: RetryPair) => { value: number; ci_low: number; ci_high: number }, fmt: (n: number) => string) =>
    pairs.map((p) => {
      const d = pick(p);
      return {
        key: p.key,
        label: <span className="capitalize">{pairTitle(p)}</span>,
        sub: thresholdLabel(p.detect_threshold),
        value: d.value,
        lo: d.ci_low,
        hi: d.ci_high,
        color: ARM_COLOR[p.b.arm],
        tip: (
          <div className="space-y-0.5">
            <div className="font-medium capitalize text-ink">{pairTitle(p)}</div>
            <div className="text-ink2">
              {fmt(d.value)} (95% CI {fmt(d.ci_low)} to {fmt(d.ci_high)})
            </div>
          </div>
        ),
      };
    });
  const callRows = rows((p) => p.calls.difference, (n) => signed(n));
  const tokRows = rows((p) => p.tokens.difference, (n) => signed(Math.round(n / 100) / 10, 1) + "k");
  const legend = [...new Set(pairs.map((p) => p.b.arm))].map((arm) => ({ label: `vs ${arm}`, color: ARM_COLOR[arm] }));

  return (
    <div className="space-y-6">
      {split === "test" && (
        <p className="flex items-center gap-2 text-[13px] text-ink2">
          <Badge tone="retry">held-out</Badge> Test results are shown only as totals. Per-triple gold for test runs stays locked.
        </p>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <div>
          <h3 className="mb-1 text-[14px] font-medium text-ink">Extra model calls: first arm minus second</h3>
          <p className="mb-3 text-[12.5px] text-ink2">Left of zero = the first arm needed fewer calls. Bars are 95% intervals.</p>
          <ChartOrTable
            label="call differences"
            chart={<IntervalPlot rows={callRows} domain={domainOf(callRows.flatMap((r) => [r.lo, r.hi]))} reference={{ value: 0, label: "no difference" }} format={(n) => signed(n)} axisLabel="calls" />}
            table={<PairTable pairs={pairs} pick={(p) => p.calls.difference} fmt={(n) => signed(n)} />}
          />
        </div>
        <div>
          <h3 className="mb-1 text-[14px] font-medium text-ink">Extra tokens: first arm minus second</h3>
          <p className="mb-3 text-[12.5px] text-ink2">Tokens are what a retry costs. Left of zero = cheaper.</p>
          <ChartOrTable
            label="token differences"
            chart={
              <IntervalPlot
                rows={tokRows}
                domain={domainOf(tokRows.flatMap((r) => [r.lo, r.hi]))}
                reference={{ value: 0, label: "no difference" }}
                format={(n) => `${signed(Math.round(n / 1000))}k`}
                axisLabel="tokens"
              />
            }
            table={<PairTable pairs={pairs} pick={(p) => p.tokens.difference} fmt={(n) => signed(n)} />}
          />
        </div>
      </div>
      <Legend items={legend} />

      <div>
        <h3 className="mb-1 flex items-center gap-1.5 text-[14px] font-medium text-ink">Which failed triples got rescued</h3>
        <p className="mb-3 text-[12.5px] text-ink2">
          Every failed triple is tried under both arms. “Only first” counts triples the first arm rescued and the second did not.
        </p>
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-[13px]">
            <thead>
              <tr>
                <th className="th">Comparison</th>
                <th className="th text-right">Both</th>
                <th className="th text-right">Only first</th>
                <th className="th text-right">Only second</th>
                <th className="th text-right">Neither</th>
                <th className="th text-right">Exact test</th>
              </tr>
            </thead>
            <tbody>
              {pairs.map((p) => (
                <tr key={p.key}>
                  <td className="td">
                    <span className="capitalize text-ink">{pairTitle(p)}</span>
                    <span className="ml-2 font-mono text-2xs text-ink3">{thresholdLabel(p.detect_threshold)}</span>
                  </td>
                  <td className="td num text-right font-mono">{p.recovery.both}</td>
                  <td className="td num text-right font-mono text-ink">{p.recovery.a_only}</td>
                  <td className="td num text-right font-mono">{p.recovery.b_only}</td>
                  <td className="td num text-right font-mono text-ink3">{p.recovery.neither}</td>
                  <td className={cx("td num text-right font-mono", p.recovery.p_exact < 0.05 ? "text-ink" : "text-ink3")}>{pval(p.recovery.p_exact)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </div>
  );
}

function PairTable({
  pairs,
  pick,
  fmt,
}: {
  pairs: RetryPair[];
  pick: (p: RetryPair) => { value: number; ci_low: number; ci_high: number };
  fmt: (n: number) => string;
}) {
  return (
    <table className="w-full text-[13px]">
      <thead>
        <tr>
          <th className="th">Comparison</th>
          <th className="th text-right">Difference</th>
          <th className="th text-right">95% CI</th>
        </tr>
      </thead>
      <tbody>
        {pairs.map((p) => {
          const d = pick(p);
          return (
            <tr key={p.key}>
              <td className="td capitalize">
                {pairTitle(p)} <span className="font-mono text-2xs normal-case text-ink3">{thresholdLabel(p.detect_threshold)}</span>
              </td>
              <td className="td num text-right font-mono text-ink">{fmt(d.value)}</td>
              <td className="td num text-right font-mono">
                {fmt(d.ci_low)} to {fmt(d.ci_high)}
              </td>
            </tr>
          );
        })}
      </tbody>
    </table>
  );
}

// ── ablations ─────────────────────────────────────────────────────────────

function AblationTable({ arms, matcher }: { arms: Record<string, AblationArm>; matcher: Matcher }) {
  const ci = (c: { value: number | null; ci_low?: number | null; ci_high?: number | null }) => (
    <>
      <span className="text-ink">{pct(c.value)}</span>
      <span className="ml-1.5 text-2xs text-ink3">
        {pct(c.ci_low, 0)}–{pct(c.ci_high, 0)}
      </span>
    </>
  );
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[680px] text-[13px]">
        <thead>
          <tr>
            <th className="th">Arm</th>
            <th className="th">What is switched on</th>
            <th className="th text-right">Triples kept</th>
            <th className="th text-right">Precision</th>
            <th className="th text-right">Recall</th>
            <th className="th text-right">F1</th>
          </tr>
        </thead>
        <tbody>
          {Object.entries(arms).map(([k, a]) => (
            <tr key={k}>
              <td className="td font-mono font-medium text-ink">{k}</td>
              <td className="td text-ink2">{a.note}</td>
              <td className="td num text-right font-mono">{int(a.kept)}</td>
              <td className="td num text-right font-mono">{ci(a[matcher].pair_precision)}</td>
              <td className="td num text-right font-mono">{ci(a[matcher].relation_recall)}</td>
              <td className="td num text-right font-mono">{ci(a[matcher].f1)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function Ablations({ ablations }: { ablations: Overview["ablations"] }) {
  const [idx, setIdx] = useState(String(Math.max(0, ablations.findIndex((a) => a.split === "dev"))));
  const [matcher, setMatcher] = useState<Matcher>("exact");
  const ab = ablations[Number(idx)] ?? ablations[0];
  const f1Rows = useMemo(
    () =>
      Object.entries(ab.arms).map(([k, a]) => ({
        key: k,
        label: <span className="font-mono">{k}</span>,
        sub: a.note,
        value: a[matcher].f1.value,
        lo: a[matcher].f1.ci_low,
        hi: a[matcher].f1.ci_high,
        color: SERIES[0],
      })),
    [ab, matcher],
  );
  return (
    <Card>
      <CardTitle
        title="What each stage adds"
        hint="Ablation: switch the stages on one at a time and score the kept triples against gold. Computed offline from one judged run, so it costs no model calls. Precision = share of kept triples found in gold; recall = share of gold relations found."
        aside={
          <div className="flex flex-wrap items-center gap-2">
            {ablations.length > 1 && (
              <Segmented
                label="Ablation run"
                value={idx}
                onChange={setIdx}
                options={ablations.map((a, i) => ({ value: String(i), label: `${a.split}${a.split === "test" ? " 🔒" : ""}` }))}
              />
            )}
            <Segmented
              label="Gold matcher"
              value={matcher}
              onChange={setMatcher}
              options={[
                { value: "exact", label: "pair" },
                { value: "exact+rel", label: "pair + relation" },
              ]}
            />
          </div>
        }
      />
      <p className="mb-4 text-[12.5px] text-ink2">
        Run <span className="font-mono">{runLabel(ab.run_id)}</span> · {ab.split} · {ab.n_passages} passages ·{" "}
        {matcher === "exact" ? "a triple counts if its subject and object match a gold pair" : "the relation type must match too"}.
      </p>
      <div className="grid gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,1.3fr)]">
        <ChartOrTable
          label="F1 by arm"
          chart={<IntervalPlot rows={f1Rows} domain={[0, Math.min(1, Math.max(0.4, ...f1Rows.map((r) => r.hi ?? 0)) + 0.05)]} format={(n) => pct(n, 0)} axisLabel="F1 against gold" labelWidth={96} />}
          table={<AblationTable arms={ab.arms} matcher={matcher} />}
        />
        <AblationTable arms={ab.arms} matcher={matcher} />
      </div>
    </Card>
  );
}

// ── detector teaser ───────────────────────────────────────────────────────

const FAMILY_LABEL: Record<string, string> = { zeroshot: "Zero-shot NLI", deberta_nli: "DeBERTa, fine-tuned", pubmedbert: "PubMedBERT, fine-tuned" };

function DetectorTeaser({ det }: { det: NonNullable<Overview["detector"]> }) {
  const rows = (["zeroshot", "deberta_nli", "pubmedbert"] as const)
    .filter((f) => det[f])
    .map((f, i) => ({
      key: f,
      label: FAMILY_LABEL[f],
      sub: `threshold ${dec(det[f]!.threshold)}`,
      value: det[f]!.auroc,
      lo: det[f]!.ci[0],
      hi: det[f]!.ci[1],
      color: SERIES[i],
      strong: f === "pubmedbert",
    }));
  return (
    <Card>
      <CardTitle
        title="Hallucination detector"
        hint="Three ways to score whether the evidence sentence supports a triple. Fine-tuning on biomedical text helps, but the best is still far from perfect."
        aside={
          <Link href="/detector/" className="link inline-flex items-center gap-1 text-[13px]">
            Full detector report <ArrowRight size={13} aria-hidden />
          </Link>
        }
      />
      <ChartOrTable
        label="detector AUROC"
        chart={<IntervalPlot rows={rows} domain={[0.3, 0.8]} reference={{ value: 0.5, label: "chance" }} format={(n) => dec(n, 2)} axisLabel="AUROC on dev first-try triples" />}
        table={
          <table className="w-full text-[13px]">
            <thead>
              <tr>
                <th className="th">Detector</th>
                <th className="th text-right">AUROC</th>
                <th className="th text-right">95% CI</th>
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={r.key}>
                  <td className="td">{r.label}</td>
                  <td className="td num text-right font-mono text-ink">{dec(r.value)}</td>
                  <td className="td num text-right font-mono">
                    {dec(r.lo)}–{dec(r.hi)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        }
      />
    </Card>
  );
}

function Caveats() {
  const items = [
    ["Passing is not the same as true.", "Most rescued triples pass both checks yet do not match gold. The checks catch broken rules and unsupported wording; they cannot catch a fluent, well-typed claim the text never makes."],
    ["Gold is incomplete.", "BioRED annotates a fixed set of relation types. A correct triple outside that set counts as “not in gold”."],
    ["The detector is a filter, not an oracle.", "Its AUROC is modest. A high threshold rejects many true triples too, as the playground shows."],
    ["Test results stay sealed.", "Held-out test runs appear only as totals. Their per-triple gold is never sent to this dashboard, so nothing here can be tuned against it."],
  ];
  return (
    <Card>
      <CardTitle title={<span className="flex items-center gap-2"><TriangleAlert size={15} className="text-retry" aria-hidden /> Read these numbers with care</span>} />
      <ul className="grid gap-4 md:grid-cols-2">
        {items.map(([h, t]) => (
          <li key={h} className="text-[13px] leading-relaxed text-ink2">
            <span className="font-medium text-ink">{h}</span> {t}
          </li>
        ))}
      </ul>
    </Card>
  );
}
