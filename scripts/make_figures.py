"""make_figures.py — generate paper figures from runs/*/results.json.

Generates standalone, publication-quality SVG vector charts under paper/figures/
with zero extra dependencies (ADR-015, Guide §11.3).

pdflatex cannot read SVG, so each SVG also gets a PDF beside it when svglib is
importable. It is not a project dependency: `make figures` adds it for the one
command with `uv run --with svglib`. Without it the SVGs are still written.
"""

from __future__ import annotations

import itertools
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


# The B0 run Figure 2's caption names (gpt-oss-120b, prompt v2, dev).
_FIG2_RUN = "run_2026_09_21_dc7bbb"


def render_fig2_precision_recall(runs: list[dict[str, Any]], out_path: Path) -> None:
    """Figure 2: Precision and Recall across matchers for evaluated runs."""
    eval_runs = [r for r in dev_only(runs) if "eval" in r]
    if not eval_runs:
        return

    # This figure is captioned "Baseline", so it must come from a baseline system.
    # The newest retry run is usually the newest evaluated run, and its accepted
    # set is filtered by the judges -- a different quantity entirely.
    baselines = [r for r in eval_runs if str(r.get("system", "")).startswith("B")]
    # Newer B0 runs exist (other models, entities given), so "newest" alone would
    # silently swap the run the caption names. Prefer that run when present.
    canonical = [r for r in baselines if r.get("run_id") == _FIG2_RUN]
    target = newest(canonical or baselines or eval_runs)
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


# ---- Shared drawing helpers for figures 1 and 7 ---------------------------- #
_INK = "#111827"  # primary text
_INK_2 = "#374151"  # secondary text
_INK_3 = "#6b7280"  # muted text, axes
_GRID = "#e5e7eb"  # hairline gridlines
_REJECT = "#be123c"  # the reject path in figure 1; never an arm colour
# Arm identity never rests on colour alone: each arm also has a marker shape,
# the same in figure 1 (arm cards) and figure 7 (dot plot), so both read in
# greyscale. The amber/green pair sits in the 6-8 CVD band (dataviz validator),
# which is legal only with this secondary encoding.
_ARM_SHAPES: dict[str, str] = {"targeted": "circle", "random": "square", "placebo": "diamond"}


def _text(
    x: float,
    y: float,
    s: str,
    size: float = 10,
    anchor: str = "start",
    weight: str = "normal",
    fill: str = _INK_2,
    family: str | None = None,
    style: str | None = None,
) -> str:
    extra = f' font-family="{family}"' if family else ""
    extra += f' font-style="{style}"' if style else ""
    if weight != "normal":
        extra += f' font-weight="{weight}"'
    return (
        f'  <text x="{x:.1f}" y="{y:.1f}" font-size="{size}" text-anchor="{anchor}" '
        f'fill="{fill}"{extra}>{s}</text>\n'
    )


def _marker(shape: str, x: float, y: float, color: str, r: float = 4.0, ring: float = 1.5) -> str:
    """A filled marker with a white surface ring, so it stays legible where it
    crosses a whisker or a reference line."""
    ring_attr = f'stroke="#ffffff" stroke-width="{ring}"' if ring else ""
    if shape == "square":
        s = r * 0.9
        return (
            f'  <rect x="{x - s:.1f}" y="{y - s:.1f}" width="{2 * s:.1f}" height="{2 * s:.1f}" '
            f'fill="{color}" {ring_attr} />\n'
        )
    if shape == "diamond":
        d = r * 1.3
        return (
            f'  <polygon points="{x:.1f},{y - d:.1f} {x + d:.1f},{y:.1f} {x:.1f},{y + d:.1f} '
            f'{x - d:.1f},{y:.1f}" fill="{color}" {ring_attr} />\n'
        )
    return f'  <circle cx="{x:.1f}" cy="{y:.1f}" r="{r:.1f}" fill="{color}" {ring_attr} />\n'


def _line(x1: float, y1: float, x2: float, y2: float, color: str, width: float = 1.5, dash: str = "") -> str:
    dash_attr = f' stroke-dasharray="{dash}"' if dash else ""
    return (
        f'  <line x1="{x1:.1f}" y1="{y1:.1f}" x2="{x2:.1f}" y2="{y2:.1f}" '
        f'stroke="{color}" stroke-width="{width}"{dash_attr} />\n'
    )


