"use client";

import { ArrowRight, CircleCheck, CircleDashed, CircleX, CornerDownRight, Database, RotateCcw, Wrench } from "lucide-react";
import { Fragment, type ReactNode } from "react";

import { ScoreMeter } from "@/components/charts";
import { FamilyGlyph } from "@/components/Graph";
import { Badge, Hint, ReasonChip, cx } from "@/components/ui";
import type { Candidate, Chain, ChainStep, Term, Verdict } from "@/lib/api";
import { humanize, int } from "@/lib/format";
import { REPAIR_HINT } from "@/lib/reasons";

// ── passage text with evidence spans ───────────────────────────────────────

type Mark = { start: number; end: number; ids: string[]; kept: boolean };

/** Splits the passage at every span edge so overlapping evidence still renders as flat text. */
function segments(text: string, cands: Candidate[]) {
  const cuts = new Set<number>([0, text.length]);
  const valid = cands.filter((c) => c.span_start >= 0 && c.span_end > c.span_start && c.span_end <= text.length);
  for (const c of valid) {
    cuts.add(c.span_start);
    cuts.add(c.span_end);
  }
  const points = [...cuts].sort((a, b) => a - b);
  const out: Mark[] = [];
  for (let i = 0; i < points.length - 1; i++) {
    const [start, end] = [points[i], points[i + 1]];
    const over = valid.filter((c) => c.span_start <= start && c.span_end >= end);
    out.push({ start, end, ids: over.map((c) => c.cand_id), kept: over.some((c) => c.kept) });
  }
  return out;
}

export function PassageText({
  text,
  candidates,
  active,
  onPick,
}: {
  text: string;
  candidates: Candidate[];
  active: string | null;
  onPick: (candId: string) => void;
}) {
  const segs = segments(text, candidates);
  return (
    <p className="whitespace-pre-wrap text-[15px] leading-[1.85] text-ink2">
      {segs.map((s) => {
        const chunk = text.slice(s.start, s.end);
        if (!s.ids.length) return <Fragment key={s.start}>{chunk}</Fragment>;
        const isActive = active != null && s.ids.includes(active);
        return (
          <mark
            key={s.start}
            onClick={() => onPick(s.ids.includes(active ?? "") ? active! : s.ids[0])}
            title={`${s.ids.length} triple${s.ids.length > 1 ? "s" : ""} cite this text. Click to inspect.`}
            className={cx(
              "cursor-pointer rounded-sm px-0.5 text-ink transition-colors",
              s.kept ? "decoration-accept" : "decoration-reject",
              "underline decoration-2 underline-offset-4",
              isActive ? "bg-focus/25" : "bg-panel2 hover:bg-focus/15",
            )}
          >
            {chunk}
          </mark>
        );
      })}
    </p>
  );
}

// ── a triple, written as a sentence ────────────────────────────────────────

function TermView({ term }: { term: Term }) {
  return (
    <span className="inline-flex min-w-0 flex-col">
      <span className="flex items-center gap-1.5 font-medium text-ink">
        <FamilyGlyph type={term.type} />
        <span className="break-words">{term.surface}</span>
      </span>
      <span className="pl-[18px] font-mono text-2xs text-ink3">{term.type ?? "no type"}</span>
    </span>
  );
}

export function TripleLine({ c, compact = false }: { c: Candidate; compact?: boolean }) {
  return (
    <div className={cx("flex flex-wrap items-start gap-x-2.5 gap-y-1", compact ? "text-[13px]" : "text-[15px]")}>
      <TermView term={c.subject} />
      <span className="mt-0.5 inline-flex items-center gap-1 rounded border border-line2 bg-bg px-1.5 py-0.5 font-mono text-[12px] text-focus">
        {c.predicate.surface}
        <ArrowRight size={12} aria-hidden />
      </span>
      <TermView term={c.object} />
    </div>
  );
}

// ── verdicts ──────────────────────────────────────────────────────────────

