"use client";

import { useCallback, useEffect, useState } from "react";

/** Same-origin by default: `verikg serve` hosts both the UI and /api. */
export const API_BASE = process.env.NEXT_PUBLIC_API_BASE ?? "";

// ── shapes returned by src/verikg/api ────────────────────────────────────

export type CI = { value: number | null; ci_low?: number | null; ci_high?: number | null; matched?: number; total?: number };
export type MatcherScores = { pair_precision: CI; relation_recall: CI; f1: CI };
export type Matcher = "exact" | "exact+rel";

export type RunSummary = {
  run_id: string;
  config_hash: string;
  created_at: string | null;
  split: string | null;
  held_out: boolean;
  complete: boolean;
  system: string | null;
  arm: string | null;
  k: number | null;
  model_id: string | null;
  provider: string | null;
  prompt: string | null;
  research_grade: boolean | null;
  detect: { enabled: boolean; backend: string | null; threshold: number | null; model_id: string | null };
  verify: { enabled: boolean; backend: string | null; constraints: string | null };
  counts: {
    passages: number | null;
    attempt0: number | null;
    failed_attempt0: number | null;
    recovered: number | null;
    final_accepted: number | null;
  };
  tokens: { input: number | null; output: number | null; retry_extra: number | null };
  eval: ({ exact?: MatcherScores; "exact+rel"?: MatcherScores; scored_set?: string } & Record<string, unknown>) | null;
  has_review: boolean;
  has_ablations: boolean;
};

export type ReasonStats = { attempts: number; recoveries: number; chains: number; chains_recovered: number };

export type AblationArm = {
  note: string;
  detector?: boolean;
  verifier?: boolean;
  kept: number;
  exact: MatcherScores;
  "exact+rel": MatcherScores;
};

export type RunDetail = {
  summary: RunSummary;
  config: Record<string, unknown> | null;
  results: Record<string, unknown> | null;
  per_reason: Record<string, ReasonStats> | null;
  terminations: Record<string, number> | null;
  eval: { matchers?: Record<string, MatcherScores>; scored_set?: string } | null;
  vsh: {
    note?: string;
    n_recovered?: number;
    n_first_try_accepted?: number;
    vsh_rate?: Record<string, CI>;
    gold_match?: Record<string, { recovered: CI; first_try: CI; gap: CI }>;
  } | null;
  ablations: { note?: string; arms: Record<string, AblationArm> } | null;
};

export type GoldCounts = { relations: number; found: number } | null;

export type PassageRow = {
  passage_id: string;
  preview: string;
  n_candidates: number;
  n_attempt0: number;
  n_kept: number;
  n_failed_roots: number;
  n_recovered: number;
  n_rejections: number;
  gold: GoldCounts;
};

export type PassageList = { run: RunSummary; gold_available: boolean; passages: PassageRow[] };

export type Term = { surface: string; uri: string | null; type: string | null };

export type Verdict = {
  stage: "detect" | "verify" | string;
  verifier_id: string;
  decision: "pass" | "fail" | "abstain" | string;
  score: number | null;
  reason_code: string | null;
  detail: string | null;
};

export type Candidate = {
  cand_id: string;
  attempt_index: number;
  subject: Term;
  predicate: Term;
  object: Term;
  span_start: number;
  span_end: number;
  span_text: string;
  span_match_score: number | null;
  retry_of: string | null;
  triggering_reason: string | null;
  prompt_id: string;
  kept: boolean;
  verdicts: Verdict[];
  gold: { exact: boolean; "exact+rel": boolean } | null;
};

export type ChainStep = {
  attempt_index: number;
  triggering_reason: string | null;
  prompt_id: string;
  temperature: number | null;
  cached: boolean;
  input_tokens: number | null;
  output_tokens: number | null;
  outcome: string;
  cand_id: string | null;
  decision: string | null;
  reason_code: string | null;
  anchored: boolean;
  format_repair: boolean;
};

export type Chain = {
  chain_id: string;
  root_cand_id: string | null;
  root_reason: string;
  termination: string;
  disposition: string;
  accepted_cand_id: string | null;
  arm: string;
  budget: number;
  steps: ChainStep[];
};

export type GoldRelation = {
  relation_type: string;
  novelty: string | null;
  entity1: { type: string; mentions: string[] };
  entity2: { type: string; mentions: string[] };
  self_relation: boolean;
  found: boolean;
  found_by_any_attempt: boolean;
};

export type PassageDetail = {
  run: RunSummary;
  passage: { passage_id: string; doc_id: string; text: string };
  scored_set: string | null;
  candidates: Candidate[];
  chains: Chain[];
  gold: { available: boolean; why_not: string | null; relations: GoldRelation[] };
};

export type GraphNode = { id: string; label: string; type: string | null; degree: number; n_passages: number };
export type GraphEdge = {
  id: string;
  source: string;
  target: string;
  predicate: string;
  passage_id: string;
  span_text: string;
  attempt_index: number;
  triggering_reason: string | null;
  gold: { exact: boolean; "exact+rel": boolean } | null;
};
export type GraphData = { run: RunSummary; scored_set: string | null; gold_available: boolean; nodes: GraphNode[]; edges: GraphEdge[] };