def render_fig1_architecture(out_path: Path) -> None:
    """Figure 1: the VeriKG pipeline -- static diagram, no run data needed.

    Matches the Method section: the extractor proposes triples with spans; the
    detector and then the schema verifier can each reject one, with a reason
    code; a rejection opens a retry chain whose request differs by arm; the
    retry answer goes back through both judges; a chain stops at the first of
    six conditions. B0 is extraction alone.
    """
    width, height = 720, 262
    box_fill, box_stroke = "#f3f4f6", "#4b5563"
    flow = "#4b5563"
    mono = "Courier New, monospace"

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]

    # Main row: passage -> extractor -> detector -> verifier -> graph.
    top, box_h = 40, 62
    mid = top + box_h / 2
    boxes = {
        "passage": (6, 92, ["Passage"], ["PubMed abstract", "(BioRED)"]),
        "extract": (126, 132, ["LLM extractor"], ["proposes triples,", "each with its", "evidence span"]),
        "detect": (
            292,
            150,
            ["Hallucination", "detector"],
            ["NLI: span entails triple?", "pass if P(entail) ≥ t"],
        ),
        "verify": (476, 126, ["Schema verifier"], ["domain and range", "rules per relation"]),
        "graph": (634, 80, ["Knowledge", "graph"], ["accepted", "triples"]),
    }
    centre: dict[str, float] = {}
    for key, (x, w, title, detail) in boxes.items():
        centre[key] = x + w / 2
        fill = "#ffffff" if key == "passage" else box_fill
        svg.append(
            f'  <rect x="{x}" y="{top}" width="{w}" height="{box_h}" rx="6" '
            f'fill="{fill}" stroke="{box_stroke}" stroke-width="1.2" />\n'
        )
        n_lines = len(title) + len(detail)
        y = mid - (n_lines - 1) * 12.5 / 2 + 4
        for line in title:
            svg.append(_text(x + w / 2, y, line, 12, "middle", "bold", _INK))
            y += 13
        for line in detail:
            svg.append(_text(x + w / 2, y, line, 10, "middle", fill=_INK_2))
            y += 12

    order = ["passage", "extract", "detect", "verify", "graph"]
    arrow_labels = {"extract": "triples", "detect": "pass", "verify": "pass"}
    for a, b in itertools.pairwise(order):
        x1 = boxes[a][0] + boxes[a][1] + 2
        x2 = boxes[b][0] - 2
        svg.append(_line(x1, mid, x2 - 7, mid, flow))
        svg.append(_arrowhead(x2, mid, 1, 0, flow))
        if a in arrow_labels:
            svg.append(_text((x1 + x2) / 2, mid - 5, arrow_labels[a], 9.5, "middle", fill=_INK_2))

    # B0 bypass: extraction alone, every triple kept. Drawn as the one edge the
    # baseline takes instead of the two judges.
    by = 22
    ex, gx = centre["extract"], centre["graph"]
    svg.append(
        f'  <polyline points="{ex},{top - 2} {ex},{by} {gx},{by} {gx},{top - 9}" fill="none" '
        f'stroke="{_INK_3}" stroke-width="1.2" stroke-dasharray="4,3" />\n'
    )
    svg.append(_arrowhead(gx, top - 2, 0, 1, _INK_3))
    svg.append(
        _text(
            (ex + gx) / 2,
            by - 6,
            "B0 baseline: extraction only, every triple kept (no judges, no retry)",
            10,
            "middle",
            fill=_INK_2,
        )
    )

    # Retry controller under the two judges.
    rx, ry, rw, rh = 228, 154, 372, 102
    svg.append(
        f'  <rect x="{rx}" y="{ry}" width="{rw}" height="{rh}" rx="8" '
        f'fill="#ffffff" stroke="{box_stroke}" stroke-width="1.2" />\n'
    )
    svg.append(_text(rx + 10, ry + 16, "Retry controller", 12, "start", "bold", _INK))
    svg.append(
        _text(rx + 114, ry + 16, "one chain per rejected triple, up to k = 3 attempts", 10, fill=_INK_2)
    )
    arms = [
        ("targeted", "Targeted", ["names the reason", "and gives a fix hint"]),
        ("random", "Random", ["no reason; asks again", "at temperature 0.7"]),
        ("placebo", "Placebo", ['only "This triple', 'was rejected."']),
    ]
    card_w, card_gap, card_h = 112, 8, 60
    card_y = ry + 28
    for i, (arm, name, lines) in enumerate(arms):
        cx = rx + 10 + i * (card_w + card_gap)
        color = _ARM_COLORS[arm]
        svg.append(
            f'  <rect x="{cx}" y="{card_y}" width="{card_w}" height="{card_h}" rx="4" '
            f'fill="#ffffff" stroke="{color}" stroke-width="1.5" />\n'
        )
        svg.append(_marker(_ARM_SHAPES[arm], cx + 12, card_y + 13, color, r=4, ring=0))
        svg.append(_text(cx + 22, card_y + 17, name, 11, "start", "bold", _INK))
        for j, line in enumerate(lines):
            svg.append(_text(cx + 8, card_y + 33 + j * 12, line, 10, fill=_INK_2))

    # Reject arrows: either judge sends the triple and its reason code down.
    rejects = {
        "detect": ["NO_SPAN_SUPPORT"],
        "verify": ["RANGE_VIOLATION,", "RELATION_UNKNOWN, ..."],
    }
    for judge, codes in rejects.items():
        jx = centre[judge]
        svg.append(_line(jx, top + box_h + 2, jx, ry - 9, _REJECT))
        svg.append(_arrowhead(jx, ry - 2, 0, 1, _REJECT))
        svg.append(_text(jx + 6, top + box_h + 16, "reject + reason", 10, "start", "bold", _REJECT))
        for j, code in enumerate(codes):
            svg.append(_text(jx + 6, top + box_h + 29 + j * 11, code, 9.5, fill=_INK_2, family=mono))

    # Retry request goes back to the extractor; its answer re-enters the
    # detector and verifier on the main row.
    back_y = ry + rh / 2 + 6
    svg.append(
        f'  <polyline points="{rx - 2},{back_y} {ex},{back_y} {ex},{top + box_h + 9}" fill="none" '
        f'stroke="{flow}" stroke-width="1.5" stroke-dasharray="5,3" />\n'
    )
    svg.append(_arrowhead(ex, top + box_h + 2, 0, -1, flow))
    svg.append(_text(ex - 6, ry - 8, "retry request", 10, "end", "bold", _INK))
    svg.append(_text(ex - 6, ry + 4, "the answer goes back", 10, "end", fill=_INK_2))
    svg.append(_text(ex - 6, ry + 16, "through both judges", 10, "end", fill=_INK_2))

    # Stop conditions, beside the controller.
    sx, sw = 618, 96
    svg.append(_line(rx + rw + 2, back_y, sx - 9, back_y, flow))
    svg.append(_arrowhead(sx - 2, back_y, 1, 0, flow))
    svg.append(
        f'  <rect x="{sx}" y="{ry}" width="{sw}" height="{rh}" rx="6" '
        f'fill="{box_fill}" stroke="{box_stroke}" stroke-width="1.2" />\n'
    )
    svg.append(_text(sx + sw / 2, ry + 15, "chain stops at", 10, "middle", "bold", _INK))
    svg.append(_text(sx + sw / 2, ry + 27, "the first of:", 10, "middle", "bold", _INK))
    stops = ["accepted", "withdrawn", "budget used up", "no change", "oscillation", "repeated request"]
    for j, stop in enumerate(stops):
        svg.append(_text(sx + 9, ry + 42 + j * 10.5, stop, 9.5, fill=_INK_2))

    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    print(f"Generated {out_path}")