const STAGE: Record<string, { name: string; explain: string }> = {
  detect: {
    name: "Hallucination check",
    explain: "A fine-tuned language model reads the evidence sentence and scores how strongly it supports the triple. Below the threshold, the triple is rejected as unsupported.",
  },
  verify: {
    name: "Schema check",
    explain: "SHACL rules check the triple against the ontology: is the relation known, and are the subject and object the right kinds of thing for it?",
  },
};

export function stageName(stage: string) {
  return STAGE[stage]?.name ?? humanize(stage);
}

function DecisionIcon({ decision }: { decision: string }) {
  if (decision === "pass") return <CircleCheck size={16} className="text-accept" aria-label="Pass" />;
  if (decision === "fail") return <CircleX size={16} className="text-reject" aria-label="Fail" />;
  return <CircleDashed size={16} className="text-ink3" aria-label={decision} />;
}

export function VerdictRow({ v, threshold }: { v: Verdict; threshold: number | null }) {
  const st = STAGE[v.stage];
  return (
    <li className="flex gap-3 py-3 first:pt-0 last:pb-0">
      <div className="pt-0.5">
        <DecisionIcon decision={v.decision} />
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="text-[14px] font-medium text-ink">{stageName(v.stage)}</span>
          {st && <Hint>{st.explain}</Hint>}
          <span className={cx("font-mono text-[12px]", v.decision === "pass" ? "text-accept" : v.decision === "fail" ? "text-reject" : "text-ink3")}>
            {v.decision}
          </span>
          {v.reason_code && <ReasonChip code={v.reason_code} />}
        </div>
        {v.stage === "detect" && v.score != null && <ScoreMeter score={v.score} threshold={threshold} />}
        {v.detail && <p className="text-[13px] leading-relaxed text-ink2">{v.detail}</p>}
        <div className="truncate font-mono text-2xs text-ink3" title={v.verifier_id}>
          {v.verifier_id}
        </div>
      </div>
    </li>
  );
}

export function RepairHint({ code }: { code: string | null }) {
  if (!code || !REPAIR_HINT[code]) return null;
  return (
    <div className="flex items-start gap-2 rounded-md border border-line bg-bg px-3 py-2 text-[13px] text-ink2">
      <Wrench size={14} className="mt-0.5 shrink-0 text-retry" aria-hidden />
      <span>
        <span className="font-medium text-ink">What the retry asks for: </span>
        {REPAIR_HINT[code]}
      </span>
    </div>
  );
}

// ── retry chain timeline ───────────────────────────────────────────────────

const TERMINATION: Record<string, { label: string; tone: "accept" | "reject" | "neutral"; explain: string }> = {
  accepted: { label: "Recovered", tone: "accept", explain: "A retry produced a triple that passed every check." },
  repaired: { label: "Repaired", tone: "accept", explain: "A format repair fixed the output without a content retry." },
  budget_exhausted: { label: "Gave up: budget used", tone: "reject", explain: "Every allowed retry was used and none passed." },
  global_budget_exhausted: { label: "Gave up: run budget", tone: "reject", explain: "The run-wide retry budget ran out." },
  no_change: { label: "Gave up: no change", tone: "reject", explain: "The model returned the same triple again, so retrying further was pointless." },
  oscillation: { label: "Gave up: going in circles", tone: "reject", explain: "The model flipped back to a triple it had already tried." },
  declined: { label: "Model declined", tone: "neutral", explain: "The model said the passage does not support any fixed version of the triple." },
  duplicate_request: { label: "Merged", tone: "neutral", explain: "Another chain already asked for the same fix, so this one was not sent twice." },
  not_retried: { label: "Not retried", tone: "neutral", explain: "This failure reason is not worth retrying." },
};

export function terminationInfo(t: string) {
  return TERMINATION[t] ?? { label: humanize(t), tone: "neutral" as const, explain: "" };
}

function StepDot({ step }: { step: ChainStep }) {
  const ok = step.decision === "pass";
  const bad = step.decision === "fail";
  return (
    <span
      className={cx(
        "relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 bg-panel font-mono text-[11px] font-semibold",
        ok ? "border-accept text-accept" : bad ? "border-reject text-reject" : "border-line2 text-ink3",
      )}
    >
      {step.attempt_index}
    </span>
  );
}

