import type { RetryPair, RunSummary } from "@/lib/api";
import { SERIES } from "@/components/charts";

/** Fixed colour per retry arm, used on every chart that shows arms. */
export const ARM_COLOR: Record<string, string> = { targeted: SERIES[0], random: SERIES[1], placebo: SERIES[2] };

export const ARM_EXPLAIN: Record<string, string> = {
  targeted: "Targeted: the retry prompt says why the triple failed (the broken rule, in plain words) and how to fix it.",
  random: "Random: no feedback at all. The original extraction request is simply re-sent with a fresh seed and some randomness.",
  placebo: "Placebo: the retry prompt says the triple was rejected, but not why. It separates 'something is wrong' from 'this is what is wrong'.",
};

export function thresholdLabel(t: number | null | undefined): string {
  if (t == null) return "detector off";
  return t === 0 ? "detector off" : `detector ≥ ${t}`;
}

export function pairTitle(p: RetryPair): string {
  return `${p.a.arm} vs ${p.b.arm}`;
}

export function systemLabel(r: RunSummary): string {
  if (r.k === 0) return "no retry (k=0)";
  if (r.arm) return `${r.arm} retry${r.k != null ? ` · k=${r.k}` : ""}`;
  return r.system ?? "—";
}

export function detectorLabel(r: RunSummary): string {
  if (!r.detect.enabled) return "off";
  const b = r.detect.backend ?? "?";
  return r.detect.threshold != null ? `${b} ≥ ${r.detect.threshold}` : b;
}