# ---- Figure 7: Claude runs, pair F1 at two detector thresholds ------------- #
# Section "Two Claude Models" (sec:claude). Each model: a B0 run, then the three
# arms at the held-out-train threshold and again at 0.5. Run ids are pinned so a
# newer run cannot silently replace one; the figure checks each run's model,
# arm, split and threshold against this table before plotting it.
_CLAUDE_RUNS: dict[str, dict[str, Any]] = {
    "claude-haiku-5-5": {
        "label": "Claude Haiku 5.5",
        "b0": "run_2026_11_13_7f0324",
        "arms": {
            0.9476: ("run_2026_11_13_c9fe7d", "run_2026_11_13_a8391b", "run_2026_11_13_ad2bcd"),
            0.5: ("run_2026_11_13_09e985", "run_2026_11_13_7ded40", "run_2026_11_13_d63d76"),
        },
    },
    "claude-sonnet-5-5": {
        "label": "Claude Sonnet 5.5",
        "b0": "run_2026_11_13_99a0b0",
        "arms": {
            0.9476: ("run_2026_11_13_3dd261", "run_2026_11_13_46f922", "run_2026_11_13_3317f2"),
            0.5: ("run_2026_11_13_d1ba8d", "run_2026_11_13_b8027d", "run_2026_11_13_68cebd"),
        },
    },
}
_ARM_ORDER = ("targeted", "random", "placebo")


def _load_claude_run(run_id: str) -> dict[str, Any] | None:
    run_dir = RUNS_DIR / run_id
    try:
        with open(run_dir / "results.json", encoding="utf-8") as f:
            results = json.load(f)
        with open(run_dir / "eval_pair_match.json", encoding="utf-8") as f:
            ev = json.load(f)
        with open(run_dir / "config.json", encoding="utf-8") as f:
            cfg = json.load(f)["config"]
    except FileNotFoundError:
        return None
    f1 = ev["matchers"]["exact"]["f1"]
    return {
        "model": cfg["llm"]["model_id"],
        "split": cfg["run"]["split"],
        "threshold": cfg["detect"]["threshold"],
        "arm": results.get("arm"),
        "f1": (f1["value"] * 100, f1["ci_low"] * 100, f1["ci_high"] * 100),
        "recovered": results.get("n_recovered"),
        "failed": results.get("n_failed_attempt0"),
    }


def load_claude_runs() -> dict[str, dict[str, Any]]:
    """Per model: B0 F1 and, per threshold, each arm's F1 and recoveries.
    A model is left out (with a message) if any of its runs is missing or does
    not match the pinned model, split, arm or threshold."""
    data: dict[str, dict[str, Any]] = {}
    for model, spec in _CLAUDE_RUNS.items():
        b0 = _load_claude_run(spec["b0"])
        problems: list[str] = []
        if b0 is None or b0["model"] != model or b0["split"] != "dev":
            problems.append(spec["b0"])
        arms: dict[float, dict[str, dict[str, Any]]] = {}
        for t, run_ids in spec["arms"].items():
            arms[t] = {}
            for arm, run_id in zip(_ARM_ORDER, run_ids, strict=True):
                run = _load_claude_run(run_id)
                ok = (
                    run is not None
                    and run["model"] == model
                    and run["split"] == "dev"
                    and run["arm"] == arm
                    and abs(run["threshold"] - t) < 5e-5
                )
                if not ok:
                    problems.append(run_id)
                    continue
                assert run is not None
                arms[t][arm] = run
        if problems:
            print(f"Figure 7: skipping {model}; missing or mismatched runs: {', '.join(problems)}")
            continue
        data[model] = {"label": spec["label"], "b0": b0, "arms": arms}
    return data