export type Diff = { value: number; ci_low: number; ci_high: number };
export type ArmTotals = {
  n_roots: number;
  n_recovered_roots: number;
  n_accepted_chains: number;
  calls: number;
  api_calls: number;
  input_tokens: number;
  output_tokens: number;
  tokens: number;
};
export type RetryPair = {
  key: string;
  a: { run: string; arm: string };
  b: { run: string; arm: string };
  detect_threshold: number;
  totals: { a: ArmTotals; b: ArmTotals };
  tokens: { difference: Diff };
  calls: {
    difference: Diff;
    sign_test: { n_plus: number; n_minus: number; n_ties: number; p_two_sided: number };
    per_root_difference_counts: Record<string, number>;
  };
  recovery: { both: number; a_only: number; b_only: number; neither: number; p_exact: number };
};

export type DetectorFamily = "zeroshot" | "deberta_nli" | "pubmedbert";

export type Overview = {
  counts: { runs: number; complete: number; evaluated: number; by_split: Record<string, number> };
  retry: Record<string, { arms: { run_id: string; arm: string; detect_threshold: number; totals: ArmTotals }[]; pairs: RetryPair[] }>;
  ablations: { run_id: string; split: string; arm: string; detect_threshold: number; n_passages: number; arms: Record<string, AblationArm> }[];
  detector: Partial<Record<DetectorFamily, { auroc: number; ci: [number, number]; threshold: number }>> | null;
};

export type AtThreshold = {
  threshold: number;
  n_pass: number;
  n_gold_pass: number;
  n_nongold_rejected: number;
  n_gold_rejected: number;
  gold_rate_all: number;
  gold_rate_pass: number;
};
export type PopulationScore = {
  n: number;
  n_gold: number;
  auroc: number;
  ci: [number, number];
  gain_over_zeroshot: number;
  gain_ci: [number, number];
  at_threshold: AtThreshold;
};
export type DetectorReport = {
  eval: {
    thresholds: Record<DetectorFamily, number>;
    val_llm_auroc: Record<DetectorFamily, number>;
    populations: Record<string, Record<Matcher, Partial<Record<DetectorFamily, PopulationScore>>>>;
    threshold_rule?: string;
    env?: Record<string, string>;
    note?: string;
  } | null;
  training: {
    labels?: { source: string; file: string; model: string; changes: Record<string, number>; by_label: Record<string, number>; note?: string };
    counts?: Record<string, { pos: number; total: number }>;
    selected?: Record<string, { seed: number; val_llm_auroc: number }>;
    zeroshot?: Record<string, number>;
    runs?: { family: string; seed: number; epochs: { epoch: number; val_auroc: number; val_llm_auroc: number; elapsed_s: number }[] }[];
  } | null;
  checkpoint_present: boolean;
};

export type Reason = { code: string; meaning: string; emitter: string; retry_worthiness: string };

export type Schema = { constraints: string; types: string[]; relations: { predicate: string; domain: string[]; range: string[] }[] };

export type CheckStatus = { detector_available: boolean; reason: string | null; threshold: number | null };
export type CheckResult = {
  hypothesis: string;
  threshold: number | null;
  detector_available: boolean;
  detector_unavailable_reason: string | null;
  verdicts: Verdict[];
  decision: "pass" | "fail";
  first_failure: Verdict | null;
};

export type Compare = {
  a: RunSummary;
  b: RunSummary;
  comparable: boolean;
  config_diff: { key: string; a: unknown; b: unknown }[];
  per_reason: { reason: string; a: ReasonStats | null; b: ReasonStats | null }[];
  paired: RetryPair | null;
};

// ── fetching ─────────────────────────────────────────────────────────────

export class ApiError extends Error {
  constructor(
    public status: number,
    message: string,
  ) {
    super(message);
  }
}

export async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API_BASE}${path}`, {
    ...init,
    headers: { Accept: "application/json", ...(init?.body ? { "Content-Type": "application/json" } : {}), ...init?.headers },
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      detail = typeof body.detail === "string" ? body.detail : JSON.stringify(body.detail ?? body);
    } catch {
      /* not JSON */
    }
    throw new ApiError(res.status, detail || `HTTP ${res.status}`);
  }
  return (await res.json()) as T;
}

/** A read with loading / error state. `path === null` waits (e.g. for a query param). */
export function useApi<T>(path: string | null) {
  const [state, setState] = useState<{ data: T | null; error: ApiError | Error | null; loading: boolean }>({
    data: null,
    error: null,
    loading: path !== null,
  });
  const [nonce, setNonce] = useState(0);

  useEffect(() => {
    if (path === null) return;
    let live = true;
    setState((s) => ({ data: s.data, error: null, loading: true }));
    api<T>(path)
      .then((data) => live && setState({ data, error: null, loading: false }))
      .catch((error: Error) => live && setState({ data: null, error, loading: false }));
    return () => {
      live = false;
    };
  }, [path, nonce]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  return { ...state, reload };
}

export const enc = encodeURIComponent;