export function ChainTimeline({
  chain,
  candidates,
  onPick,
}: {
  chain: Chain;
  candidates: Map<string, Candidate>;
  onPick?: (candId: string) => void;
}) {
  const t = terminationInfo(chain.termination);
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <RotateCcw size={14} className="text-retry" aria-hidden />
        <span className="text-[14px] font-medium text-ink">Retry chain</span>
        <Badge tone={t.tone === "accept" ? "accept" : t.tone === "reject" ? "reject" : "neutral"} title={t.explain}>
          {t.tone === "accept" ? <CircleCheck size={11} aria-hidden /> : t.tone === "reject" ? <CircleX size={11} aria-hidden /> : null}
          {t.label}
        </Badge>
        <span className="font-mono text-2xs text-ink3">
          {chain.arm} arm · budget {chain.budget}
        </span>
        {t.explain && <Hint>{t.explain}</Hint>}
      </div>

      <ol className="relative space-y-3 before:absolute before:bottom-3 before:left-[13px] before:top-3 before:w-0.5 before:bg-line">
        <li className="flex items-start gap-3">
          <span className="relative z-10 flex h-7 w-7 shrink-0 items-center justify-center rounded-full border-2 border-reject bg-panel font-mono text-[11px] font-semibold text-reject">
            0
          </span>
          <div className="min-w-0 pt-1 text-[13px] text-ink2">
            First try failed with <ReasonChip code={chain.root_reason} />
          </div>
        </li>
        {chain.steps.map((s, i) => {
          const cand = s.cand_id ? candidates.get(s.cand_id) : undefined;
          return (
            <li key={i} className="flex items-start gap-3">
              <StepDot step={s} />
              <div className="min-w-0 flex-1 space-y-1.5 pt-1">
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px]">
                  <span className="text-ink">
                    Retry #{s.attempt_index}
                    {s.triggering_reason && (
                      <>
                        {" "}
                        for <ReasonChip code={s.triggering_reason} />
                      </>
                    )}
                  </span>
                  <span className="text-ink3">→</span>
                  <span className={cx(s.decision === "pass" ? "text-accept" : s.decision === "fail" ? "text-reject" : "text-ink2")}>
                    {s.decision === "pass" ? "passed" : s.decision === "fail" ? "failed" : humanize(s.outcome)}
                  </span>
                  {s.reason_code && <ReasonChip code={s.reason_code} />}
                </div>
                {cand && (
                  <button
                    type="button"
                    onClick={() => onPick?.(cand.cand_id)}
                    className="flex w-full items-start gap-1.5 rounded-md border border-line bg-bg px-2.5 py-2 text-left hover:border-line2"
                  >
                    <CornerDownRight size={13} className="mt-0.5 shrink-0 text-ink3" aria-hidden />
                    <TripleLine c={cand} compact />
                  </button>
                )}
                <div className="flex flex-wrap gap-x-3 gap-y-0.5 font-mono text-2xs text-ink3">
                  <span title={s.prompt_id}>prompt {s.prompt_id.split("#")[0]}</span>
                  {s.temperature != null && <span>temp {s.temperature}</span>}
                  {s.input_tokens != null && (
                    <span>
                      {int(s.input_tokens)} in / {int(s.output_tokens)} out tokens
                    </span>
                  )}
                  {s.cached && (
                    <span className="inline-flex items-center gap-1">
                      <Database size={10} aria-hidden /> from cache
                    </span>
                  )}
                  {s.anchored && <span>anchored</span>}
                  {s.format_repair && <span>format repair</span>}
                </div>
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}

export function KV({ k, v }: { k: ReactNode; v: ReactNode }) {
  return (
    <div className="flex items-baseline justify-between gap-3 border-t border-line py-1.5 text-[13px] first:border-t-0">
      <span className="text-ink2">{k}</span>
      <span className="num text-right font-mono text-ink">{v}</span>
    </div>
  );
}