def render_fig7_claude_f1(claude: dict[str, dict[str, Any]], out_path: Path) -> None:
    """Figure 7: pair F1 with 95% CI per arm at two detector thresholds, one
    panel per Claude model, against B0 (line, with its CI as a band).

    Dot-and-whisker, not bars: F1 is a position on a shared scale and the
    intervals are the point. Both panels share one x-scale so the models
    compare. A meter per row shows recoveries out of first-try failures, the
    count on which the arms differ while their F1 does not.
    """
    if len(claude) < len(_CLAUDE_RUNS):
        return

    # Sized for one IEEE column: 360 px prints at ~252 pt, so 10 px is ~7 pt.
    width = 360
    x0, x1 = 70, 236  # plot area
    lo, hi = 5.0, 30.0  # shared F1 scale (%); dots are positions, so no zero baseline
    meter_x, meter_w = 246, 64
    count_x = width - 4
    row = 13.0

    def xp(v: float) -> float:
        return x0 + (v - lo) / (hi - lo) * (x1 - x0)

    thresholds = (0.9476, 0.5)
    panel_title_h = 18
    group_h = 12 + 3 * row  # header row + three arms
    plot_h = 4 + group_h + 6 + group_h + 2
    panel_gap = 12
    top = 4
    height = int(top + 2 * (panel_title_h + plot_h) + panel_gap + 34)

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]

    y: float = top
    for model in _CLAUDE_RUNS:
        spec = claude[model]
        b0_f1, b0_lo, b0_hi = spec["b0"]["f1"]
        title_y = y + 12
        py0 = y + panel_title_h
        py1 = py0 + plot_h

        # B0 interval as a band, then gridlines, then the B0 line.
        svg.append(
            f'  <rect x="{xp(b0_lo):.1f}" y="{py0:.1f}" width="{xp(b0_hi) - xp(b0_lo):.1f}" '
            f'height="{plot_h:.1f}" fill="#f1f2f4" />\n'
        )
        for v in range(int(lo), int(hi) + 1, 5):
            svg.append(_line(xp(v), py0, xp(v), py1, _GRID, 1))
        svg.append(_line(xp(b0_f1), py0 - 2, xp(b0_f1), py1, _INK_2, 1.5))

        svg.append(_text(4, title_y, spec["label"], 11, "start", "bold", _INK))
        svg.append(_text(xp(b0_f1), title_y, f"B0 {b0_f1:.1f}", 10, "middle", "bold", _INK_2))
        svg.append(_text((meter_x + count_x) / 2, title_y, "recovered / failed", 10, "middle", fill=_INK_3))

        gy: float = py0 + 4
        for t in thresholds:
            label = "0.9476" if t != 0.5 else "0.5"
            svg.append(_text(4, gy + 9, f"detector t = {label}", 9.5, "start", fill=_INK_3, style="italic"))
            for i, arm in enumerate(_ARM_ORDER):
                run = spec["arms"][t][arm]
                f1, f_lo, f_hi = run["f1"]
                ry = gy + 12 + i * row + row / 2
                color = _ARM_COLORS[arm]
                svg.append(_text(x0 - 6, ry + 3.5, _ARM_LABELS[arm], 10, "end", fill=_INK_2))
                svg.append(_line(xp(f_lo), ry, xp(f_hi), ry, color, 1.5))
                svg.append(_line(xp(f_lo), ry - 3, xp(f_lo), ry + 3, color, 1.5))
                svg.append(_line(xp(f_hi), ry - 3, xp(f_hi), ry + 3, color, 1.5))
                svg.append(_marker(_ARM_SHAPES[arm], xp(f1), ry, color))
                # Recovered / first-try failures: a meter on its own 0-100% track.
                share = run["recovered"] / run["failed"] if run["failed"] else 0.0
                svg.append(
                    f'  <rect x="{meter_x}" y="{ry - 3:.1f}" width="{meter_w}" height="6" '
                    f'rx="3" fill="{_GRID}" />\n'
                )
                if share > 0:
                    fill_w = max(2.0, share * meter_w)
                    svg.append(
                        f'  <rect x="{meter_x}" y="{ry - 3:.1f}" width="{fill_w:.1f}" '
                        f'height="6" rx="{min(3.0, fill_w / 2):.1f}" fill="{color}" />\n'
                    )
                svg.append(
                    _text(count_x, ry + 3.5, f"{run['recovered']}/{run['failed']}", 10, "end", fill=_INK_2)
                )
            gy += group_h + 6
        y = py1 + panel_gap

    # Shared x-axis under the lower panel.
    ay = y - panel_gap
    for v in range(int(lo), int(hi) + 1, 5):
        svg.append(_text(xp(v), ay + 12, str(v), 10, "middle", fill=_INK_3))
    svg.append(_text((x0 + x1) / 2, ay + 26, "pair F1, exact matcher (%)", 10, "middle", fill=_INK_2))

    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    run_ids = [spec["b0"] for spec in _CLAUDE_RUNS.values()] + [
        r for spec in _CLAUDE_RUNS.values() for ids in spec["arms"].values() for r in ids
    ]
    print(f"Generated {out_path} from {', '.join(run_ids)}")


# ---- Figure 8: recovered is not correct, across five extractors ------------ #
# The paper's headline figure. Panel (a): share of first-try failures each arm
# gets accepted (paired.v1 totals). Panel (b): gold match of the accepted
# repairs against first-try accepted triples (vsh.v1, exact matcher, passage
# bootstrap CI). Run ids are pinned; each run's arm is checked before plotting.
_HEADLINE_RUNS: tuple[tuple[str, str, str, tuple[str, str, str]], ...] = (
    (
        "gpt-oss-120b",
        "zero-shot det., t = 0",
        "paired.json",
        ("run_2026_09_21_46af21", "run_2026_09_23_8ef2d8", "run_2026_09_23_3ba913"),
    ),
    (
        "gpt-oss-20b",
        "zero-shot det., t = 0",
        "paired_oss20b_dev.json",
        ("run_2026_11_15_deab52", "run_2026_11_15_a628f7", "run_2026_11_15_ddff7e"),
    ),
    (
        "Qwen3.5-4B",
        "thinking off, t = 0",
        "paired_qwen4b_dev.json",
        ("run_2026_11_15_4f9e3e", "run_2026_11_15_449424", "run_2026_11_15_2a20a6"),
    ),
    (
        "Claude Haiku 5.5",
        "fine-tuned det., t = 0.95",
        "paired_claude_dev.json",
        ("run_2026_11_13_c9fe7d", "run_2026_11_13_a8391b", "run_2026_11_13_ad2bcd"),
    ),
    (
        "Claude Sonnet 5.5",
        "fine-tuned det., t = 0.95",
        "paired_sonnet_dev.json",
        ("run_2026_11_13_3dd261", "run_2026_11_13_46f922", "run_2026_11_13_3317f2"),
    ),
)


def load_headline() -> list[dict[str, Any]] | None:
    """Per extractor: each arm's recovered/failures and gold match (value, CI)
    of its recoveries, plus first-try gold match. None if any input is missing
    or a run's arm does not match the pinned arm."""
    rows: list[dict[str, Any]] = []
    for label, note, paired_name, run_ids in _HEADLINE_RUNS:
        try:
            with open(RUNS_DIR / paired_name, encoding="utf-8") as f:
                paired_arms = json.load(f)["arms"]
        except (FileNotFoundError, KeyError):
            print(f"Figure 8 skipped: {paired_name} missing or has no arms block.")
            return None
        row: dict[str, Any] = {"label": label, "note": note, "arms": {}}
        for arm, run_id in zip(_ARM_ORDER, run_ids, strict=True):
            entry = paired_arms.get(run_id)
            try:
                with open(RUNS_DIR / run_id / "vsh.json", encoding="utf-8") as f:
                    vsh = json.load(f)
            except FileNotFoundError:
                vsh = None
            if entry is None or entry.get("arm") != arm or vsh is None or vsh.get("arm") != arm:
                print(f"Figure 8 skipped: {run_id} missing or not the {arm} arm.")
                return None
            gm = vsh["gold_match"]["exact"]
            rec = gm["recovered"]
            row["arms"][arm] = {
                "recovered": entry["totals"]["n_recovered_roots"],
                "failed": entry["totals"]["n_roots"],
                "gold": (rec["value"] * 100, rec["ci_low"] * 100, rec["ci_high"] * 100),
                "gold_n": (rec["matched"], rec["total"]),
            }
            if arm == "targeted":
                ft = gm["first_try"]
                row["first_try"] = (ft["value"] * 100, ft["ci_low"] * 100, ft["ci_high"] * 100)
        rows.append(row)
    return rows


