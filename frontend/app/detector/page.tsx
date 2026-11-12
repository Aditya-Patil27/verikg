"use client";

import { Gauge, HardDrive } from "lucide-react";
import { useState } from "react";

import { ChartOrTable, IntervalPlot, Legend, LineChart, SERIES } from "@/components/charts";
import { Async, Badge, Card, CardTitle, EmptyState, PageHeader, Segmented, Stat, cx } from "@/components/ui";
import { useApi, type DetectorFamily, type DetectorReport, type Matcher, type PopulationScore } from "@/lib/api";
import { dash, dec, int, pct, signed } from "@/lib/format";

const FAMILIES: DetectorFamily[] = ["zeroshot", "deberta_nli", "pubmedbert"];

const FAMILY_LABEL: Record<string, string> = {
  zeroshot: "Zero-shot NLI",
  deberta_nli: "DeBERTa, fine-tuned",
  pubmedbert: "PubMedBERT, fine-tuned",
};

const FAMILY_COLOR: Record<string, string> = { zeroshot: SERIES[2], deberta_nli: SERIES[1], pubmedbert: SERIES[0] };

const POPULATION: Record<string, { label: string; text: string }> = {
  b0_attempt0: { label: "First-try triples", text: "Every triple the model wrote on its first try in the no-retry dev run." },
  kept_targeted: { label: "Kept, targeted run", text: "Triples the targeted-retry dev run kept in its graph." },
  recovered: { label: "Rescued by retry", text: "Triples that failed first and then passed after a retry. The hardest group." },
};

const MATCHER_LABEL: Record<Matcher, string> = { exact: "pair", "exact+rel": "pair + relation" };

const famLabel = (f: string) => FAMILY_LABEL[f] ?? f;
const popLabel = (p: string) => POPULATION[p]?.label ?? p;

export default function DetectorPage() {
  const rep = useApi<DetectorReport>("/api/detector");
  return (
    <>
      <PageHeader
        eyebrow="Detector"
        title="How well does the hallucination check work?"
        lead="Before the schema check, a small model reads the quoted evidence sentence and scores whether it supports the triple. Below a threshold, the triple is rejected. This page shows how well three versions of that model separate gold-matching triples from the rest."
      />
      <Async state={rep}>{(r) => <DetectorBody r={r} />}</Async>
    </>
  );
}

function DetectorBody({ r }: { r: DetectorReport }) {
  const t = r.training;
  const hasTraining = !!t && !!(t.labels || t.counts || t.selected || t.zeroshot || (t.runs && t.runs.length));
  return (
    <div className="space-y-6">
      <section aria-label="Detector status" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Card>
          <Stat
            label="Fine-tuned checkpoint"
            value={
              r.checkpoint_present ? (
                <span className="text-accept">On disk</span>
              ) : (
                <span className="text-ink3">Missing</span>
              )
            }
            sub={r.checkpoint_present ? "PubMedBERT weights are present, so live checks can use them" : "Live checks fall back or stay off until the weights are downloaded"}
            hint="Whether data/detector_out/models/pubmedbert/model.safetensors exists on this machine."
          />
        </Card>
        {r.eval && <FamilyStats ev={r.eval} selected={t?.selected} />}
      </section>

      {r.eval ? (
        <>
          <Populations ev={r.eval} />
          <EvalNotes ev={r.eval} />
        </>
      ) : (
        <Card>
          <CardTitle title="Evaluation on dev triples" />
          <EmptyState title="No detector evaluation yet" icon={<Gauge size={22} aria-hidden />}>
            The API found no <code className="font-mono text-ink">runs/detector_eval.json</code>. Score the detectors on the dev runs to fill
            this in.
          </EmptyState>
        </Card>
      )}

      {hasTraining ? (
        <Training t={t!} />
      ) : (
        <Card>
          <CardTitle title="Training" />
          <EmptyState title="No training report" icon={<HardDrive size={22} aria-hidden />}>
            The API found no detector training manifest or report (<code className="font-mono text-ink">data/detector/manifest.json</code>,{" "}
            <code className="font-mono text-ink">data/detector_out/report.json</code>).
          </EmptyState>
        </Card>
      )}
    </div>
  );
}

