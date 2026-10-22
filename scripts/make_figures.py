"""make_figures.py — generate paper figures from runs/*/results.json.

Generates standalone, publication-quality SVG vector charts under paper/figures/
with zero extra dependencies (ADR-015, Guide §11.3).

pdflatex cannot read SVG, so each SVG also gets a PDF beside it when svglib is
importable. It is not a project dependency: `make figures` adds it for the one
command with `uv run --with svglib`. Without it the SVGs are still written.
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
                config = json.load(f)
            data["created_at"] = config.get("created_at", "")
            data["split"] = config.get("config", {}).get("run", {}).get("split", "")

        runs.append(data)
    return runs


def newest(runs: list[dict[str, Any]]) -> dict[str, Any]:
    """Most recent run by wall-clock time.

    Directory order is not time order: run ids end in random hex, so sorting by
    name picks an arbitrary run within a day. Figure 5 used to select the last
    name alphabetically, which silently pinned the paper to a stub-LLM run.
    """
    return max(runs, key=lambda r: (r.get("created_at", ""), r.get("run_id", "")))


def dev_only(runs: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Runs on the dev split. The figures report dev; the frozen test split is
    reported in prose, so a newer test run must not silently take a figure over."""
    return [r for r in runs if r.get("split") == "dev"]


def render_fig2_precision_recall(runs: list[dict[str, Any]], out_path: Path) -> None:
    """Figure 2: Precision and Recall across matchers for evaluated runs."""
    eval_runs = [r for r in dev_only(runs) if "eval" in r]
    if not eval_runs:
        return

    # This figure is captioned "Baseline", so it must come from a baseline system.
    # The newest retry run is usually the newest evaluated run, and its accepted
    # set is filtered by the judges -- a different quantity entirely.
    baselines = [r for r in eval_runs if str(r.get("system", "")).startswith("B")]
    target = newest(baselines or eval_runs)
    matchers = target["eval"].get("matchers", {})

    # Sized for one IEEE column (~252pt): at that width 11px text prints at ~8pt.
    width, height = 340, 240
    margin_left, margin_right, margin_bottom, margin_top = 46, 10, 48, 14
    chart_w = width - margin_left - margin_right
    chart_h = height - margin_bottom - margin_top

    values = [
        matchers.get(m, {}).get(key, {}).get("value", 0.0) * 100
        for m in ("exact", "relaxed", "contains")
        for key in ("pair_precision", "relation_recall")
    ]
    # Next 10% above the tallest bar, plus one step of headroom for its label.
    y_top = max(60, (int(max(values)) // 10 + 2) * 10)

    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
        f'  <line x1="{margin_left}" y1="{height - margin_bottom}" '
        f'x2="{width - margin_right}" y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
        f'  <line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" '
        f'y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
    ]

    for pct in range(0, y_top + 1, 10):
        y = (height - margin_bottom) - (pct / y_top) * chart_h
        svg_parts.append(
            f'  <text x="{margin_left - 6}" y="{y + 4}" font-size="11" '
            f'text-anchor="end" fill="#4b5563">{pct}%</text>\n'
            f'  <line x1="{margin_left}" y1="{y}" x2="{width - margin_right}" y2="{y}" '
            f'stroke="#e5e7eb" stroke-dasharray="3,3" />\n'
        )

    # Bars for each matcher
    m_names = ["exact", "relaxed", "contains"]
    group_width = chart_w / len(m_names)
    bar_width = 28

    for i, m_name in enumerate(m_names):
        m_data = matchers.get(m_name, {})
        p = m_data.get("pair_precision", {}).get("value", 0.0) * 100
        r = m_data.get("relation_recall", {}).get("value", 0.0) * 100

        center_x = margin_left + i * group_width + group_width / 2

        # P bar (blue)
        p_h = (p / y_top) * chart_h
        p_x = center_x - bar_width - 2
        p_y = (height - margin_bottom) - p_h
        svg_parts.append(
            f'  <rect x="{p_x}" y="{p_y}" width="{bar_width}" height="{p_h}" fill="#2563eb" rx="2" />\n'
            f'  <text x="{p_x + bar_width / 2}" y="{p_y - 5}" font-size="10" font-weight="600" '
            f'text-anchor="middle" fill="#1e40af">{p:.1f}%</text>\n'
        )

        # R bar (emerald)
        r_h = (r / y_top) * chart_h
        r_x = center_x + 2
        r_y = (height - margin_bottom) - r_h
        svg_parts.append(
            f'  <rect x="{r_x}" y="{r_y}" width="{bar_width}" height="{r_h}" fill="#059669" rx="2" />\n'
            f'  <text x="{r_x + bar_width / 2}" y="{r_y - 5}" font-size="10" font-weight="600" '
            f'text-anchor="middle" fill="#065f46">{r:.1f}%</text>\n'
        )

        svg_parts.append(
            f'  <text x="{center_x}" y="{height - margin_bottom + 17}" font-size="12" '
            f'font-weight="500" text-anchor="middle" fill="#374151">{m_name}</text>\n'
        )

    # Legend
    legend_y = height - 8
    svg_parts.append(
        f'  <rect x="{width / 2 - 80}" y="{legend_y - 10}" width="11" height="11" fill="#2563eb" rx="2" />\n'
        f'  <text x="{width / 2 - 64}" y="{legend_y}" font-size="11" fill="#374151">Precision</text>\n'
        f'  <rect x="{width / 2 + 16}" y="{legend_y - 10}" width="11" height="11" fill="#059669" rx="2" />\n'
        f'  <text x="{width / 2 + 32}" y="{legend_y}" font-size="11" fill="#374151">Recall</text>\n'
        f"</svg>\n"
    )

    out_path.write_text("".join(svg_parts), encoding="utf-8")
    print(f"Generated {out_path} from {target['run_id']}")


def render_fig5_failure_reasons(runs: list[dict[str, Any]], out_path: Path) -> None:
    """Figure 5: Failure-reason distribution from retry runs."""
    retry_runs = [r for r in dev_only(runs) if "per_reason" in r]
    if not retry_runs:
        return

    # A failure-reason figure is only meaningful from a run where retries fired
    # for content reasons. Runs whose every retry was a format repair (a stub LLM
    # emitting unparseable text) describe the parser, not the loop.
    with_content = [r for r in retry_runs if r.get("n_content_retries", 0) > 0]
    # Counts differ by arm, so "newest" would pick whichever arm ran last. Prefer
    # the canonical targeted run, the arm the paper is about.
    canonical = [r for r in with_content if r.get("run_id") == _K_SWEEP_RUNS["targeted"]]
    target = newest(canonical or with_content or retry_runs)
    per_reason = target["per_reason"]

    width, height = 640, 330
    margin_left, margin_bottom, margin_top = 160, 20, 20
    chart_w = width - margin_left - 40
    chart_h = height - margin_bottom - margin_top

    svg_parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
        f'  <line x1="{margin_left}" y1="{height - margin_bottom}" '
        f'x2="{width - 40}" y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
        f'  <line x1="{margin_left}" y1="{margin_top}" x2="{margin_left}" '
        f'y2="{height - margin_bottom}" stroke="#9ca3af" stroke-width="1.5" />\n'
    ]

    reasons = list(per_reason.keys())
    counts = [per_reason[r].get("attempts", 0) for r in reasons]
    max_count = max(counts) if counts and max(counts) > 0 else 1

    bar_h = chart_h / len(reasons) - 6

    for i, (reason, count) in enumerate(zip(reasons, counts, strict=False)):
        y = margin_top + 5 + i * (bar_h + 6)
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


