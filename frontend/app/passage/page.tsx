"use client";

import { ArrowLeft, CircleCheck, CircleX, FileText, Network, Quote } from "lucide-react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useMemo, useRef, useState } from "react";

import { ChainTimeline, KV, PassageText, RepairHint, TripleLine, VerdictRow, terminationInfo } from "@/components/passage";
import { FamilyGlyph } from "@/components/Graph";
import { Async, Badge, Card, CardTitle, EmptyState, LockNotice, PageHeader, PageSkeleton, ReasonChip, SplitBadge, Stat, cx } from "@/components/ui";
import { enc, useApi, type Candidate, type Chain, type GoldRelation, type PassageDetail } from "@/lib/api";
import { dec, int, passageLabel, runLabel } from "@/lib/format";
import { detectorLabel, systemLabel } from "@/lib/runs";

export default function PassagePage() {
  // useSearchParams needs a Suspense boundary under static export
  return (
    <Suspense fallback={<PageSkeleton />}>
      <PassageRoute />
    </Suspense>
  );
}

function PassageRoute() {
  const params = useSearchParams();
  const run = params.get("run");
  const id = params.get("id");
  const state = useApi<PassageDetail>(run && id ? `/api/runs/${enc(run)}/passages/${enc(id)}` : null);

  if (!run || !id) {
    return (
      <>
        <PageHeader eyebrow="Passage" title="No passage chosen" />
        <Card>
          <EmptyState title="Pick a passage from a run" icon={<FileText size={22} aria-hidden />}>
            This page needs a run and a passage in the address, like <code className="font-mono text-ink">/passage/?run=…&amp;id=…</code>.
            Open a run from the{" "}
            <Link href="/runs/" className="link">
              runs list
            </Link>{" "}
            and choose a passage there.
          </EmptyState>
        </Card>
      </>
    );
  }

  return (
    <>
      <PageHeader
        eyebrow={
          <Link href={`/run/?id=${enc(run)}`} className="inline-flex items-center gap-1 hover:text-ink">
            <ArrowLeft size={12} aria-hidden /> Run {runLabel(run)}
          </Link>
        }
        title={passageLabel(id)}
        lead="The abstract with every triple the model pulled out of it. Underlined text is the evidence a triple cites: green if the triple was kept, red if every version of it was rejected."
        actions={
          <Link href={`/graph/?run=${enc(run)}&passage=${enc(id)}`} className="btn">
            <Network size={14} aria-hidden /> This passage as a graph
          </Link>
        }
      />
      <Async state={state}>{(d) => <PassageBody d={d} runId={run} />}</Async>
    </>
  );
}

// ── helpers ────────────────────────────────────────────────────────────────

type GoldFlag = Candidate["gold"];

function GoldBadge({ gold, available }: { gold: GoldFlag; available: boolean }) {
  if (!available) return null;
  if (!gold) return <Badge title="This triple was not scored against gold">not scored</Badge>;
  if (gold["exact+rel"])
    return (
      <Badge tone="accept" title="Subject, object and relation type all match a gold relation">
        in gold
      </Badge>
    );
  if (gold.exact)
    return (
      <Badge tone="info" title="Subject and object match a gold pair, but the relation type differs">
        gold pair, other relation
      </Badge>
    );
  return (
    <Badge title="No gold relation matches this subject and object. Gold is incomplete, so this is not proof of a hallucination.">
      not in gold
    </Badge>
  );
}

function KeptBadge({ kept }: { kept: boolean }) {
  return kept ? (
    <Badge tone="accept">
      <CircleCheck size={11} aria-hidden /> kept
    </Badge>
  ) : (
    <Badge tone="reject">
      <CircleX size={11} aria-hidden /> rejected
    </Badge>
  );
}

function attemptLabel(i: number) {
  return i === 0 ? "first try" : `retry #${i}`;
}

function firstFailure(c: Candidate) {
  return c.verdicts.find((v) => v.decision === "fail") ?? null;
}

function chainOf(chains: Chain[], candId: string) {
  return chains.find((ch) => ch.root_cand_id === candId || ch.steps.some((s) => s.cand_id === candId)) ?? null;
}

// ── body ───────────────────────────────────────────────────────────────────

