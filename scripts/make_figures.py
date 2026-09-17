"""make_figures.py — generate paper figures from runs/*/results.json.

Generates standalone, publication-quality SVG vector charts under paper/figures/
with zero extra dependencies (ADR-015, Guide §11.3).
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

ROOT_DIR = Path(__file__).resolve().parents[1]
RUNS_DIR = ROOT_DIR / "runs"
FIGURES_DIR = ROOT_DIR / "paper" / "figures"


def load_runs() -> list[dict[str, Any]]:
    runs: list[dict[str, Any]] = []
    if not RUNS_DIR.exists():
        return runs

    for run_dir in sorted(RUNS_DIR.iterdir()):
        if not run_dir.is_dir() or run_dir.name.startswith("."):
            continue
        results_file = run_dir / "results.json"
        if not results_file.exists():
            continue
        with open(results_file, encoding="utf-8") as f:
            data = json.load(f)

        eval_file = run_dir / "eval_pair_match.json"
        if eval_file.exists():
            with open(eval_file, encoding="utf-8") as f:
                data["eval"] = json.load(f)

        config_file = run_dir / "config.json"
        if config_file.exists():
            with open(config_file, encoding="utf-8") as f:
                data["created_at"] = json.load(f).get("created_at", "")

        runs.append(data)
    return runs


def newest(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Most recent run by wall-clock time.

    Directory order is not time order: run ids end in random hex, so sorting by
    name picks an arbitrary run within a day. Figure 5 used to select the last
    name alphabetically, which silently pinned the paper to a stub-LLM run.
    """
    return max(runs, key=lambda r: (r.get("created_at", ""), r.get("run_id", "")))


def render_fig2_precision_recall(runs: list[dict[str, Any]], out_path: Path) -> None:
    """Figure 2: Precision and Recall across matchers for evaluated runs."""
    eval_runs = [r for r in runs if "eval" in r]
    if not eval_runs:
        return

    # This figure is captioned "Baseline", so it must come from a baseline system.
    # The newest retry run is usually the newest evaluated run, and its accepted
    # set is filtered by the judges -- a different quantity entirely.
    baselines = [r for r in eval_runs if str(r.get("system", "")).startswith("B")]
    target = newest(baselines or eval_runs)
    matchers = target["eval"].get("matchers", {})

    width, height = 600, 360
    margin_left, margin_bottom = 80, 60
    chart_w, chart_h = width - margin_left - 40, height - margin_bottom - 40

    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
        f'  <text x="{width / 2}" y="30" font-size="16" font-weight="bold" '
        f'text-anchor="middle" fill="#111827">'
        f"Figure 2: Precision &amp; Recall by Matcher ({target['system']} Baseline)</text>\n"
        f'  <line x1="{margin_left}" y1="{height - margin_bottom}" '
        f'x2="{width - 40}" y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
        f'  <line x1="{margin_left}" y1="50" x2="{margin_left}" '
        f'y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
    ]

    # Y-axis ticks (0% to 60%)
    for pct in [0, 10, 20, 30, 40, 50, 60]:
        y = (height - margin_bottom) - (pct / 60) * chart_h
        svg_parts.append(
            f'  <text x="{margin_left - 10}" y="{y + 4}" font-size="12" '
            f'text-anchor="end" fill="#4b5563">{pct}%</text>\n'
            f'  <line x1="{margin_left}" y1="{y}" x2="{width - 40}" y2="{y}" '
            f'stroke="#e5e7eb" stroke-dasharray="3,3" />\n'
        )

    # Bars for each matcher
    m_names = ["exact", "relaxed", "contains"]
    group_width = chart_w / len(m_names)
    bar_width = 30

    for i, m_name in enumerate(m_names):
        m_data = matchers.get(m_name, {})
        p = m_data.get("pair_precision", {}).get("value", 0.0) * 100
        r = m_data.get("relation_recall", {}).get("value", 0.0) * 100

        center_x = margin_left + i * group_width + group_width / 2

        # P bar (blue)
        p_h = (p / 60) * chart_h
        p_x = center_x - bar_width - 2
        p_y = (height - margin_bottom) - p_h
        svg_parts.append(
            f'  <rect x="{p_x}" y="{p_y}" width="{bar_width}" height="{p_h}" fill="#2563eb" rx="2" />\n'
            f'  <text x="{p_x + bar_width / 2}" y="{p_y - 5}" font-size="11" font-weight="600" '
            f'text-anchor="middle" fill="#1e40af">{p:.1f}%</text>\n'
        )

        # R bar (emerald)
        r_h = (r / 60) * chart_h
        r_x = center_x + 2
        r_y = (height - margin_bottom) - r_h
        svg_parts.append(
            f'  <rect x="{r_x}" y="{r_y}" width="{bar_width}" height="{r_h}" fill="#059669" rx="2" />\n'
            f'  <text x="{r_x + bar_width / 2}" y="{r_y - 5}" font-size="11" font-weight="600" '
            f'text-anchor="middle" fill="#065f46">{r:.1f}%</text>\n'
        )

        svg_parts.append(
            f'  <text x="{center_x}" y="{height - margin_bottom + 20}" font-size="13" '
            f'font-weight="500" text-anchor="middle" fill="#374151">{m_name}</text>\n'
        )

    # Legend
    legend_y = height - 15
    svg_parts.append(
        f'  <rect x="{width / 2 - 90}" y="{legend_y - 10}" width="12" height="12" fill="#2563eb" rx="2" />\n'
        f'  <text x="{width / 2 - 72}" y="{legend_y}" font-size="12" fill="#374151">Precision</text>\n'
        f'  <rect x="{width / 2 + 20}" y="{legend_y - 10}" width="12" height="12" fill="#059669" rx="2" />\n'
        f'  <text x="{width / 2 + 38}" y="{legend_y}" font-size="12" fill="#374151">Recall</text>\n'
        f"</svg>\n"
    )

    out_path.write_text("".join(svg_parts), encoding="utf-8")
    print(f"Generated {out_path} from {target['run_id']}")


