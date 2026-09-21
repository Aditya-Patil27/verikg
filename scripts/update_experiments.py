"""update_experiments.py — sync EXPERIMENTS.md from runs/*/results.json.

Scans the runs/ directory, extracts results and evaluation metrics, preserves
any hand-written notes in the table, and updates EXPERIMENTS.md between
the generation markers (ADR-015, Guide §12.5).
"""

from __future__ import annotations

import argparse
import json
import re
from datetime import datetime
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
RUNS_DIR = ROOT_DIR / "runs"
EXPERIMENTS_FILE = ROOT_DIR / "EXPERIMENTS.md"

MARKER_BEGIN = "<!-- BEGIN GENERATED -->"
MARKER_END = "<!-- END GENERATED -->"

TABLE_HEADER = (
    "| run_id | date | config_hash | system | split | matcher | P | R | halluc. | k | cost | notes |\n"
    "|---|---|---|---|---|---|---|---|---|---|---|---|\n"
)


def parse_existing_notes(content: str) -> dict[tuple[str, str], str]:
    """Extract existing (run_id, matcher) -> notes mapping from EXPERIMENTS.md."""
    notes: dict[tuple[str, str], str] = {}
    pattern = re.compile(
        r"^\|\s*([a-zA-Z0-9_-]+)\s*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|\s*([^|]*)\s*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|[^|]*\|\s*([^|]*)\s*\|$"
    )
    for line in content.splitlines():
        match = pattern.match(line.strip())
        if match:
            run_id = match.group(1).strip()
            matcher = match.group(2).strip()
            note = match.group(3).strip()
            if run_id and run_id != "run_id" and not run_id.startswith("---"):
                notes[(run_id, matcher)] = note
    return notes


def format_pct(val: float | None) -> str:
    if val is None:
        return "—"
    return f"{val * 100:.1f}%"


def format_cost(cost_obj: dict[str, Any] | None) -> str:
    if not cost_obj:
        return "—"
    if cost_obj.get("shadow_usd") is not None:
        return f"${cost_obj['shadow_usd']:.4f}"
    inp = cost_obj.get("input_tokens", 0)
    out = cost_obj.get("output_tokens", 0)
    if inp or out:
        return f"{inp / 1000:.1f}k/{out / 1000:.1f}k tok"
    return "—"


def build_rows(existing_notes: dict[tuple[str, str], str]) -> list[str]:
    rows: list[str] = []
    if not RUNS_DIR.exists():
        return rows

    run_dirs = sorted([p for p in RUNS_DIR.iterdir() if p.is_dir() and not p.name.startswith(".")])

    for run_dir in run_dirs:
        results_file = run_dir / "results.json"
        if not results_file.exists():
            continue

        with open(results_file, encoding="utf-8") as f:
            results = json.load(f)

        config_file = run_dir / "config.json"
        split = "—"
        if config_file.exists():
            with open(config_file, encoding="utf-8") as f:
                cfg = json.load(f)
                split = cfg.get("config", {}).get("run", {}).get("split", "—")

        run_id = results.get("run_id", run_dir.name)
        # Extract date from run_id format run_YYYY_MM_DD_...
        date_match = re.search(r"run_(\d{4})_(\d{2})_(\d{2})", run_id)
        if date_match:
            date_str = f"{date_match.group(1)}-{date_match.group(2)}-{date_match.group(3)}"
        else:
            date_str = datetime.fromtimestamp(results_file.stat().st_mtime).strftime("%Y-%m-%d")

        config_hash = results.get("config_hash", "—")
        system = results.get("system", "—")
        k_consumed = results.get("k_consumed", 0 if system == "B0" else "—")
        cost_str = format_cost(results.get("cost"))
        unresolved_rate = results.get("unresolved_span_rate")
        halluc_str = format_pct(unresolved_rate) if unresolved_rate is not None else "—"

        eval_file = run_dir / "eval_pair_match.json"
        if eval_file.exists():
            with open(eval_file, encoding="utf-8") as f:
                eval_data = json.load(f)
            matchers = eval_data.get("matchers", {})
            for m_name in ("exact", "relaxed", "contains", "exact+rel", "contains+rel"):
                if m_name in matchers:
                    m_data = matchers[m_name]
                    p_val = m_data.get("pair_precision", {}).get("value")
                    r_val = m_data.get("relation_recall", {}).get("value")
                    p_str = format_pct(p_val)
                    r_str = format_pct(r_val)
                    note = existing_notes.get(
                        (run_id, m_name),
                        existing_notes.get((run_id, ""), ""),
                    )
                    cols = [
                        run_id,
                        date_str,
                        f"`{config_hash}`",
                        system,
                        split,
                        m_name,
                        p_str,
                        r_str,
                        halluc_str,
                        str(k_consumed),
                        cost_str,
                        note,
                    ]
                    rows.append(f"| {' | '.join(cols)} |")
        else:
            note = existing_notes.get((run_id, "—"), existing_notes.get((run_id, ""), ""))
            cols = [
                run_id,
                date_str,
                f"`{config_hash}`",
                system,
                split,
                "—",
                "—",
                "—",
                halluc_str,
                str(k_consumed),
                cost_str,
                note,
            ]
            rows.append(f"| {' | '.join(cols)} |")

    return rows


def update_experiments_file(check_only: bool = False) -> bool:
    if not EXPERIMENTS_FILE.exists():
        raise FileNotFoundError(f"Missing {EXPERIMENTS_FILE}")

    content = EXPERIMENTS_FILE.read_text(encoding="utf-8")
    existing_notes = parse_existing_notes(content)
    rows = build_rows(existing_notes)

    table_body = "| _(no runs yet)_ | | | | | | | | | | | |\n" if not rows else "\n".join(rows) + "\n"
    new_section = f"{MARKER_BEGIN}\n\n{TABLE_HEADER}{table_body}\n{MARKER_END}"

    pattern = re.compile(
        rf"{re.escape(MARKER_BEGIN)}.*?{re.escape(MARKER_END)}",
        re.DOTALL,
    )
    if not pattern.search(content):
        raise ValueError(f"Could not find markers {MARKER_BEGIN}...{MARKER_END} in {EXPERIMENTS_FILE}")

    updated_content = pattern.sub(new_section, content)

    if check_only:
        return updated_content == content

    if updated_content != content:
        EXPERIMENTS_FILE.write_text(updated_content, encoding="utf-8")
        print(f"Updated {EXPERIMENTS_FILE} with {len(rows)} run record(s).")
    else:
        print(f"{EXPERIMENTS_FILE} is already up to date.")
    return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Update EXPERIMENTS.md from runs/")
    parser.add_argument("--check", action="store_true", help="Check if EXPERIMENTS.md is up to date")
    args = parser.parse_args()

    if args.check:
        is_clean = update_experiments_file(check_only=True)
        if not is_clean:
            print("EXPERIMENTS.md is out of date. Run `python scripts/update_experiments.py`.")
            raise SystemExit(1)
        print("EXPERIMENTS.md is up to date.")
    else:
        update_experiments_file(check_only=False)


if __name__ == "__main__":
    main()