function PassageBody({ d, runId }: { d: PassageDetail; runId: string }) {
  const byId = useMemo(() => new Map(d.candidates.map((c) => [c.cand_id, c])), [d.candidates]);
  const [active, setActive] = useState<string | null>(d.candidates[0]?.cand_id ?? null);
  const detailRef = useRef<HTMLDivElement>(null);
  const cand = active ? byId.get(active) ?? null : null;
  const goldOn = d.gold.available;

  const pick = (id: string, scroll = false) => {
    setActive(id);
    if (scroll) detailRef.current?.scrollIntoView({ behavior: "smooth", block: "start" });
  };

  const n0 = d.candidates.filter((c) => c.attempt_index === 0).length;
  const kept = d.candidates.filter((c) => c.kept).length;
  const recovered = d.chains.filter((ch) => ch.accepted_cand_id).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center gap-2 text-[13px] text-ink2">
        <SplitBadge split={d.run.split} heldOut={d.run.held_out} />
        <Badge>{systemLabel(d.run)}</Badge>
        <Badge title="Hallucination check">detector {detectorLabel(d.run)}</Badge>
        <span className="font-mono text-2xs text-ink3">doc {d.passage.doc_id}</span>
      </div>

      <section aria-label="Passage numbers" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <Stat label="Triples on first try" value={int(n0)} sub={`${int(d.candidates.length)} including retries`} />
        </Card>
        <Card>
          <Stat label="Failed first try" value={int(d.chains.length)} sub="each one starts a retry chain" tone="reject" />
        </Card>
        <Card>
          <Stat label="Rescued by a retry" value={int(recovered)} sub={`of ${int(d.chains.length)} failed`} tone="accept" />
        </Card>
        <Card>
          <Stat
            label="Kept in the graph"
            value={int(kept)}
            sub={d.scored_set === "all" ? "no retry chains, so every triple counts" : "first-try passes plus rescued retries"}
          />
        </Card>
      </section>

      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1.15fr)_minmax(0,1fr)]">
        <Card>
          <CardTitle
            title="Passage"
            hint="Click any underlined text to inspect the triple that cites it. Where spans overlap, clicking cycles to the first triple that covers that text."
          />
          {d.passage.text ? (
            <PassageText text={d.passage.text} candidates={d.candidates} active={active} onPick={(id) => pick(id)} />
          ) : (
            <p className="text-sm text-ink3">The passage text is missing from the corpus file.</p>
          )}
          <ul className="mt-4 flex flex-wrap gap-x-4 gap-y-1 text-[12px] text-ink2" aria-label="Highlight legend">
            <li className="flex items-center gap-1.5">
              <span aria-hidden className="inline-block h-0.5 w-5 bg-accept" /> cited by a kept triple
            </li>
            <li className="flex items-center gap-1.5">
              <span aria-hidden className="inline-block h-0.5 w-5 bg-reject" /> cited only by rejected triples
            </li>
          </ul>
        </Card>

        <div ref={detailRef} className="scroll-mt-6 lg:sticky lg:top-6">
          {cand ? (
            <CandidateDetail c={cand} chains={d.chains} byId={byId} goldOn={goldOn} threshold={d.run.detect.threshold} onPick={pick} />
          ) : (
            <Card>
              <EmptyState title="No triples for this passage">The model did not extract anything from this abstract in this run.</EmptyState>
            </Card>
          )}
        </div>
      </div>

      {d.candidates.length > 0 && <CandidateList cands={d.candidates} active={active} goldOn={goldOn} onPick={(id) => pick(id, true)} />}

      {d.chains.length > 0 && <Chains chains={d.chains} byId={byId} onPick={(id) => pick(id, true)} />}

      <GoldPanel d={d} runId={runId} />
    </div>
  );
}

// ── selected triple ────────────────────────────────────────────────────────