def render_fig5_failure_reasons(runs: list[dict[str, Any]], out_path: Path) -> None:
    """Figure 5: Failure-reason distribution from retry runs."""
    retry_runs = [r for r in runs if "per_reason" in r]
    if not retry_runs:
        return

    # A failure-reason figure is only meaningful from a run where retries fired
    # for content reasons. Runs whose every retry was a format repair (a stub LLM
    # emitting unparseable text) describe the parser, not the loop.
    with_content = [r for r in retry_runs if r.get("n_content_retries", 0) > 0]
    target = newest(with_content or retry_runs)
    per_reason = target["per_reason"]

    width, height = 640, 360
    margin_left, margin_bottom = 160, 40
    chart_w = width - margin_left - 40
    chart_h = height - margin_bottom - 50

    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
        f'  <text x="{width / 2}" y="30" font-size="16" font-weight="bold" text-anchor="middle" '
        f'fill="#111827">Figure 5: Failure-Reason Distribution ({target["system"]})</text>\n'
        f'  <line x1="{margin_left}" y1="{height - margin_bottom}" '
        f'x2="{width - 40}" y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
        f'  <line x1="{margin_left}" y1="50" x2="{margin_left}" '
        f'y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
    ]

    reasons = list(per_reason.keys())
    counts = [per_reason[r].get("attempts", 0) for r in reasons]
    max_count = max(counts) if counts and max(counts) > 0 else 1

    bar_h = chart_h / len(reasons) - 6

    for i, (reason, count) in enumerate(zip(reasons, counts, strict=False)):
        y = 55 + i * (bar_h + 6)
        b_w = (count / max_count) * chart_w if max_count else 0

        svg_parts.append(
            f'  <text x="{margin_left - 10}" y="{y + bar_h / 2 + 4}" font-size="11" '
            f'text-anchor="end" fill="#374151">{reason}</text>\n'
            f'  <rect x="{margin_left}" y="{y}" width="{b_w}" height="{bar_h}" fill="#f59e0b" rx="2" />\n'
            f'  <text x="{margin_left + b_w + 6}" y="{y + bar_h / 2 + 4}" font-size="11" '
            f'font-weight="600" fill="#92400e">{count}</text>\n'
        )

    svg_parts.append("</svg>\n")
    out_path.write_text("".join(svg_parts), encoding="utf-8")
    print(f"Generated {out_path} from {target['run_id']}")


def main() -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    runs = load_runs()
    if not runs:
        print("No completed runs found under runs/.")
        return

    render_fig2_precision_recall(runs, FIGURES_DIR / "fig2_precision_recall.svg")
    render_fig5_failure_reasons(runs, FIGURES_DIR / "fig5_failure_reasons.svg")


if __name__ == "__main__":
    main()