// ── family headline cards ────────────────────────────────────────────────

type Eval = NonNullable<DetectorReport["eval"]>;
type Training = NonNullable<DetectorReport["training"]>;

function FamilyStats({ ev, selected }: { ev: Eval; selected: Training["selected"] }) {
  return (
    <>
      {FAMILIES.filter((f) => ev.thresholds?.[f] != null || ev.val_llm_auroc?.[f] != null).map((f) => {
        const seed = selected?.[f]?.seed;
        return (
          <Card key={f}>
            <Stat
              label={
                <span className="flex items-center gap-1.5">
                  <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: FAMILY_COLOR[f] }} />
                  {famLabel(f)}
                </span>
              }
              value={dec(ev.val_llm_auroc?.[f], 3)}
              sub={`val AUROC · threshold ${dec(ev.thresholds?.[f], 3)}${seed != null ? ` · seed ${seed}` : ""}`}
              hint="AUROC on the validation set the threshold was picked on (LLM-judged labels). 1.0 is perfect, 0.5 is a coin flip. The threshold is the score a triple needs to pass."
            />
          </Card>
        );
      })}
    </>
  );
}

// ── populations ─────────────────────────────────────────────────────────

function domainFor(vals: number[], floor: number, ceil: number, ref: number): [number, number] {
  const lo = Math.min(ref, ...vals);
  const hi = Math.max(ref, ...vals);
  const pad = (hi - lo) * 0.08 || 0.05;
  return [Math.max(floor, lo - pad), Math.min(ceil, hi + pad)];
}

