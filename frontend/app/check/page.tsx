"use client";

import { ArrowRight, FlaskConical, Info, Sparkles } from "lucide-react";
import Link from "next/link";
import { type FormEvent, type ReactNode, useEffect, useRef, useState } from "react";

import { RepairHint, VerdictRow, stageName } from "@/components/passage";
import { Async, Card, CardTitle, Decision, EmptyState, ErrorState, PageHeader, ReasonChip, Skeleton, cx } from "@/components/ui";
import { ApiError, api, useApi, type CheckResult, type CheckStatus, type Schema } from "@/lib/api";
import { dec } from "@/lib/format";

// Mirrors CheckRequest in src/verikg/api/app.py. Keep in step with the backend.
const LIMITS = { premise: 4000, subject: 200, object: 200, predicate: 60, type: 40 } as const;
const PREDICATE_RE = /^[A-Za-z_ ]+$/;

type Field = "premise" | "subject" | "subject_type" | "predicate" | "object" | "object_type";
type Form = Record<Field, string>;
type Errors = Partial<Record<Field, string>>;

const FIELD_ORDER: Field[] = ["premise", "subject", "subject_type", "predicate", "object", "object_type"];
const EMPTY: Form = { premise: "", subject: "", subject_type: "", predicate: "", object: "", object_type: "" };
const EXAMPLE: Form = {
  premise: "Aspirin is widely used to relieve tension headache in adults.",
  subject: "aspirin",
  subject_type: "Drug",
  predicate: "treats",
  object: "tension headache",
  object_type: "Disease",
};

function validate(f: Form): Errors {
  const e: Errors = {};
  if (!f.premise.trim()) e.premise = "Paste the sentence that should support the triple.";
  else if (f.premise.length > LIMITS.premise) e.premise = `Keep it to ${LIMITS.premise.toLocaleString("en-US")} characters or fewer.`;
  if (!f.subject.trim()) e.subject = "Name the subject.";
  else if (f.subject.length > LIMITS.subject) e.subject = `Keep it to ${LIMITS.subject} characters or fewer.`;
  if (!f.object.trim()) e.object = "Name the object.";
  else if (f.object.length > LIMITS.object) e.object = `Keep it to ${LIMITS.object} characters or fewer.`;
  if (!f.predicate.trim()) e.predicate = "Pick a relation.";
  else if (f.predicate.length > LIMITS.predicate || !PREDICATE_RE.test(f.predicate)) e.predicate = "Relations use letters, spaces and underscores only.";
  if (f.subject_type.length > LIMITS.type) e.subject_type = "Type name is too long.";
  if (f.object_type.length > LIMITS.type) e.object_type = "Type name is too long.";
  return e;
}

/** FastAPI 422 bodies arrive as a JSON string of [{loc, msg}] (see api() in lib/api.ts). */
function fieldErrorsFrom(err: ApiError): Errors | null {
  if (err.status !== 422) return null;
  try {
    const rows = JSON.parse(err.message) as { loc?: (string | number)[]; msg?: string }[];
    if (!Array.isArray(rows)) return null;
    const out: Errors = {};
    for (const r of rows) {
      const key = r.loc?.[r.loc.length - 1];
      if (typeof key === "string" && (FIELD_ORDER as string[]).includes(key)) out[key as Field] ??= r.msg ?? "Invalid value.";
    }
    return Object.keys(out).length ? out : null;
  } catch {
    return null;
  }
}

export default function CheckPage() {
  const schema = useApi<Schema>("/api/schema");
  const status = useApi<CheckStatus>("/api/check/status");
  return (
    <>
      <PageHeader
        eyebrow="Playground"
        title="Try a triple"
        lead={
          <>
            Write a sentence and a fact you think it supports. VeriKG runs the same two checks it uses on the model&apos;s triples: a
            hallucination check on the wording and a schema check on the types. Nothing is saved and no model API is called.
          </>
        }
      />
      <div className="space-y-6">
        <DetectorNotice state={status} />
        <Async
          state={schema}
          skeleton={
            <div aria-busy="true" aria-label="Loading the schema" className="grid gap-6 lg:grid-cols-2">
              <Skeleton className="h-[30rem]" />
              <Skeleton className="h-72" />
            </div>
          }
        >
          {(s) => <Playground schema={s} />}
        </Async>
      </div>
    </>
  );
}