def render_fig8_headline(rows: list[dict[str, Any]] | None, out_path: Path) -> None:
    """Figure 8: two aligned panels, one group of three arm rows per extractor.

    (a) is a share of a whole, so bars from zero. (b) is a position with an
    interval, so dot-and-whisker against the first-try interval drawn as a grey
    band behind the group. Placebo has 2-10 recoveries per extractor, so its
    gold-match interval spans most of the axis; it is listed, not plotted.
    """
    if rows is None:
        return
    width = 680
    lab_x = 4
    ax0, ax1 = 122, 292  # panel (a): 0-100 %
    bx0, bx1 = 382, 630  # panel (b): 0-100 %; counts sit right of bx1
    row_h, group_gap = 12.0, 9.0
    top = 34
    group_h = 3 * row_h
    height = int(top + len(rows) * (group_h + group_gap) + 48)
    band = "#d1d5db"

    def xa(v: float) -> float:
        return ax0 + v / 100 * (ax1 - ax0)

    def xb(v: float) -> float:
        return bx0 + v / 100 * (bx1 - bx0)

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]
    svg.append(_text(ax0, 12, "(a) Recovered: share of first-try failures", 11, "start", "bold", _INK))
    svg.append(_text(ax0, 24, "accepted after retry (k = 3)", 10, fill=_INK_2))
    svg.append(_text(bx0, 12, "(b) Correct: share of accepted triples", 11, "start", "bold", _INK))
    svg.append(_text(bx0, 24, "that match a BioRED relation (exact, 95% CI)", 10, fill=_INK_2))

    # Gridlines under both panels.
    plot_bottom = height - 48
    for v in (0, 25, 50, 75, 100):
        svg.append(_line(xa(v), top - 4, xa(v), plot_bottom, _GRID, 1))
        svg.append(_line(xb(v), top - 4, xb(v), plot_bottom, _GRID, 1))
        svg.append(_text(xa(v), plot_bottom + 12, f"{v}", 10, "middle", fill=_INK_3))
        svg.append(_text(xb(v), plot_bottom + 12, f"{v}", 10, "middle", fill=_INK_3))
    svg.append(_text((ax0 + ax1) / 2, plot_bottom + 25, "% of failures", 10, "middle", fill=_INK_2))
    svg.append(_text((bx0 + bx1) / 2, plot_bottom + 25, "gold match (%)", 10, "middle", fill=_INK_2))

    y: float = top
    for r in rows:
        gy0, gy1 = y - 2, y + group_h - 2
        # Group label: extractor, its setting, its failure count.
        n_failed = r["arms"]["targeted"]["failed"]
        svg.append(_text(lab_x, y + 8, r["label"], 10.5, "start", "bold", _INK))
        svg.append(_text(lab_x, y + 19.5, r["note"], 9, fill=_INK_3))
        svg.append(_text(lab_x, y + 30.5, f"{n_failed} failures", 9, fill=_INK_3))
        # First-try band behind panel (b).
        ft, ft_lo, ft_hi = r["first_try"]
        svg.append(
            f'  <rect x="{xb(ft_lo):.1f}" y="{gy0:.1f}" width="{xb(ft_hi) - xb(ft_lo):.1f}" '
            f'height="{gy1 - gy0:.1f}" fill="{band}" fill-opacity="0.55" />\n'
        )
        svg.append(_line(xb(ft), gy0, xb(ft), gy1, _INK_3, 1.5, "3,2"))
        for i, arm in enumerate(_ARM_ORDER):
            a = r["arms"][arm]
            color = _ARM_COLORS[arm]
            ry = y + i * row_h + row_h / 2 - 1
            share = 100 * a["recovered"] / a["failed"] if a["failed"] else 0.0
            # Panel (a): bar from zero plus its count.
            svg.append(
                f'  <rect x="{ax0}" y="{ry - 3.5:.1f}" width="{max(1.5, xa(share) - ax0):.1f}" '
                f'height="7" fill="{color}" />\n'
            )
            svg.append(_text(xa(share) + 4, ry + 3.5, f"{a['recovered']}/{a['failed']}", 9.5, fill=_INK_2))
            # Panel (b): dot and whisker, placebo listed only.
            g, g_lo, g_hi = a["gold"]
            gm, gt = a["gold_n"]
            if arm == "placebo":
                svg.append(
                    _text(
                        bx0 + 2,
                        ry + 3.5,
                        f"placebo {gm}/{gt}: too few to plot",
                        9,
                        fill=_INK_3,
                        style="italic",
                    )
                )
                continue
            svg.append(_line(xb(g_lo), ry, xb(g_hi), ry, color, 1.4))
            svg.append(_line(xb(g_lo), ry - 3, xb(g_lo), ry + 3, color, 1.4))
            svg.append(_line(xb(g_hi), ry - 3, xb(g_hi), ry + 3, color, 1.4))
            svg.append(_marker(_ARM_SHAPES[arm], xb(g), ry, color))
            svg.append(_text(bx1 + 6, ry + 3.5, f"{gm}/{gt}", 9.5, fill=_INK_2))
        y += group_h + group_gap

    # Legend: one row along the bottom, below both axis titles.
    ly = height - 4
    lx = ax0
    for arm in _ARM_ORDER:
        svg.append(_marker(_ARM_SHAPES[arm], lx + 4, ly - 3.5, _ARM_COLORS[arm], r=3.5, ring=0))
        svg.append(_text(lx + 11, ly, f"{_ARM_LABELS[arm]} retry", 9.5, fill=_INK_2))
        lx += 92
    svg.append(
        f'  <rect x="{lx}" y="{ly - 8:.1f}" width="12" height="9" fill="{band}" fill-opacity="0.8" />\n'
    )
    svg.append(_line(lx + 6, ly - 8, lx + 6, ly + 1, _INK_3, 1.2, "3,2"))
    svg.append(_text(lx + 17, ly, "first-try accepted triples (point and 95% CI)", 9.5, fill=_INK_2))

    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    ids = [rid for _, _, _, run_ids in _HEADLINE_RUNS for rid in run_ids]
    print(f"Generated {out_path} from {', '.join(ids)}")