# ---- Canonical run IDs for k-sweep figures -------------------------------- #
_K_SWEEP_RUNS: dict[str, str] = {
    "targeted": "run_2026_09_21_46af21",
    "random": "run_2026_09_23_8ef2d8",
    "placebo": "run_2026_09_23_3ba913",
}
_ARM_COLORS: dict[str, str] = {
    "targeted": "#2563eb",
    "random": "#059669",
    "placebo": "#d97706",
}
_ARM_LABELS: dict[str, str] = {
    "targeted": "Targeted",
    "random": "Random",
    "placebo": "Placebo",
}


def _load_k_sweeps() -> dict[str, dict[str, Any]]:
    """Load k_sweep.json for each canonical retry arm."""
    sweeps: dict[str, dict[str, Any]] = {}
    for arm, run_id in _K_SWEEP_RUNS.items():
        path = RUNS_DIR / run_id / "k_sweep.json"
        if path.exists():
            with open(path, encoding="utf-8") as f:
                sweeps[arm] = json.load(f)
    return sweeps


def render_fig3_retry_efficiency(sweeps: dict[str, dict[str, Any]], out_path: Path) -> None:
    """Figure 3: Recall and +rel F1 vs k per retry arm."""
    if not sweeps:
        return

    # Sized for one IEEE column (~252pt): at that width 11px text prints at ~8pt.
    width, height = 360, 270
    ml, mr, mt, mb = 40, 14, 12, 74
    cw = width - ml - mr
    ch = height - mt - mb

    ks = [0, 1, 2, 3]
    # Collect all recall values to find scale
    all_vals: list[float] = []
    for _arm, data in sweeps.items():
        for k in ks:
            entry = data["sweep"].get(str(k), {})
            for metric_key in ("exact", "exact+rel"):
                block = entry.get(metric_key, {})
                val = block.get("relation_recall", {}).get("value")
                if val is not None:
                    all_vals.append(val * 100)
                fval = block.get("f1", {}).get("value")
                if fval is not None:
                    all_vals.append(fval * 100)

    if not all_vals:
        return

    y_max = max(all_vals) * 1.3
    y_max = max(y_max, 5)  # minimum scale

    def x_pos(k: int) -> float:
        return ml + (k / 3) * cw

    def y_pos(v: float) -> float:
        return mt + ch - (v / y_max) * ch

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]

    # Axes
    svg.append(
        f'  <line x1="{ml}" y1="{mt + ch}" x2="{ml + cw}"'
        f' y2="{mt + ch}" stroke="#9ca3af" stroke-width="1.5" />\n'
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}"'
        f' y2="{mt + ch}" stroke="#9ca3af" stroke-width="1.5" />\n'
    )
    # Y-axis label
    svg.append(
        f'  <text x="12" y="{mt + ch / 2}" font-size="11" fill="#4b5563" '
        f'text-anchor="middle" transform="rotate(-90,12,{mt + ch / 2})">score (%)</text>\n'
    )
    # X-axis label
    svg.append(
        f'  <text x="{ml + cw / 2}" y="{mt + ch + 32}" font-size="11" fill="#4b5563" '
        f'text-anchor="middle">Retry budget k</text>\n'
    )
    # Y ticks
    for pct in range(0, int(y_max) + 2, 2):
        if pct > y_max:
            break
        y = y_pos(pct)
        svg.append(
            f'  <text x="{ml - 6}" y="{y + 4}" font-size="11"'
            f' text-anchor="end" fill="#4b5563">{pct}</text>\n'
            f'  <line x1="{ml}" y1="{y}" x2="{ml + cw}" y2="{y}"'
            f' stroke="#e5e7eb" stroke-dasharray="3,3" />\n'
        )
    # X ticks
    for k in ks:
        xp = x_pos(k)
        svg.append(
            f'  <text x="{xp}" y="{mt + ch + 16}" font-size="11"'
            f' text-anchor="middle" fill="#4b5563">{k}</text>\n'
        )

    # Plot lines for each arm
    for arm, data in sweeps.items():
        color = _ARM_COLORS[arm]

        # Recall line (solid)
        recall_pts: list[tuple[float, float]] = []
        for k in ks:
            entry = data["sweep"].get(str(k), {})
            val = entry.get("exact", {}).get("relation_recall", {}).get("value")
            if val is not None:
                recall_pts.append((x_pos(k), y_pos(val * 100)))
        if len(recall_pts) >= 2:
            points = " ".join(f"{x:.1f},{y:.1f}" for x, y in recall_pts)
            svg.append(f'  <polyline points="{points}" fill="none" stroke="{color}" stroke-width="2" />\n')
        for x, y in recall_pts:
            svg.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="3.5" fill="{color}" />\n')

        # +rel F1 line (dashed)
        f1_pts: list[tuple[float, float]] = []
        for k in ks:
            entry = data["sweep"].get(str(k), {})
            val = entry.get("exact+rel", {}).get("f1", {}).get("value")
            if val is not None:
                f1_pts.append((x_pos(k), y_pos(val * 100)))
        if len(f1_pts) >= 2:
            points = " ".join(f"{x:.1f},{y:.1f}" for x, y in f1_pts)
            svg.append(
                f'  <polyline points="{points}" fill="none" stroke="{color}" '
                f'stroke-width="2" stroke-dasharray="6,4" />\n'
            )
        for x, y in f1_pts:
            svg.append(f'  <rect x="{x - 3:.1f}" y="{y - 3:.1f}" width="6" height="6" fill="{color}" />\n')

    # Legend: colour is the arm (first row), line style is the metric (second row)
    ly = height - 26
    for i, arm in enumerate(["targeted", "random", "placebo"]):
        color = _ARM_COLORS[arm]
        ox = ml + i * 100
        svg.append(
            f'  <line x1="{ox}" y1="{ly}" x2="{ox + 18}" y2="{ly}" stroke="{color}" stroke-width="3" />\n'
            f'  <text x="{ox + 24}" y="{ly + 4}" font-size="11" fill="#374151">{_ARM_LABELS[arm]}</text>\n'
        )
    grey = "#6b7280"
    svg.append(
        f'  <line x1="{ml}" y1="{ly + 16}" x2="{ml + 18}" y2="{ly + 16}" '
        f'stroke="{grey}" stroke-width="2" />\n'
        f'  <circle cx="{ml + 9}" cy="{ly + 16}" r="3" fill="{grey}" />\n'
        f'  <text x="{ml + 24}" y="{ly + 20}" font-size="11" fill="#374151">recall (exact)</text>\n'
        f'  <line x1="{ml + 130}" y1="{ly + 16}" x2="{ml + 148}" y2="{ly + 16}" stroke="{grey}" '
        f'stroke-width="2" stroke-dasharray="6,4" />\n'
        f'  <rect x="{ml + 136}" y="{ly + 13}" width="6" height="6" fill="{grey}" />\n'
        f'  <text x="{ml + 154}" y="{ly + 20}" font-size="11" fill="#374151">F1 (exact+rel)</text>\n'
    )
    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    run_ids = ", ".join(_K_SWEEP_RUNS.values())
    print(f"Generated {out_path} from {run_ids}")