function CandidateDetail({
  c,
  chains,
  byId,
  goldOn,
  threshold,
  onPick,
}: {
  c: Candidate;
  chains: Chain[];
  byId: Map<string, Candidate>;
  goldOn: boolean;
  threshold: number | null;
  onPick: (id: string) => void;
}) {
  const fail = firstFailure(c);
  const chain = chainOf(chains, c.cand_id);
  const parent = c.retry_of ? byId.get(c.retry_of) : undefined;
  return (
    <Card>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <span className="eyebrow">Selected triple</span>
        <KeptBadge kept={c.kept} />
        <Badge>{attemptLabel(c.attempt_index)}</Badge>
        <GoldBadge gold={c.gold} available={goldOn} />
      </div>
      <TripleLine c={c} />

      {c.span_text && (
        <blockquote className="mt-4 flex gap-2 rounded-md border border-line bg-bg px-3 py-2 text-[13px] leading-relaxed text-ink2">
          <Quote size={13} className="mt-1 shrink-0 text-ink3" aria-hidden />
          <span>{c.span_text}</span>
        </blockquote>
      )}

      <div className="mt-4">
        <KV k="Evidence position" v={c.span_start >= 0 ? `${c.span_start}–${c.span_end}` : "not found in text"} />
        <KV k="Quote match score" v={dec(c.span_match_score, 2)} />
        {c.triggering_reason && <KV k="Retried because of" v={<ReasonChip code={c.triggering_reason} />} />}
        {parent && (
          <KV
            k="Retry of"
            v={
              <button type="button" className="link" onClick={() => onPick(parent.cand_id)}>
                {parent.predicate.surface} ({attemptLabel(parent.attempt_index)})
              </button>
            }
          />
        )}
        <KV k="Prompt" v={<span title={c.prompt_id}>{c.prompt_id || "—"}</span>} />
      </div>

      <h3 className="mb-3 mt-5 text-[14px] font-medium text-ink">Checks</h3>
      {c.verdicts.length ? (
        <ul className="divide-y divide-line">
          {c.verdicts.map((v, i) => (
            <VerdictRow key={`${v.verifier_id}-${i}`} v={v} threshold={threshold} />
          ))}
        </ul>
      ) : (
        <p className="text-[13px] text-ink3">No verdicts were recorded for this triple.</p>
      )}

      {!c.kept && fail && (
        <div className="mt-4">
          <RepairHint code={fail.reason_code} />
        </div>
      )}

      {chain && (
        <p className="mt-4 text-[13px] text-ink2">
          Part of a retry chain that ended as{" "}
          <span className="font-medium text-ink">{terminationInfo(chain.termination).label.toLowerCase()}</span>. See the chain below.
        </p>
      )}
    </Card>
  );
}

// ── every triple ───────────────────────────────────────────────────────────

function CandidateList({
  cands,
  active,
  goldOn,
  onPick,
}: {
  cands: Candidate[];
  active: string | null;
  goldOn: boolean;
  onPick: (id: string) => void;
}) {
  return (
    <Card>
      <CardTitle title={`Every triple (${cands.length})`} hint="In passage order. A retry appears next to the evidence it cites, which may differ from the triple it replaced." />
      <ul className="divide-y divide-line">
        {cands.map((c) => {
          const fail = firstFailure(c);
          const on = c.cand_id === active;
          return (
            <li key={c.cand_id}>
              <button
                type="button"
                onClick={() => onPick(c.cand_id)}
                aria-pressed={on}
                className={cx(
                  "flex w-full flex-col gap-2 rounded-md px-3 py-3 text-left transition-colors sm:flex-row sm:items-start sm:justify-between",
                  on ? "bg-focus/10" : "hover:bg-panel2",
                )}
              >
                <TripleLine c={c} compact />
                <span className="flex shrink-0 flex-wrap items-center gap-1.5 sm:justify-end">
                  <Badge>{attemptLabel(c.attempt_index)}</Badge>
                  <KeptBadge kept={c.kept} />
                  {!c.kept && fail?.reason_code && <ReasonChip code={fail.reason_code} linked={false} />}
                  <GoldBadge gold={c.gold} available={goldOn} />
                </span>
              </button>
            </li>
          );
        })}
      </ul>
    </Card>
  );
}

// ── retry chains ───────────────────────────────────────────────────────────