function DetectorNotice({ state }: { state: { data: CheckStatus | null; error: Error | null } }) {
  if (state.error)
    return <p className="text-[13px] text-ink3">Could not read the detector status ({state.error.message}). The check may still work.</p>;
  const s = state.data;
  if (!s || s.detector_available) return null;
  return (
    <div role="status" className="flex items-start gap-3 rounded-md border border-retry/40 bg-retry/5 p-4 text-sm text-ink2">
      <Info size={16} className="mt-0.5 shrink-0 text-retry" aria-hidden />
      <div>
        <div className="font-medium text-ink">The hallucination check is off on this machine</div>
        Only the schema check will run, so a triple can pass here and still be unsupported by the sentence.
        {s.reason && (
          <>
            {" "}
            Why: <span className="font-mono text-[12.5px] text-ink">{s.reason}</span>
          </>
        )}
      </div>
    </div>
  );
}

// ── the form ───────────────────────────────────────────────────────────────

type Outcome =
  | { kind: "idle" }
  | { kind: "pending"; req: Form }
  | { kind: "done"; req: Form; res: CheckResult }
  | { kind: "error"; req: Form; error: Error };

function Playground({ schema }: { schema: Schema }) {
  const [form, setForm] = useState<Form>(EMPTY);
  const [errors, setErrors] = useState<Errors>({});
  const [outcome, setOutcome] = useState<Outcome>({ kind: "idle" });
  const formRef = useRef<HTMLFormElement>(null);
  const resultRef = useRef<HTMLHeadingElement>(null);

  const set = (k: Field) => (v: string) => {
    setForm((f) => ({ ...f, [k]: v }));
    if (errors[k]) setErrors((e) => ({ ...e, [k]: undefined }));
  };

  const focusField = (k: Field) => formRef.current?.querySelector<HTMLElement>(`#f-${k}`)?.focus();

  const submit = async (e?: FormEvent) => {
    e?.preventDefault();
    const found = validate(form);
    setErrors(found);
    const first = FIELD_ORDER.find((k) => found[k]);
    if (first) {
      focusField(first);
      return;
    }
    const req = { ...form };
    setOutcome({ kind: "pending", req });
    try {
      const res = await api<CheckResult>("/api/check", {
        method: "POST",
        body: JSON.stringify({
          premise: req.premise.trim(),
          subject: req.subject.trim(),
          subject_type: req.subject_type || null,
          predicate: req.predicate.trim(),
          object: req.object.trim(),
          object_type: req.object_type || null,
        }),
      });
      setOutcome({ kind: "done", req, res });
    } catch (err) {
      const error = err instanceof Error ? err : new Error(String(err));
      const fields = error instanceof ApiError ? fieldErrorsFrom(error) : null;
      if (fields) {
        setErrors(fields);
        const f = FIELD_ORDER.find((k) => fields[k]);
        if (f) focusField(f);
      }
      setOutcome({ kind: "error", req, error });
    }
  };

  useEffect(() => {
    if (outcome.kind === "done") resultRef.current?.focus();
  }, [outcome]);

  const pending = outcome.kind === "pending";

  return (
    <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
      <Card>
        <CardTitle
          title="Your triple"
          hint="A triple is subject · relation · object. The sentence is the evidence; the checks ask whether it supports the triple and whether the types fit the relation."
          aside={
            <button
              type="button"
              className="btn px-2 py-1 text-[12.5px]"
              onClick={() => {
                setForm(EXAMPLE);
                setErrors({});
              }}
            >
              <Sparkles size={13} aria-hidden /> Fill an example
            </button>
          }
        />
        <form ref={formRef} onSubmit={submit} noValidate className="space-y-5" aria-describedby="form-note">
          <TextField
            id="premise"
            label="Evidence sentence"
            help="The passage text the fact should come from."
            value={form.premise}
            onChange={set("premise")}
            error={errors.premise}
            max={LIMITS.premise}
            multiline
            placeholder="e.g. Aspirin is widely used to relieve tension headache in adults."
          />

          <fieldset className="space-y-3">
            <legend className="mb-2 text-[13px] font-medium text-ink">Subject</legend>
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_11rem]">
              <TextField id="subject" label="Name" value={form.subject} onChange={set("subject")} error={errors.subject} max={LIMITS.subject} placeholder="aspirin" />
              <TypeSelect id="subject_type" label="Type" types={schema.types} value={form.subject_type} onChange={set("subject_type")} error={errors.subject_type} />
            </div>
          </fieldset>

          <PredicateSelect
            schema={schema}
            value={form.predicate}
            onChange={set("predicate")}
            subjectType={form.subject_type}
            objectType={form.object_type}
            error={errors.predicate}
          />

          <fieldset className="space-y-3">
            <legend className="mb-2 text-[13px] font-medium text-ink">Object</legend>
            <div className="grid gap-3 sm:grid-cols-[minmax(0,1fr)_11rem]">
              <TextField id="object" label="Name" value={form.object} onChange={set("object")} error={errors.object} max={LIMITS.object} placeholder="tension headache" />
              <TypeSelect id="object_type" label="Type" types={schema.types} value={form.object_type} onChange={set("object_type")} error={errors.object_type} />
            </div>
          </fieldset>

          <div className="flex flex-wrap items-center gap-3 border-t border-line pt-4">
            <button type="submit" className="btn btn-primary" disabled={pending} aria-busy={pending}>
              <FlaskConical size={14} aria-hidden /> {pending ? "Checking…" : "Check this triple"}
            </button>
            <button
              type="button"
              className="btn"
              disabled={pending}
              onClick={() => {
                setForm(EMPTY);
                setErrors({});
                setOutcome({ kind: "idle" });
                focusField("premise");
              }}
            >
              Clear
            </button>
            <p id="form-note" className="text-[12px] text-ink3">
              Schema rules from <span className="font-mono">{schema.constraints}</span>
            </p>
          </div>
        </form>
      </Card>

      <Card className="lg:sticky lg:top-6">
        <div aria-live="polite">
          <ResultPanel outcome={outcome} headingRef={resultRef} onRetry={() => void submit()} />
        </div>
      </Card>
    </div>
  );
}