def render_fig6_cost_per_recovered(sweeps: dict[str, dict[str, Any]], out_path: Path) -> None:
    """Figure 6: Tokens per recovered triple vs k per retry arm."""
    if not sweeps:
        return

    # Sized for one IEEE column (~252pt): at that width 11px text prints at ~8pt.
    width, height = 340, 240
    ml, mr, mt, mb = 62, 14, 12, 44
    cw = width - ml - mr
    ch = height - mt - mb

    ks = [1, 2, 3]  # k=0 has no recovered triples, skip
    all_vals: list[float] = []
    for _arm, data in sweeps.items():
        for k in ks:
            entry = data["sweep"].get(str(k), {})
            tpr = entry.get("tokens_per_recovered")
            if tpr is not None:
                all_vals.append(tpr)

    if not all_vals:
        return

    y_max = max(all_vals) * 1.15

    def x_pos(k: int) -> float:
        return ml + ((k - 1) / 2) * cw

    def y_pos(v: float) -> float:
        return mt + ch - (v / y_max) * ch

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]

    # Axes
    svg.append(
        f'  <line x1="{ml}" y1="{mt + ch}" x2="{ml + cw}"'
        f' y2="{mt + ch}" stroke="#9ca3af" stroke-width="1.5" />\n'
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}"'
        f' y2="{mt + ch}" stroke="#9ca3af" stroke-width="1.5" />\n'
    )
    svg.append(
        f'  <text x="12" y="{mt + ch / 2}" font-size="11"'
        f' fill="#4b5563" text-anchor="middle"'
        f' transform="rotate(-90,12,{mt + ch / 2})">'
        f"tokens / recovered triple</text>\n"
    )
    svg.append(
        f'  <text x="{ml + cw / 2}" y="{height - 8}" font-size="11" fill="#4b5563" '
        f'text-anchor="middle">Retry budget k</text>\n'
    )
    # Y ticks
    step = max(1, int(y_max / 6))
    step = round(step / 1000) * 1000 or 1000
    for val in range(0, int(y_max) + step, step):
        if val > y_max:
            break
        y = y_pos(val)
        svg.append(
            f'  <text x="{ml - 6}" y="{y + 4}" font-size="10"'
            f' text-anchor="end" fill="#4b5563">{val:,}</text>\n'
            f'  <line x1="{ml}" y1="{y}" x2="{ml + cw}" y2="{y}"'
            f' stroke="#e5e7eb" stroke-dasharray="3,3" />\n'
        )
    # X ticks
    for k in ks:
        xp = x_pos(k)
        svg.append(
            f'  <text x="{xp}" y="{mt + ch + 16}" font-size="11"'
            f' text-anchor="middle" fill="#4b5563">{k}</text>\n'
        )

    # Plot lines per arm
    for arm, data in sweeps.items():
        color = _ARM_COLORS[arm]
        pts: list[tuple[float, float]] = []
        for k in ks:
            entry = data["sweep"].get(str(k), {})
            tpr = entry.get("tokens_per_recovered")
            if tpr is not None:
                pts.append((x_pos(k), y_pos(tpr)))
        if len(pts) >= 2:
            points = " ".join(f"{x:.1f},{y:.1f}" for x, y in pts)
            svg.append(f'  <polyline points="{points}" fill="none" stroke="{color}" stroke-width="2.5" />\n')
        for x, y in pts:
            svg.append(f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="4" fill="{color}" />\n')

    # Legend
    ly = mt + 15
    for i, arm in enumerate(["targeted", "random", "placebo"]):
        color = _ARM_COLORS[arm]
        label = _ARM_LABELS[arm]
        ox = ml + 12
        oy = ly + i * 18
        svg.append(
            f'  <line x1="{ox}" y1="{oy}" x2="{ox + 18}" y2="{oy}" '
            f'stroke="{color}" stroke-width="2.5" />\n'
            f'  <circle cx="{ox + 9}" cy="{oy}" r="3" fill="{color}" />\n'
            f'  <text x="{ox + 24}" y="{oy + 4}" font-size="11" fill="#374151">{label}</text>\n'
        )
    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    run_ids = ", ".join(_K_SWEEP_RUNS.values())
    print(f"Generated {out_path} from {run_ids}")


def _arrowhead(x: float, y: float, dx: float, dy: float, color: str) -> str:
    """Filled arrowhead with its tip at (x, y), pointing along the unit vector
    (dx, dy). Drawn as a polygon because svglib drops SVG <marker> elements."""
    nx, ny = -dy, dx
    bx, by = x - 8 * dx, y - 8 * dy
    return (
        f'  <polygon points="{x:.1f},{y:.1f} {bx + 4 * nx:.1f},{by + 4 * ny:.1f} '
        f'{bx - 4 * nx:.1f},{by - 4 * ny:.1f}" fill="{color}" />\n'
    )


def render_fig1_architecture(out_path: Path) -> None:
    """Figure 1: VeriKG system architecture — static diagram, no run data needed.

    Matches the method section: both judges (detector, verifier) can reject,
    a rejection opens a retry chain in one of three arms, and a chain stops on
    the first of six conditions.
    """
    width, height = 720, 272
    box_w, box_h = 90, 40

    fill_main = "#eff6ff"
    fill_retry = "#fef3c7"
    stroke_main = "#2563eb"
    stroke_retry = "#d97706"
    arrow_color = "#6b7280"
    text_color = "#111827"

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]

    # Pipeline boxes in a row
    stages = ["Ingest", "Extract", "Detect", "Verify", "Graph"]
    y_main = 20
    mid_y = y_main + box_h / 2
    centre: dict[str, float] = {}
    for i, stage in enumerate(stages):
        x = 60 + i * 130
        centre[stage] = x + box_w / 2
        svg.append(
            f'  <rect x="{x}" y="{y_main}" width="{box_w}" height="{box_h}" rx="6" '
            f'fill="{fill_main}" stroke="{stroke_main}" stroke-width="1.5" />\n'
            f'  <text x="{x + box_w / 2}" y="{mid_y + 5}" font-size="12" '
            f'font-weight="600" text-anchor="middle" fill="{text_color}">{stage}</text>\n'
        )
        if i < len(stages) - 1:
            x1, x2 = x + box_w + 3, x + 130 - 3
            svg.append(
                f'  <line x1="{x1}" y1="{mid_y}" x2="{x2 - 6}" y2="{mid_y}"'
                f' stroke="{arrow_color}" stroke-width="1.5" />\n'
            )
            svg.append(_arrowhead(x2, mid_y, 1, 0, arrow_color))
    svg.append(
        f'  <text x="{centre["Verify"] + 65}" y="{mid_y - 6}" font-size="9" '
        f'text-anchor="middle" fill="#4b5563">pass</text>\n'
    )

    # Retry loop, centred under the two judges
    retry_w, retry_h = 300, 76
    retry_x = (centre["Detect"] + centre["Verify"]) / 2 - retry_w / 2
    retry_y = 120
    svg.append(
        f'  <rect x="{retry_x}" y="{retry_y}" width="{retry_w}" height="{retry_h}" rx="8" '
        f'fill="{fill_retry}" stroke="{stroke_retry}" stroke-width="1.5" stroke-dasharray="5,3" />\n'
        f'  <text x="{retry_x + retry_w / 2}" y="{retry_y + 20}" font-size="12" '
        f'font-weight="bold" text-anchor="middle" fill="{text_color}">'
        f"Retry chain (up to k = 3 retries)</text>\n"
    )
    arms_data = [("Targeted", "#2563eb"), ("Random", "#059669"), ("Placebo", "#d97706")]
    arm_w, arm_gap = 88, 8
    arm_y = retry_y + 34
    for i, (arm_name, arm_color) in enumerate(arms_data):
        arm_x = retry_x + 10 + i * (arm_w + arm_gap)
        svg.append(
            f'  <rect x="{arm_x}" y="{arm_y}" width="{arm_w}" height="28" rx="4" '
            f'fill="#ffffff" stroke="{arm_color}" stroke-width="1.2" />\n'
            f'  <text x="{arm_x + arm_w / 2}" y="{arm_y + 18}" font-size="11" '
            f'text-anchor="middle" fill="{arm_color}">{arm_name}</text>\n'
        )

    # Either judge can reject: Detect -> retry, Verify -> retry
    for judge in ("Detect", "Verify"):
        cx = centre[judge]
        svg.append(
            f'  <line x1="{cx}" y1="{y_main + box_h + 3}" x2="{cx}" y2="{retry_y - 9}"'
            f' stroke="{stroke_retry}" stroke-width="1.5" />\n'
        )
        svg.append(_arrowhead(cx, retry_y - 3, 0, 1, stroke_retry))
    svg.append(
        f'  <text x="{retry_x + retry_w / 2}" y="{(y_main + box_h + retry_y) / 2 + 4}" '
        f'font-size="10" text-anchor="middle" fill="#92400e">rejected + reason</text>\n'
    )

    # Retry -> Extract (re-extract), entering Extract from below
    ex = centre["Extract"]
    sy = retry_y + retry_h / 2
    svg.append(
        f'  <path d="M {retry_x},{sy} C {ex},{sy} {ex},{retry_y - 10} {ex},{y_main + box_h + 11}" '
        f'fill="none" stroke="{stroke_retry}" stroke-width="1.5" stroke-dasharray="5,3" />\n'
    )
    svg.append(_arrowhead(ex, y_main + box_h + 3, 0, -1, stroke_retry))
    svg.append(
        f'  <text x="{ex - 8}" y="{retry_y + 4}" font-size="10" text-anchor="end" '
        f'fill="#92400e">re-extract</text>\n'
    )

    # Six stop conditions below the retry box
    terms = ["Accepted", "Withdrawn", "Budget\nexhausted", "No change", "Oscillation", "Duplicate\nrequest"]
    term_w, term_gap, term_h = 88, 6, 30
    row_w = len(terms) * term_w + (len(terms) - 1) * term_gap
    row_x = width / 2 - row_w / 2
    term_y = retry_y + retry_h + 32
    svg.append(
        f'  <text x="{width / 2}" y="{term_y - 9}" font-size="10" '
        f'text-anchor="middle" fill="#4b5563">a chain stops at the first of:</text>\n'
    )
    for i, term in enumerate(terms):
        tx = row_x + i * (term_w + term_gap)
        lines = term.split("\n")
        svg.append(
            f'  <rect x="{tx}" y="{term_y}" width="{term_w}" height="{term_h}" rx="4" '
            f'fill="#f3f4f6" stroke="#9ca3af" stroke-width="1" />\n'
        )
        first_y = term_y + term_h / 2 + 4 - (len(lines) - 1) * 6
        for j, line in enumerate(lines):
            svg.append(
                f'  <text x="{tx + term_w / 2}" y="{first_y + j * 12}" font-size="10" '
                f'text-anchor="middle" fill="#4b5563">{line}</text>\n'
            )

    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    print(f"Generated {out_path}")