function Chains({ chains, byId, onPick }: { chains: Chain[]; byId: Map<string, Candidate>; onPick: (id: string) => void }) {
  return (
    <Card>
      <CardTitle
        title={`Retry chains (${chains.length})`}
        hint="Each failed first try goes back to the model with the reason attached, up to the retry budget. Numbered dots are attempts: green passed, red failed."
      />
      <div className="grid gap-6 xl:grid-cols-2">
        {chains.map((ch) => {
          const root = ch.root_cand_id ? byId.get(ch.root_cand_id) : undefined;
          return (
            <div key={ch.chain_id} className="rounded-md border border-line p-4">
              {root && (
                <button
                  type="button"
                  onClick={() => onPick(root.cand_id)}
                  className="mb-4 block w-full rounded-md border border-line bg-bg px-3 py-2 text-left hover:border-line2"
                >
                  <span className="eyebrow mb-1.5 block">Failed first try</span>
                  <TripleLine c={root} compact />
                </button>
              )}
              <ChainTimeline chain={ch} candidates={byId} onPick={onPick} />
            </div>
          );
        })}
      </div>
    </Card>
  );
}

// ── gold relations ─────────────────────────────────────────────────────────

function Mentions({ e }: { e: GoldRelation["entity1"] }) {
  const [first, ...rest] = e.mentions;
  return (
    <span className="inline-flex min-w-0 flex-col">
      <span className="flex items-center gap-1.5 font-medium text-ink">
        <FamilyGlyph type={e.type} />
        <span className="break-words">{first ?? "(no mention)"}</span>
      </span>
      <span className="pl-[18px] font-mono text-2xs text-ink3">
        {e.type}
        {rest.length > 0 && <span title={rest.join(", ")}> · also “{rest.slice(0, 2).join("”, “")}”{rest.length > 2 ? ` +${rest.length - 2}` : ""}</span>}
      </span>
    </span>
  );
}

function GoldPanel({ d, runId }: { d: PassageDetail; runId: string }) {
  const g = d.gold;
  if (!g.available) {
    return (
      <Card>
        <CardTitle title="Reference answers (gold)" />
        {d.run.held_out ? (
          <LockNotice>{g.why_not ?? undefined}</LockNotice>
        ) : (
          <EmptyState title="Gold is not available for this run">{g.why_not ?? "No gold review was computed for this run."}</EmptyState>
        )}
      </Card>
    );
  }
  const countable = g.relations.filter((r) => !r.self_relation);
  const found = countable.filter((r) => r.found).length;
  return (
    <Card>
      <CardTitle
        title="Reference answers (gold)"
        hint="BioRED's human annotations for this abstract. “Found” means a kept triple matches the pair. “Found by some attempt” means a triple matched it at some point, even if that triple was later rejected."
        aside={
          <span className="font-mono text-[12px] text-ink2">
            {found}/{countable.length} found
          </span>
        }
      />
      {g.relations.length === 0 ? (
        <EmptyState title="No gold relations for this passage">The annotators recorded no relations in this abstract.</EmptyState>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full min-w-[640px] text-[13px]">
            <thead>
              <tr>
                <th className="th">Entity 1</th>
                <th className="th">Relation</th>
                <th className="th">Entity 2</th>
                <th className="th">Novelty</th>
                <th className="th">Found by run {runLabel(runId)}</th>
              </tr>
            </thead>
            <tbody>
              {g.relations.map((r, i) => (
                <tr key={i} className={r.self_relation ? "opacity-60" : undefined}>
                  <td className="td">
                    <Mentions e={r.entity1} />
                  </td>
                  <td className="td font-mono text-focus">{r.relation_type}</td>
                  <td className="td">
                    <Mentions e={r.entity2} />
                  </td>
                  <td className="td text-ink2">{r.novelty ?? "—"}</td>
                  <td className="td">
                    {r.self_relation ? (
                      <Badge title="Both sides are the same entity; not counted in recall">self relation, not counted</Badge>
                    ) : r.found ? (
                      <Badge tone="accept">
                        <CircleCheck size={11} aria-hidden /> found
                      </Badge>
                    ) : r.found_by_any_attempt ? (
                      <Badge tone="retry" title="Some attempt matched this pair, but that triple was not kept">
                        found, then rejected
                      </Badge>
                    ) : (
                      <Badge tone="reject">
                        <CircleX size={11} aria-hidden /> missed
                      </Badge>
                    )}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </Card>
  );
}