function FieldMessage({ id, error, help, count }: { id: string; error?: string; help?: string; count?: ReactNode }) {
  if (!error && !help && !count) return null;
  return (
    <div className="mt-1.5 flex items-start justify-between gap-3 text-[12px]">
      {error ? (
        <span id={`${id}-err`} className="text-reject">
          {error}
        </span>
      ) : (
        <span id={`${id}-help`} className="text-ink3">
          {help}
        </span>
      )}
      {count}
    </div>
  );
}

function describedBy(id: string, error?: string, help?: string) {
  return error ? `f-${id}-err` : help ? `f-${id}-help` : undefined;
}

function TextField({
  id,
  label,
  help,
  value,
  onChange,
  error,
  max,
  multiline,
  placeholder,
}: {
  id: Field;
  label: string;
  help?: string;
  value: string;
  onChange: (v: string) => void;
  error?: string;
  max: number;
  multiline?: boolean;
  placeholder?: string;
}) {
  const fid = `f-${id}`;
  const near = value.length > max * 0.9;
  const common = {
    id: fid,
    name: id,
    value,
    placeholder,
    maxLength: max,
    required: true,
    "aria-required": true,
    "aria-invalid": error ? true : undefined,
    "aria-describedby": describedBy(id, error, help),
    className: cx("input", error && "border-reject focus:border-reject"),
  } as const;
  return (
    <div>
      <label htmlFor={fid} className="mb-1.5 block text-[13px] font-medium text-ink">
        {label}
        <span className="text-reject" aria-hidden>
          {" "}
          *
        </span>
      </label>
      {multiline ? (
        <textarea {...common} rows={5} onChange={(e) => onChange(e.target.value)} className={cx(common.className, "resize-y leading-relaxed")} />
      ) : (
        <input {...common} type="text" autoComplete="off" spellCheck={false} onChange={(e) => onChange(e.target.value)} />
      )}
      <FieldMessage
        id={fid}
        error={error}
        help={help}
        count={
          multiline || near ? (
            <span className={cx("num shrink-0 font-mono", near ? "text-retry" : "text-ink3")}>
              {value.length.toLocaleString("en-US")}/{max.toLocaleString("en-US")}
            </span>
          ) : undefined
        }
      />
    </div>
  );
}