# ---- Figure 9: where recall is lost (recall_ceiling.v1 of the B0 run) ------ #
_RECALL_RUN = "run_2026_09_21_dc7bbb"


def render_fig9_recall_funnel(out_path: Path) -> None:
    """Figure 9: the 1,161 scored dev relations as one stacked bar per matcher.

    Segments: matched; missed with both entities in the kept triples (the only
    misses a retry could fix); one entity; neither. Contains is the lenient
    upper bound. A stacked bar is right here: the parts sum to a fixed whole.
    """
    path = RUNS_DIR / _RECALL_RUN / "recall_ceiling.json"
    if not path.exists():
        print(f"Figure 9 skipped: {path} missing.")
        return
    with open(path, encoding="utf-8") as f:
        matchers = json.load(f)["matchers"]

    width, height = 360, 156
    x0, x1 = 64, 352
    seg_colors = {
        "matched": _INK,
        "both_extracted": _ARM_COLORS["targeted"],
        "one_extracted": "#9ca3af",
        "neither_extracted": "#e5e7eb",
    }
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]
    bars = (("exact", "Exact"), ("contains", "Contains"))
    y = 30
    for key, name in bars:
        m = matchers[key]
        total = m["n_relations"]
        parts = [("matched", m["n_matched"])] + [
            (seg, m["funnel"][seg]["n"]) for seg in ("both_extracted", "one_extracted", "neither_extracted")
        ]
        svg.append(_text(x0 - 6, y + 12, name, 10.5, "end", "bold", _INK))
        x = float(x0)
        for seg, n in parts:
            w = n / total * (x1 - x0)
            stroke = ' stroke="#9ca3af" stroke-width="0.6"' if seg == "neither_extracted" else ""
            svg.append(
                f'  <rect x="{x:.1f}" y="{y}" width="{w:.1f}" height="16" '
                f'fill="{seg_colors[seg]}"{stroke} />\n'
            )
            # Count label: inside wide segments, above the narrow ones.
            if w > 30:
                fill = "#ffffff" if seg in ("matched",) else _INK
                svg.append(_text(x + w / 2, y + 11.5, f"{n:,}", 9.5, "middle", fill=fill))
            else:
                svg.append(_text(x + w / 2, y - 3, f"{n:,}", 9.5, "middle", "bold", seg_colors[seg]))
            x += w
        y += 44

    # Legend.
    legend = [
        ("matched", "matched by a kept triple"),
        ("both_extracted", "missed, both entities present (retry-fixable)"),
        ("one_extracted", "missed, one entity present"),
        ("neither_extracted", "missed, neither entity present"),
    ]
    ly = y - 8
    for i, (seg, text) in enumerate(legend):
        lx = x0
        yy = ly + i * 13
        stroke = ' stroke="#9ca3af" stroke-width="0.6"' if seg == "neither_extracted" else ""
        svg.append(
            f'  <rect x="{lx}" y="{yy - 8}" width="9" height="9" fill="{seg_colors[seg]}"{stroke} />\n'
        )
        svg.append(_text(lx + 13, yy, text, 9, fill=_INK_2))

    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    print(f"Generated {out_path} from {_RECALL_RUN}")


# ---- Figure 10: one failure through the three arms (static) ---------------- #
# PubMed 15991002, dev, t = 0. Triples, verdicts and token counts are copied
# from candidates.jsonl and trajectories.jsonl of run_2026_09_21_46af21
# (targeted), run_2026_09_23_8ef2d8 (random) and run_2026_09_23_3ba913
# (placebo); gold match from each run's vsh.json recoveries.
def render_fig10_worked_example(out_path: Path) -> None:
    width, height = 340, 328
    mono = "Courier New, monospace"
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]
    # First try and its rejection.
    svg.append(
        f'  <rect x="2" y="2" width="{width - 4}" height="86" rx="5" fill="#f3f4f6" '
        f'stroke="#4b5563" stroke-width="1" />\n'
    )
    svg.append(_text(10, 16, "First try (gpt-oss-120b), PubMed 15991002", 10.5, "start", "bold", _INK))
    svg.append(
        _text(10, 30, "“Nicotine antagonizes caffeine- but not pentylenetetrazole-", 9.5, style="italic")
    )
    svg.append(_text(10, 41, "induced anxiogenic effect in mice.”", 9.5, style="italic"))
    svg.append(
        _text(10, 57, "Nicotine (Drug) — antagonizes — anxiety (Disease)", 10, "start", "bold", _INK, mono)
    )
    svg.append(_text(10, 73, "Verifier rejects: RELATION_UNKNOWN", 10, "start", "bold", _REJECT))
    svg.append(
        _text(
            10,
            84,
            "“Relation \u2018antagonizes\u2019 is not defined in the schema constraints.”",
            9,
            fill=_INK_2,
        )
    )

    cards = [
        (
            "targeted",
            "Targeted",
            "told the reason and the ten allowed relations",
            "Nicotine — prevents — anxiety",
            "accepted on try 1; matches BioRED gold",
            "1,181 tokens",
        ),
        (
            "random",
            "Random",
            "told nothing; original request again at T = 0.7",
            "Nicotine — inhibits — caffeine-induced anxiety",
            "accepted on try 1; no exact gold match",
            "2,060 tokens",
        ),
        (
            "placebo",
            "Placebo",
            "told only “This triple was rejected.”",
            "Nicotine — blocked — anxiety  (\u00d73)",
            "rejected 3 times; try 3 also blanks a type",
            "3,300 tokens",
        ),
    ]
    # Three alternative retries of the same rejected triple: a tree from the
    # first-try box, not a chain (the arms are separate runs).
    trunk_x = 12
    y = 104
    card_h = 64
    svg.append(_line(trunk_x, 88, trunk_x, y + 2 * (card_h + 10) + card_h / 2, "#4b5563", 1.2))
    for arm, name, told, triple, verdict, tokens in cards:
        color = _ARM_COLORS[arm]
        mid = y + card_h / 2
        svg.append(_line(trunk_x, mid, 22, mid, "#4b5563", 1.2))
        svg.append(_arrowhead(27, mid, 1, 0, "#4b5563"))
        bx = 28
        svg.append(
            f'  <rect x="{bx}" y="{y}" width="{width - bx - 2}" height="{card_h}" rx="5" fill="#ffffff" '
            f'stroke="{color}" stroke-width="1.5" />\n'
        )
        svg.append(_marker(_ARM_SHAPES[arm], bx + 11, y + 12, color, r=4, ring=0))
        svg.append(_text(bx + 21, y + 16, f"{name} retry", 10.5, "start", "bold", _INK))
        svg.append(_text(width - 10, y + 16, tokens, 9.5, "end", fill=_INK_3))
        svg.append(_text(bx + 8, y + 30, told, 9.5, fill=_INK_2, style="italic"))
        svg.append(_text(bx + 8, y + 45, triple, 9.5, "start", "bold", _INK, mono))
        ok = arm != "placebo"
        svg.append(_text(bx + 8, y + 58, verdict, 9.5, "start", "bold", color if ok else _REJECT))
        y += card_h + 10
    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    print(f"Generated {out_path} from run_2026_09_21_46af21, run_2026_09_23_8ef2d8, run_2026_09_23_3ba913")


