"use client";

import { Link2 } from "lucide-react";
import { useEffect, useState } from "react";

import { RepairHint } from "@/components/passage";
import { Async, Badge, Card, EmptyState, PageHeader, Segmented, cx } from "@/components/ui";
import { useApi, type Reason } from "@/lib/api";

/** Who emits each code. Mirrors REASON_EMITTER in src/verikg/common/reasons.py. */
const EMITTER: Record<string, { name: string; explain: string }> = {
  detect: {
    name: "Hallucination check",
    explain: "The detector reads the cited evidence and asks whether it supports the triple.",
  },
  verify: {
    name: "Schema check",
    explain: "The verifier checks the triple against the ontology rules: known relation, allowed types, cardinality.",
  },
  extract: {
    name: "Extraction",
    explain: "The output parser rejects model output it cannot read as a triple.",
  },
};
const EMITTER_ORDER = ["detect", "verify", "extract"];

function emitterRank(e: string) {
  const i = EMITTER_ORDER.indexOf(e);
  return i === -1 ? EMITTER_ORDER.length : i;
}

export default function ReasonsPage() {
  const reasons = useApi<Reason[]>("/api/reasons");
  return (
    <>
      <PageHeader
        eyebrow="Reference"
        title="Reason codes"
        lead="When a check rejects a triple, it names one of these eight reasons. A targeted retry sends that reason back to the model with a matching repair instruction."
      />
      <Async state={reasons}>{(rows) => <ReasonList rows={rows} />}</Async>
    </>
  );
}

function ReasonList({ rows }: { rows: Reason[] }) {
  const [filter, setFilter] = useState("all");
  const [target, setTarget] = useState<string | null>(null);

  // The list renders after a fetch, so the browser's own jump to #CODE has
  // already missed. Read the hash once the rows are here, and on later changes.
  useEffect(() => {
    const go = () => {
      const code = decodeURIComponent(window.location.hash.slice(1));
      if (!code || !rows.some((r) => r.code === code)) return;
      setFilter("all");
      setTarget(code);
      requestAnimationFrame(() => document.getElementById(code)?.scrollIntoView({ block: "start" }));
    };
    go();
    window.addEventListener("hashchange", go);
    return () => window.removeEventListener("hashchange", go);
  }, [rows]);

  if (!rows.length)
    return (
      <Card>
        <EmptyState title="No reason codes">The API returned an empty taxonomy.</EmptyState>
      </Card>
    );

  const emitters = [...new Set(rows.map((r) => r.emitter))].sort((a, b) => emitterRank(a) - emitterRank(b) || a.localeCompare(b));
  const groups = emitters
    .filter((e) => filter === "all" || filter === e)
    .map((e) => ({ emitter: e, rows: rows.filter((r) => r.emitter === e) }));

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <nav aria-label="Reason codes" className="flex flex-wrap gap-1.5">
          {rows.map((r) => (
            <a
              key={r.code}
              href={`#${r.code}`}
              className="rounded border border-line2 bg-panel2 px-1.5 py-0.5 font-mono text-2xs font-medium text-ink2 hover:border-ink3 hover:text-ink"
            >
              {r.code}
            </a>
          ))}
        </nav>
        {emitters.length > 1 && (
          <Segmented
            label="Filter by the check that emits the code"
            value={filter}
            onChange={setFilter}
            options={[{ value: "all", label: "all" }, ...emitters.map((e) => ({ value: e, label: e }))]}
          />
        )}
      </div>

      {groups.map((g) => {
        const meta = EMITTER[g.emitter];
        return (
          <section key={g.emitter} aria-labelledby={`emitter-${g.emitter}`}>
            <div className="mb-3">
              <h2 id={`emitter-${g.emitter}`} className="flex flex-wrap items-baseline gap-2 text-[15px] font-semibold text-ink">
                {meta?.name ?? g.emitter}
                <span className="font-mono text-2xs font-normal text-ink3">emitter: {g.emitter}</span>
              </h2>
              {meta && <p className="mt-1 text-[13px] text-ink2">{meta.explain}</p>}
            </div>
            <div className="grid gap-4 md:grid-cols-2">
              {g.rows.map((r) => (
                <ReasonCard key={r.code} r={r} active={target === r.code} />
              ))}
            </div>
          </section>
        );
      })}

      <p className="text-[12.5px] text-ink3">
        “Retry worth” is the starting hypothesis for how often a targeted retry fixes each reason. It is a design assumption the
        experiments measure, not a result.
      </p>
    </div>
  );
}

function ReasonCard({ r, active }: { r: Reason; active: boolean }) {
  return (
    <article
      id={r.code}
      tabIndex={-1}
      aria-labelledby={`${r.code}-title`}
      className={cx("card scroll-mt-20 space-y-3 p-5 transition-colors focus:outline-none", active && "border-focus ring-1 ring-focus/50")}
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 id={`${r.code}-title`} className="font-mono text-[14px] font-semibold text-ink">
          {r.code}
        </h3>
        <div className="flex items-center gap-2">
          <Badge title="Expected value of a targeted retry (hypothesis)">
            retry worth: {r.retry_worthiness}
          </Badge>
          <a href={`#${r.code}`} className="rounded text-ink3 hover:text-ink2" aria-label={`Link to ${r.code}`}>
            <Link2 size={14} aria-hidden />
          </a>
        </div>
      </div>
      <p className="text-[14px] leading-relaxed text-ink2">{r.meaning || <span className="text-ink3">No description documented.</span>}</p>
      <RepairHint code={r.code} />
    </article>
  );
}