function TypeSelect({
  id,
  label,
  types,
  value,
  onChange,
  error,
}: {
  id: Field;
  label: string;
  types: string[];
  value: string;
  onChange: (v: string) => void;
  error?: string;
}) {
  const fid = `f-${id}`;
  return (
    <div>
      <label htmlFor={fid} className="mb-1.5 block text-[13px] font-medium text-ink">
        {label}
      </label>
      <select
        id={fid}
        name={id}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy(id, error)}
        className={cx("input", error && "border-reject")}
      >
        <option value="">No type (skip type rules)</option>
        {types.map((t) => (
          <option key={t} value={t}>
            {t}
          </option>
        ))}
      </select>
      <FieldMessage id={fid} error={error} />
    </div>
  );
}

function PredicateSelect({
  schema,
  value,
  onChange,
  subjectType,
  objectType,
  error,
}: {
  schema: Schema;
  value: string;
  onChange: (v: string) => void;
  subjectType: string;
  objectType: string;
  error?: string;
}) {
  const fid = "f-predicate";
  const fits = (r: Schema["relations"][number]) =>
    (!subjectType || r.domain.includes(subjectType)) && (!objectType || r.range.includes(objectType));
  const narrowed = Boolean(subjectType || objectType);
  const sorted = [...schema.relations].sort((a, b) => a.predicate.localeCompare(b.predicate));
  const ok = sorted.filter(fits);
  const other = sorted.filter((r) => !fits(r));
  const chosen = schema.relations.find((r) => r.predicate === value);
  const warn =
    chosen && !fits(chosen)
      ? subjectType && !chosen.domain.includes(subjectType)
        ? `“${chosen.predicate}” does not take a ${subjectType} subject, so expect a schema failure.`
        : `“${chosen.predicate}” does not take a ${objectType} object, so expect a schema failure.`
      : null;
  const help = chosen
    ? `Subject: ${chosen.domain.join(", ")}. Object: ${chosen.range.join(", ")}.`
    : narrowed
      ? "Relations that fit the chosen types are listed first."
      : "Pick types to see which relations fit them.";

  const opt = (r: Schema["relations"][number]) => (
    <option key={r.predicate} value={r.predicate}>
      {r.predicate}
    </option>
  );

  return (
    <div>
      <label htmlFor={fid} className="mb-1.5 block text-[13px] font-medium text-ink">
        Relation
        <span className="text-reject" aria-hidden>
          {" "}
          *
        </span>
      </label>
      <select
        id={fid}
        name="predicate"
        value={value}
        required
        aria-required
        onChange={(e) => onChange(e.target.value)}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy("predicate", error, help)}
        className={cx("input font-mono", error && "border-reject")}
      >
        <option value="">Choose a relation…</option>
        {narrowed ? (
          <>
            {ok.length > 0 && <optgroup label="Fits the chosen types">{ok.map(opt)}</optgroup>}
            {other.length > 0 && <optgroup label="Breaks the type rules (to see a failure)">{other.map(opt)}</optgroup>}
          </>
        ) : (
          ok.map(opt)
        )}
      </select>
      <FieldMessage id={fid} error={error} help={help} />
      {warn && !error && <p className="mt-1 text-[12px] text-retry">{warn}</p>}
    </div>
  );
}

// ── the result ─────────────────────────────────────────────────────────────