def main() -> None:
    FIGURES_DIR.mkdir(parents=True, exist_ok=True)
    runs = load_runs()
    if not runs:
        print("No completed runs found under runs/.")
        return

    render_fig2_precision_recall(runs, FIGURES_DIR / "fig2_precision_recall.svg")
    render_fig5_failure_reasons(runs, FIGURES_DIR / "fig5_failure_reasons.svg")

    # k-sweep figures (need k_sweep.json; generated by scripts/score_k_sweep.py)
    sweeps = _load_k_sweeps()
    render_fig3_retry_efficiency(sweeps, FIGURES_DIR / "fig3_retry_efficiency.svg")
    render_fig6_cost_per_recovered(sweeps, FIGURES_DIR / "fig6_cost_per_recovered.svg")

    # Architecture diagram (static, no run data)
    render_fig1_architecture(FIGURES_DIR / "fig1_architecture.svg")

    export_pdfs(sorted(FIGURES_DIR.glob("*.svg")))


def export_pdfs(svg_paths: list[Path]) -> None:
    """Write a PDF beside each SVG, for \\includegraphics under pdflatex."""
    try:
        from reportlab import rl_config
        from reportlab.graphics import renderPDF
        from svglib.svglib import svg2rlg
    except ImportError:
        print("svglib not installed; PDFs not refreshed. Run `make figures`.")
        return
    # Without this reportlab stamps the time and a random id into every PDF,
    # so each regeneration would show up as a diff.
    rl_config.invariant = True
    for svg in svg_paths:
        renderPDF.drawToFile(svg2rlg(str(svg)), str(svg.with_suffix(".pdf")))
        print(f"Exported {svg.with_suffix('.pdf').name}")


if __name__ == "__main__":
    main()