# ---- Verified semantic cache (paper reframe, 2026-12-08) ------------------- #
_METHOD_STYLE: dict[str, tuple[str, str, str]] = {
    # key in pairs_*.json -> (label, colour, marker). Shape carries identity too.
    "cosine>=0.85": ("Cosine ≥ 0.85 (plain cache)", "#be123c", "square"),
    "nli-zs>=0.5": ("NLI zero-shot", "#d97706", "diamond"),
    "nli-ft>=0.5": ("NLI fine-tuned (ours)", "#2563eb", "circle"),
}
_PAIR_ROWS: tuple[tuple[str, str], ...] = (
    ("same", "paraphrase (should pass)"),
    ("flip", "flipped relation"),
    ("negated", "negated"),
    ("reverse", "reversed direction"),
    ("swap", "swapped entity"),
    ("trap-trap", "trap vs. other trap"),
)


def render_fig11_trap_pass(
    out_path: Path, pairs_path: Path = RUNS_DIR / "semcache" / "pairs_final.json"
) -> None:
    """Figure 11: share of question pairs each method calls 'the same question', per pair type.

    A dot plot on a shared 0-100% axis: one row per pair type, one marker per method.
    The top row should be high; every other row should be at zero.
    """
    if not pairs_path.exists():
        print(f"Figure 11 skipped: {pairs_path} missing.")
        return
    rates = json.loads(pairs_path.read_text(encoding="utf-8"))["rates"]
    width, height = 360, 200
    x0, x1 = 128, 344
    top = 34
    row_h = 22

    def xpos(v: float) -> float:
        return x0 + v * (x1 - x0)

    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]
    bottom = top + row_h * (len(_PAIR_ROWS) - 1) + 10
    for tick in (0.0, 0.25, 0.5, 0.75, 1.0):
        svg.append(_line(xpos(tick), top - 10, xpos(tick), bottom, _GRID, 0.8))
        svg.append(_text(xpos(tick), bottom + 12, f"{int(tick * 100)}%", 9, "middle", fill=_INK_3))
    for i, (kind, label) in enumerate(_PAIR_ROWS):
        y = top + i * row_h
        if i == 1:
            svg.append(_line(x0 - 120, y - 11, x1, y - 11, "#9ca3af", 0.6, "3,2"))
        svg.append(_text(x0 - 8, y + 3.5, label, 9.5, "end", "bold" if i == 0 else "normal", _INK))
        for method, (_, color, shape) in _METHOD_STYLE.items():
            v = rates.get(method, {}).get(kind)
            if v is not None:
                svg.append(_marker(shape, xpos(v), y, color, 4.2))
    svg.append(
        _text((x0 + x1) / 2, bottom + 25, "share of pairs judged the same question", 9, "middle", fill=_INK_3)
    )
    lx = 8.0
    for _, (label, color, shape) in _METHOD_STYLE.items():
        svg.append(_marker(shape, lx + 4, 12, color, 4.0))
        svg.append(_text(lx + 12, 15.5, label, 9, fill=_INK))
        lx += 12 + len(label) * 4.9 + 12
    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    print(f"Wrote {out_path.name}")


def _box(x: float, y: float, w: float, h: float, title: str, sub: str = "", accent: str = _INK) -> str:
    out = (
        f'  <rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="4" '
        f'fill="#ffffff" stroke="{accent}" stroke-width="1.2" />\n'
    )
    out += _text(x + w / 2, y + (h / 2 if not sub else h / 2 - 3), title, 9.5, "middle", "bold", _INK)
    if sub:
        out += _text(x + w / 2, y + h / 2 + 9, sub, 8, "middle", fill=_INK_3)
    return out


def _arrow(x1: float, y1: float, x2: float, y2: float, color: str = _INK_2, label: str = "") -> str:
    length = max(((x2 - x1) ** 2 + (y2 - y1) ** 2) ** 0.5, 1e-6)
    dx, dy = (x2 - x1) / length, (y2 - y1) / length
    out = _line(x1, y1, x2 - 6 * dx, y2 - 6 * dy, color, 1.2) + _arrowhead(x2, y2, dx, dy, color)
    if label:
        out += _text((x1 + x2) / 2, (y1 + y2) / 2 - 4, label, 8, "middle", fill=color)
    return out