function ResultPanel({
  outcome,
  headingRef,
  onRetry,
}: {
  outcome: Outcome;
  headingRef: React.RefObject<HTMLHeadingElement | null>;
  onRetry: () => void;
}) {
  if (outcome.kind === "idle")
    return (
      <EmptyState title="No check yet" icon={<FlaskConical size={22} aria-hidden />}>
        Fill in the form and press <span className="font-medium text-ink">Check this triple</span>. The verdict from each check shows up here.
      </EmptyState>
    );
  if (outcome.kind === "pending")
    return (
      <div aria-busy="true" className="space-y-4">
        <p className="text-sm text-ink2">Running the checks… the first call can take a while as the detector loads.</p>
        <Skeleton className="h-8 w-32" />
        <Skeleton className="h-4 w-full" />
        <Skeleton className="h-24" />
      </div>
    );
  if (outcome.kind === "error") {
    const e = outcome.error;
    if (e instanceof ApiError)
      return (
        <div role="alert" className="space-y-2">
          <h2 className="text-[15px] font-semibold text-reject">
            {e.status === 422 ? "The API rejected the input" : `The check failed (HTTP ${e.status})`}
          </h2>
          <p className="text-sm text-ink2">
            {e.status === 422 ? (fieldErrorsFrom(e) ? "See the highlighted fields." : e.message) : e.message}
          </p>
          {e.status !== 422 && (
            <button type="button" className="btn" onClick={onRetry}>
              Try again
            </button>
          )}
        </div>
      );
    return <ErrorState error={e} onRetry={onRetry} />;
  }

  const { req, res } = outcome;
  const failed = res.first_failure;
  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h2 ref={headingRef} tabIndex={-1} className="text-[15px] font-semibold text-ink focus:outline-none">
          Result
        </h2>
        <Decision decision={res.decision} size="lg" />
      </div>

      <div className="rounded-md border border-line bg-bg px-3 py-2.5 text-[13px]">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
          <span className="font-medium text-ink">{req.subject.trim()}</span>
          {req.subject_type && <span className="font-mono text-2xs text-ink3">{req.subject_type}</span>}
          <span className="inline-flex items-center gap-1 rounded border border-line2 bg-panel px-1.5 py-0.5 font-mono text-[12px] text-focus">
            {req.predicate} <ArrowRight size={12} aria-hidden />
          </span>
          <span className="font-medium text-ink">{req.object.trim()}</span>
          {req.object_type && <span className="font-mono text-2xs text-ink3">{req.object_type}</span>}
        </div>
      </div>

      {failed ? (
        <div className="space-y-2">
          <p className="flex flex-wrap items-center gap-2 text-[13px] text-ink2">
            First failure: <span className="font-medium text-ink">{stageName(failed.stage)}</span>
            <ReasonChip code={failed.reason_code} />
          </p>
          <RepairHint code={failed.reason_code} />
        </div>
      ) : (
        <p className="text-[13px] text-ink2">
          Every check that ran passed.
          {!res.detector_available && " The hallucination check did not run, so the wording itself was not judged."}
        </p>
      )}

      <div>
        <h3 className="mb-3 text-[14px] font-medium text-ink">Every verdict</h3>
        {res.verdicts.length ? (
          <ul className="divide-y divide-line">
            {res.verdicts.map((v, i) => (
              <VerdictRow key={`${v.verifier_id}-${i}`} v={v} threshold={res.threshold} />
            ))}
          </ul>
        ) : (
          <p className="text-[13px] text-ink3">No check returned a verdict.</p>
        )}
      </div>

      <dl className="space-y-3 border-t border-line pt-4 text-[13px]">
        <div>
          <dt className="mb-1 text-ink2">What the detector reads as the claim</dt>
          <dd className="rounded-md border border-line bg-bg px-3 py-2 font-mono text-[12.5px] text-ink">{res.hypothesis}</dd>
        </div>
        <div className="flex items-baseline justify-between gap-3">
          <dt className="text-ink2">Detector threshold</dt>
          <dd className="num font-mono text-ink">{dec(res.threshold)}</dd>
        </div>
        {!res.detector_available && res.detector_unavailable_reason && (
          <div className="flex items-baseline justify-between gap-3">
            <dt className="text-ink2">Hallucination check</dt>
            <dd className="text-right font-mono text-[12px] text-retry">off: {res.detector_unavailable_reason}</dd>
          </div>
        )}
      </dl>

      <p className="text-[12px] text-ink3">
        Reason codes link to their entry in the{" "}
        <Link href="/reasons/" className="link">
          reason code reference
        </Link>
        .
      </p>
    </div>
  );
}
