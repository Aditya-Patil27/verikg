/** Formatting helpers. Every number on screen goes through one of these. */

export const dash = "—";

export function pct(v: number | null | undefined, digits = 1): string {
  return v == null || Number.isNaN(v) ? dash : `${(v * 100).toFixed(digits)}%`;
}

export function dec(v: number | null | undefined, digits = 3): string {
  return v == null || Number.isNaN(v) ? dash : v.toFixed(digits);
}

export function int(v: number | null | undefined): string {
  return v == null ? dash : Math.round(v).toLocaleString("en-US");
}

export function signed(v: number | null | undefined, digits = 0): string {
  if (v == null) return dash;
  const s = Math.abs(v).toLocaleString("en-US", { maximumFractionDigits: digits, minimumFractionDigits: digits });
  return v > 0 ? `+${s}` : v < 0 ? `−${s}` : s;
}

export function compact(v: number | null | undefined): string {
  if (v == null) return dash;
  return Intl.NumberFormat("en-US", { notation: "compact", maximumFractionDigits: 1 }).format(v);
}

export function pval(p: number | null | undefined): string {
  if (p == null) return dash;
  if (p < 0.001) return `p = ${p.toExponential(1).replace("e-", "×10⁻").replace(/(\d+)$/, (m) => superscript(m))}`;
  return `p = ${p.toFixed(p < 0.01 ? 4 : 3)}`;
}

function superscript(s: string): string {
  const map: Record<string, string> = { "0": "⁰", "1": "¹", "2": "²", "3": "³", "4": "⁴", "5": "⁵", "6": "⁶", "7": "⁷", "8": "⁸", "9": "⁹" };
  return s.replace(/\d/g, (d) => map[d]);
}

/** run_2026_09_21_46af21 → "Sep 21 · 46af21" */
export function runLabel(id: string): string {
  const m = /^run_(\d{4})_(\d{2})_(\d{2})_([0-9a-f]+)$/.exec(id);
  if (!m) return id;
  const month = new Date(Number(m[1]), Number(m[2]) - 1, 1).toLocaleString("en-US", { month: "short" });
  return `${month} ${Number(m[3])} · ${m[4]}`;
}

export function shortId(id: string, n = 8): string {
  const tail = id.includes(":") ? id.slice(id.lastIndexOf(":") + 1) : id;
  return tail.length > n ? tail.slice(0, n) : tail;
}

/** psg:pubmed:23285048:0 → "PMID 23285048 · ¶0" */
export function passageLabel(id: string): string {
  const m = /^psg:pubmed:(\d+):(\d+)$/.exec(id);
  return m ? `PMID ${m[1]} · ¶${m[2]}` : id;
}

export function dateTime(iso: string | null | undefined): string {
  if (!iso) return dash;
  const d = new Date(iso);
  return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" });
}

export function humanize(code: string): string {
  return code.replace(/[_:]/g, " ").replace(/\s+/g, " ").trim().toLowerCase();
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${int(n)} ${n === 1 ? one : many}`;
}
