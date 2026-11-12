"use client";

import { useEffect, useState } from "react";

import { api, type Reason } from "@/lib/api";

// The eight reason codes rarely change; fetch them once per page load and share.
let cache: Record<string, Reason> | null = null;
let pending: Promise<Record<string, Reason>> | null = null;

function load(): Promise<Record<string, Reason>> {
  pending ??= api<Reason[]>("/api/reasons")
    .then((rows) => (cache = Object.fromEntries(rows.map((r) => [r.code, r]))))
    .catch(() => {
      pending = null;
      return {};
    });
  return pending;
}

export function useReasons(): Record<string, Reason> | null {
  const [reasons, setReasons] = useState(cache);
  useEffect(() => {
    if (!cache) void load().then(setReasons);
  }, []);
  return reasons;
}

/** What a retry prompt tells the model for each reason (plain-language summary of prompts/retry/*). */
export const REPAIR_HINT: Record<string, string> = {
  NO_SPAN_SUPPORT: "Re-read the cited sentence and only state what it actually says.",
  SPAN_UNRESOLVABLE: "Quote the evidence exactly as it appears in the passage.",
  ENTITY_TYPE_INVALID: "Pick an entity type from the allowed list.",
  RELATION_UNKNOWN: "Use one of the schema's relation names.",
  DOMAIN_VIOLATION: "The subject's type can't take this relation; fix the subject or the relation.",
  RANGE_VIOLATION: "The object's type can't take this relation; fix the object or the relation.",
  CARDINALITY_VIOLATION: "This relation allows only one value here; keep the supported one.",
  MALFORMED: "Return valid JSON in the required shape.",
};