def render_fig12_system(out_path: Path) -> None:
    """Figure 12: the two live paths. Ask: cache check first, small reader on a miss,
    answer templated from verified facts. Ingest: small extractor, judges, targeted
    retry, Claude only for what is still failing; new facts retire cached answers."""
    blue, red, green = "#2563eb", _REJECT, "#059669"
    width, height = 720, 206
    svg = [
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
        f'font-family="system-ui, -apple-system, sans-serif">\n'
        f'  <rect width="{width}" height="{height}" fill="#ffffff" />\n'
    ]
    # Ask path (top row).
    svg.append(_text(8, 18, "ASK", 9, weight="bold", fill=_INK_3))
    y, h = 28, 40
    svg.append(_box(8, y, 70, h, "Question"))
    svg.append(_box(98, y, 112, h, "Candidates", "MiniLM cosine ≥ τ", _INK_3))
    svg.append(_box(230, y, 132, h, "Equivalence check", "two-way NLI, 70M", blue))
    svg.append(_box(400, y, 118, h, "Small reader", "Qwen3.5-4B → key", _INK_3))
    svg.append(_box(538, y, 174, h, "Answer from verified facts", "quoted evidence / not found", green))
    svg.append(_arrow(78, y + h / 2, 98, y + h / 2))
    svg.append(_arrow(210, y + h / 2, 230, y + h / 2))
    svg.append(_arrow(362, y + h / 2, 400, y + h / 2, red, "miss"))
    svg.append(_arrow(518, y + h / 2, 538, y + h / 2))
    # Hit path: over the top of the reader to the answer.
    svg.append(_line(296, y, 296, y - 12, blue, 1.2))
    svg.append(_line(296, y - 12, 625, y - 12, blue, 1.2))
    svg.append(_arrowhead(625, y, 0, 1, blue))
    svg.append(_line(625, y - 12, 625, y - 6, blue, 1.2))
    svg.append(_text(460, y - 15, "hit: serve the stored answer (no model call)", 8, "middle", fill=blue))
    # Store on miss.
    svg.append(_line(625, y + h, 625, y + h + 14, _INK_3, 1.0, "3,2"))
    svg.append(_line(625, y + h + 14, 296, y + h + 14, _INK_3, 1.0, "3,2"))
    svg.append(_line(296, y + h + 14, 296, y + h + 6, _INK_3, 1.0, "3,2"))
    svg.append(_arrowhead(296, y + h, 0, -1, _INK_3))
    svg.append(
        _text(460, y + h + 25, "store question, key, answer, entity versions", 8, "middle", fill=_INK_3)
    )
    # Ingest path (bottom row).
    y2 = 130
    svg.append(_text(8, y2 - 10, "INGEST", 9, weight="bold", fill=_INK_3))
    svg.append(_box(8, y2, 70, h, "Abstract"))
    svg.append(_box(98, y2, 112, h, "Small extractor", "Qwen3.5-4B / gpt-oss", _INK_3))
    svg.append(_box(230, y2, 132, h, "Judges", "NLI detector + schema", blue))
    svg.append(_box(400, y2, 118, h, "Targeted retry", "then Claude if failing", _INK_3))
    svg.append(_box(538, y2, 174, h, "Verified graph", "facts + evidence sentence", green))
    svg.append(_arrow(78, y2 + h / 2, 98, y2 + h / 2))
    svg.append(_arrow(210, y2 + h / 2, 230, y2 + h / 2))
    svg.append(_arrow(362, y2 + h / 2, 400, y2 + h / 2, red, "fail"))
    svg.append(_line(296, y2 + h, 296, y2 + h + 12, green, 1.2))
    svg.append(_line(296, y2 + h + 12, 625, y2 + h + 12, green, 1.2))
    svg.append(_line(625, y2 + h + 12, 625, y2 + h + 6, green, 1.2))
    svg.append(_arrowhead(625, y2 + h, 0, -1, green))
    svg.append(_text(460, y2 + h + 23, "pass", 8, "middle", fill=green))
    # A repaired triple goes back through the judges.
    svg.append(_line(459, y2, 459, y2 - 10, _INK_3, 1.0))
    svg.append(_line(459, y2 - 10, 330, y2 - 10, _INK_3, 1.0))
    svg.append(_line(330, y2 - 10, 330, y2 - 6, _INK_3, 1.0))
    svg.append(_arrowhead(330, y2, 0, 1, _INK_3))
    svg.append(_text(395, y2 - 13, "re-judge", 8, "middle", fill=_INK_3))
    # Graph feeds the answer step; new facts retire cached answers.
    svg.append(_line(690, y2, 690, y + h + 2, green, 1.2, "4,2"))
    svg.append(_arrowhead(690, y + h, 0, -1, green))
    svg.append(_text(684, 104, "new facts", 8, "end", fill=green))
    svg.append(_text(684, 113, "retire cache", 8, "end", fill=green))
    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    print(f"Wrote {out_path.name}")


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

    # Claude runs with the fine-tuned detector in the loop (pinned run ids)
    render_fig7_claude_f1(load_claude_runs(), FIGURES_DIR / "fig7_claude_f1.svg")

    # Headline, recall funnel and worked example (ACL revision)
    render_fig8_headline(load_headline(), FIGURES_DIR / "fig8_recovered_vs_correct.svg")
    render_fig9_recall_funnel(FIGURES_DIR / "fig9_recall_funnel.svg")
    render_fig10_worked_example(FIGURES_DIR / "fig10_worked_example.svg")

    # Verified semantic cache (reframe): pair-level trap pass rates and the system.
    render_fig11_trap_pass(FIGURES_DIR / "fig11_trap_pass.svg")
    render_fig12_system(FIGURES_DIR / "fig12_system.svg")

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
