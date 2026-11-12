"use client";

import type { RunSummary } from "@/lib/api";
import { runLabel } from "@/lib/format";
import { systemLabel } from "@/lib/runs";

/** A native select of runs: keyboard and screen-reader friendly for free. */
export function RunPicker({
  runs,
  value,
  onChange,
  label,
  filter,
}: {
  runs: RunSummary[];
  value: string | null;
  onChange: (id: string) => void;
  label: string;
  filter?: (r: RunSummary) => boolean;
}) {
  const shown = filter ? runs.filter(filter) : runs;
  return (
    <label className="flex min-w-0 flex-col gap-1">
      <span className="eyebrow">{label}</span>
      <select className="input pr-8 font-mono text-[13px]" value={value ?? ""} onChange={(e) => onChange(e.target.value)}>
        {!value && <option value="">Choose a run…</option>}
        {shown.map((r) => (
          <option key={r.run_id} value={r.run_id}>
            {runLabel(r.run_id)} · {r.split ?? "?"}
            {r.held_out ? " 🔒" : ""} · {systemLabel(r)}
            {r.complete ? "" : " (incomplete)"}
          </option>
        ))}
      </select>
    </label>
  );
}