function Populations({ ev }: { ev: Eval }) {
  const pops = Object.keys(ev.populations ?? {});
  const [pop, setPop] = useState(pops.includes("b0_attempt0") ? "b0_attempt0" : (pops[0] ?? ""));
  const [matcher, setMatcher] = useState<Matcher>("exact");
  const scores = ev.populations?.[pop]?.[matcher] ?? {};
  const fams = FAMILIES.filter((f) => scores[f]);
  const first = fams.length ? scores[fams[0]] : undefined;

  const aurocRows = fams.map((f) => ({
        key: f,
        label: famLabel(f),
        sub: `threshold ${dec(scores[f]!.at_threshold?.threshold)}`,
        value: scores[f]!.auroc,
        lo: scores[f]!.ci?.[0],
        hi: scores[f]!.ci?.[1],
        color: FAMILY_COLOR[f],
        strong: f === "pubmedbert",
      }));
  const gainRows = fams
        .filter((f) => f !== "zeroshot")
        .map((f) => ({
          key: f,
          label: famLabel(f),
          value: scores[f]!.gain_over_zeroshot,
          lo: scores[f]!.gain_ci?.[0],
          hi: scores[f]!.gain_ci?.[1],
          color: FAMILY_COLOR[f],
          strong: f === "pubmedbert",
        }));

  if (pops.length === 0)
    return (
      <Card>
        <CardTitle title="Evaluation on dev triples" />
        <EmptyState title="No populations scored">The evaluation file has no populations.</EmptyState>
      </Card>
    );

  return (
    <Card>
      <CardTitle
        title="Evaluation on dev triples"
        hint="Each detector scores dev triples; a triple is “gold” if it matches a BioRED reference relation. AUROC asks how often a gold triple gets a higher score than a non-gold one. Intervals resample passages."
        aside={
          <div className="flex flex-wrap items-center justify-end gap-2">
            {pops.length > 1 && (
              <Segmented label="Triples scored" value={pop} onChange={setPop} options={pops.map((p) => ({ value: p, label: popLabel(p) }))} />
            )}
            <Segmented
              label="Gold matcher"
              value={matcher}
              onChange={setMatcher}
              options={(["exact", "exact+rel"] as const).map((m) => ({ value: m, label: MATCHER_LABEL[m] }))}
            />
          </div>
        }
      />
      <p className="mb-5 text-[12.5px] text-ink2">
        {POPULATION[pop]?.text ?? `Population ${pop}.`}{" "}
        {first ? (
          <>
            {int(first.n)} triples, {int(first.n_gold)} of them gold ({pct(first.n ? first.n_gold / first.n : null, 0)}).{" "}
          </>
        ) : null}
        {matcher === "exact" ? "Gold means subject and object match a gold pair." : "Gold also needs the relation type to match."}
      </p>

      {fams.length === 0 ? (
        <EmptyState title="No scores for this choice">Try another population or matcher.</EmptyState>
      ) : (
        <>
          <div className="grid gap-6 lg:grid-cols-2">
            <div>
              <h3 className="mb-1 text-[14px] font-medium text-ink">AUROC</h3>
              <p className="mb-3 text-[12.5px] text-ink2">Right of the dashed line = better than guessing.</p>
              <ChartOrTable
                label="AUROC by detector"
                chart={
                  <IntervalPlot
                    rows={aurocRows}
                    domain={domainFor(aurocRows.flatMap((r) => [r.lo ?? r.value, r.hi ?? r.value]), 0, 1, 0.5)}
                    reference={{ value: 0.5, label: "chance" }}
                    format={(n) => dec(n, 2)}
                    axisLabel="AUROC"
                  />
                }
                table={<ScoreTable rows={aurocRows} />}
              />
            </div>
            <div>
              <h3 className="mb-1 text-[14px] font-medium text-ink">Gain over zero-shot</h3>
              <p className="mb-3 text-[12.5px] text-ink2">Fine-tuned AUROC minus zero-shot AUROC on the same triples. Right of zero = fine-tuning helped.</p>
              {gainRows.length === 0 ? (
                <p className="text-sm text-ink2">No fine-tuned detector was scored here.</p>
              ) : (
                <ChartOrTable
                  label="AUROC gain over zero-shot"
                  chart={
                    <IntervalPlot
                      rows={gainRows}
                      domain={domainFor(gainRows.flatMap((r) => [r.lo ?? r.value, r.hi ?? r.value]), -1, 1, 0)}
                      reference={{ value: 0, label: "no gain" }}
                      format={(n) => signed(n, 2)}
                      axisLabel="AUROC gain"
                    />
                  }
                  table={<ScoreTable rows={gainRows} signedFmt />}
                />
              )}
            </div>
          </div>

          <div className="mt-6">
            <h3 className="mb-1 text-[14px] font-medium text-ink">At the chosen threshold</h3>
            <p className="mb-3 text-[12.5px] text-ink2">
              What the filter actually does when switched on. A useful filter raises the gold share among the triples it lets
              through, while rejecting few gold triples.
            </p>
            <AtThresholdTable scores={scores} fams={fams} />
          </div>
        </>
      )}
      <div className="mt-4">
        <Legend items={fams.map((f) => ({ label: famLabel(f), color: FAMILY_COLOR[f] }))} />
      </div>
    </Card>
  );
}

function ScoreTable({
  rows,
  signedFmt,
}: {
  rows: { key: string; label: string; value: number; lo?: number; hi?: number }[];
  signedFmt?: boolean;
}) {
  const f = (n: number | undefined) => (n == null ? dash : signedFmt ? signed(n, 3) : dec(n));
  return (
    <table className="w-full text-[13px]">
      <thead>
        <tr>
          <th className="th" scope="col">Detector</th>
          <th className="th text-right" scope="col">{signedFmt ? "Gain" : "AUROC"}</th>
          <th className="th text-right" scope="col">95% CI</th>
        </tr>
      </thead>
      <tbody>
        {rows.map((r) => (
          <tr key={r.key}>
            <td className="td">{r.label}</td>
            <td className="td num text-right font-mono text-ink">{f(r.value)}</td>
            <td className="td num text-right font-mono">
              {f(r.lo)} to {f(r.hi)}
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function AtThresholdTable({ scores, fams }: { scores: Partial<Record<DetectorFamily, PopulationScore>>; fams: DetectorFamily[] }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[720px] text-[13px]">
        <thead>
          <tr>
            <th className="th" scope="col">Detector</th>
            <th className="th text-right" scope="col">Threshold</th>
            <th className="th text-right" scope="col" title="Triples scoring at or above the threshold">Let through</th>
            <th className="th text-right" scope="col" title="Share of all scored triples that are gold">Gold share, all</th>
            <th className="th text-right" scope="col" title="Share of let-through triples that are gold">Gold share, let through</th>
            <th className="th text-right" scope="col">Non-gold rejected</th>
            <th className="th text-right" scope="col">Gold rejected</th>
          </tr>
        </thead>
        <tbody>
          {fams.map((f) => {
            const s = scores[f]!;
            const t = s.at_threshold;
            if (!t)
              return (
                <tr key={f}>
                  <th scope="row" className="td text-left font-normal">{famLabel(f)}</th>
                  <td className="td text-ink3" colSpan={6}>
                    No threshold result.
                  </td>
                </tr>
              );
            const better = t.gold_rate_pass > t.gold_rate_all;
            return (
              <tr key={f}>
                <th scope="row" className="td text-left font-normal">
                  <span className="inline-flex items-center gap-1.5">
                    <span aria-hidden className="h-2 w-2 rounded-full" style={{ background: FAMILY_COLOR[f] }} />
                    {famLabel(f)}
                  </span>
                </th>
                <td className="td num text-right font-mono">{dec(t.threshold)}</td>
                <td className="td num text-right font-mono text-ink">
                  {int(t.n_pass)} <span className="text-ink3">/ {int(s.n)}</span>
                </td>
                <td className="td num text-right font-mono">{pct(t.gold_rate_all)}</td>
                <td className={cx("td num text-right font-mono", better ? "text-ink" : "text-ink3")}>
                  {pct(t.gold_rate_pass)}
                  <span className="ml-1.5 text-2xs text-ink3">
                    {signed((t.gold_rate_pass - t.gold_rate_all) * 100, 1)} pts
                  </span>
                </td>
                <td className="td num text-right font-mono">{int(t.n_nongold_rejected)}</td>
                <td className="td num text-right font-mono text-reject">{int(t.n_gold_rejected)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
    </div>
  );
}

function EvalNotes({ ev }: { ev: Eval }) {
  const env = Object.entries(ev.env ?? {});
  if (!ev.threshold_rule && !ev.note && env.length === 0) return null;
  return (
    <Card>
      <CardTitle title="How these numbers were made" />
      <dl className="grid gap-x-6 gap-y-3 text-[13px] md:grid-cols-2">
        {ev.threshold_rule && (
          <div>
            <dt className="eyebrow mb-1">Threshold rule</dt>
            <dd className="text-ink2">{ev.threshold_rule}</dd>
          </div>
        )}
        {ev.note && (
          <div>
            <dt className="eyebrow mb-1">Note</dt>
            <dd className="text-ink2">{ev.note}</dd>
          </div>
        )}
        {env.length > 0 && (
          <div className="md:col-span-2">
            <dt className="eyebrow mb-1">Environment</dt>
            <dd className="flex flex-wrap gap-1.5">
              {env.map(([k, v]) => (
                <Badge key={k}>
                  {k} {String(v)}
                </Badge>
              ))}
            </dd>
          </div>
        )}
      </dl>
    </Card>
  );
}

// ── training ─────────────────────────────────────────────────────────────

function Training({ t }: { t: Training }) {
  const labels = t.labels;
  const counts = Object.entries(t.counts ?? {});
  const runs = t.runs ?? [];
  const runFamilies = [...new Set(runs.map((r) => r.family))];
  const zsLlm = t.zeroshot?.val_llm_auroc;

  return (
    <Card>
      <CardTitle
        title="Training"
        hint="The fine-tuned detectors learn from BioRED train passages. Each family is trained with several seeds; the epoch and seed with the best validation AUROC (LLM-judged labels) are kept."
      />
      <div className="grid gap-6 lg:grid-cols-2">
        {labels && (
          <div>
            <h3 className="mb-2 text-[14px] font-medium text-ink">Training labels</h3>
            <dl className="space-y-2 text-[13px]">
              <Row label="Source">{labels.source}</Row>
              <Row label="Labelled by">
                <span className="break-all font-mono">{labels.model}</span>
              </Row>
              <Row label="File">
                <span className="break-all font-mono">{labels.file}</span>
              </Row>
              {labels.by_label && (
                <Row label="By label">
                  <span className="flex flex-wrap gap-1.5">
                    {Object.entries(labels.by_label).map(([k, n]) => (
                      <Badge key={k}>
                        {k} {int(n)}
                      </Badge>
                    ))}
                  </span>
                </Row>
              )}
              {labels.changes && (
                <Row label="Relabelled">
                  <span className="flex flex-wrap gap-1.5">
                    {Object.entries(labels.changes).map(([k, n]) => (
                      <Badge key={k} title="original label → LLM label">
                        {k.replace("->", " → ")} {int(n)}
                      </Badge>
                    ))}
                  </span>
                </Row>
              )}
              {labels.note && (
                <Row label="Note">
                  <span className="text-retry">{labels.note}</span>
                </Row>
              )}
            </dl>
          </div>
        )}
        <div className="space-y-6">
          {counts.length > 0 && (
            <div>
              <h3 className="mb-2 text-[14px] font-medium text-ink">Examples</h3>
              <table className="w-full text-[13px]">
                <thead>
                  <tr>
                    <th className="th" scope="col">Set</th>
                    <th className="th text-right" scope="col">Supported</th>
                    <th className="th text-right" scope="col">Total</th>
                  </tr>
                </thead>
                <tbody>
                  {counts.map(([k, c]) => (
                    <tr key={k}>
                      <th scope="row" className="td text-left font-mono font-normal">{k}</th>
                      <td className="td num text-right font-mono">{int(c.pos)}</td>
                      <td className="td num text-right font-mono text-ink">{int(c.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
          {(t.selected || t.zeroshot) && (
            <div>
              <h3 className="mb-2 text-[14px] font-medium text-ink">Selected models</h3>
              <table className="w-full text-[13px]">
                <thead>
                  <tr>
                    <th className="th" scope="col">Detector</th>
                    <th className="th text-right" scope="col">Seed</th>
                    <th className="th text-right" scope="col">Val AUROC</th>
                  </tr>
                </thead>
                <tbody>
                  {zsLlm != null && (
                    <tr>
                      <th scope="row" className="td text-left font-normal">{famLabel("zeroshot")}</th>
                      <td className="td num text-right font-mono text-ink3">{dash}</td>
                      <td className="td num text-right font-mono text-ink">{dec(zsLlm)}</td>
                    </tr>
                  )}
                  {Object.entries(t.selected ?? {}).map(([f, s]) => (
                    <tr key={f}>
                      <th scope="row" className="td text-left font-normal">{famLabel(f)}</th>
                      <td className="td num text-right font-mono">{s.seed}</td>
                      <td className="td num text-right font-mono text-ink">{dec(s.val_llm_auroc)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      </div>

      {runFamilies.length > 0 && (
        <div className="mt-6">
          <h3 className="mb-1 text-[14px] font-medium text-ink">Validation AUROC by epoch</h3>
          <p className="mb-3 text-[12.5px] text-ink2">
            One line per seed, scored on the LLM-judged validation triples after each epoch.
            {zsLlm != null && " The dashed line is the zero-shot model on the same triples."}
          </p>
          <div className="grid gap-6 lg:grid-cols-2">
            {runFamilies.map((fam) => (
              <Curves key={fam} family={fam} runs={runs.filter((r) => r.family === fam)} selectedSeed={t.selected?.[fam]?.seed} zeroshot={zsLlm} />
            ))}
          </div>
        </div>
      )}
    </Card>
  );
}

function Row({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="grid grid-cols-[110px_minmax(0,1fr)] gap-3">
      <dt className="text-ink3">{label}</dt>
      <dd className="text-ink2">{children}</dd>
    </div>
  );
}

function Curves({
  family,
  runs,
  selectedSeed,
  zeroshot,
}: {
  family: string;
  runs: NonNullable<Training["runs"]>;
  selectedSeed?: number;
  zeroshot?: number;
}) {
  const series = runs
    .map((r, i) => ({
      key: `${family}-${r.seed}`,
      label: `seed ${r.seed}${r.seed === selectedSeed ? " (selected)" : ""}`,
      color: SERIES[i % SERIES.length],
      points: r.epochs.filter((e) => e.val_llm_auroc != null && e.epoch != null).map((e) => ({ x: e.epoch, y: e.val_llm_auroc })),
    }))
    .filter((s) => s.points.length > 0);
  const ys = series.flatMap((s) => s.points.map((p) => p.y)).concat(zeroshot != null ? [zeroshot] : []);
  const lo = Math.max(0, Math.floor((Math.min(...ys) - 0.02) * 20) / 20);
  const hi = Math.min(1, Math.ceil((Math.max(...ys) + 0.02) * 20) / 20);

  return (
    <div>
      <h4 className="mb-2 text-[13px] font-medium text-ink">{famLabel(family)}</h4>
      {series.length === 0 ? (
        <p className="text-sm text-ink2">No per-epoch scores recorded.</p>
      ) : (
        <ChartOrTable
          label={`${famLabel(family)} training curve`}
          chart={
            <>
              <LineChart
                series={series}
                xLabel="epoch"
                yDomain={[lo, hi]}
                format={(n) => dec(n, 2)}
                refLine={zeroshot != null ? { y: zeroshot, label: "zero-shot" } : undefined}
              />
              <div className="mt-2">
                <Legend items={series.map((s) => ({ label: s.label, color: s.color, shape: "line" }))} />
              </div>
            </>
          }
          table={
            <table className="w-full text-[13px]">
              <thead>
                <tr>
                  <th className="th" scope="col">Seed</th>
                  <th className="th text-right" scope="col">Epoch</th>
                  <th className="th text-right" scope="col">Val AUROC (LLM labels)</th>
                  <th className="th text-right" scope="col">Val AUROC (BioRED)</th>
                  <th className="th text-right" scope="col">Time</th>
                </tr>
              </thead>
              <tbody>
                {runs.flatMap((r) =>
                  r.epochs.map((e) => (
                    <tr key={`${r.seed}-${e.epoch}`}>
                      <td className={cx("td num font-mono", r.seed === selectedSeed ? "text-ink" : "")}>{r.seed}</td>
                      <td className="td num text-right font-mono">{e.epoch}</td>
                      <td className="td num text-right font-mono text-ink">{dec(e.val_llm_auroc)}</td>
                      <td className="td num text-right font-mono">{dec(e.val_auroc)}</td>
                      <td className="td num text-right font-mono text-ink3">{e.elapsed_s != null ? `${Math.round(e.elapsed_s)} s` : dash}</td>
                    </tr>
                  )),
                )}
              </tbody>
            </table>
          }
        />
      )}
    </div>
  );
}
