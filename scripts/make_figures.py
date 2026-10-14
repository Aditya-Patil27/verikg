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

    width, height = 640, 380
    ml, mr, mt, mb = 70, 30, 50, 60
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
        f'  <text x="{width / 2}" y="28" font-size="14" font-weight="bold" '
        f'text-anchor="middle" fill="#111827">'
        f"Figure 3: Recall &amp; +rel F1 vs Retry Budget k</text>\n"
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
        f'  <text x="16" y="{mt + ch / 2}" font-size="12" fill="#4b5563" '
        f'text-anchor="middle" transform="rotate(-90,16,{mt + ch / 2})">%</text>\n'
    )
    # X-axis label
    svg.append(
        f'  <text x="{ml + cw / 2}" y="{height - 8}" font-size="12" fill="#4b5563" '
        f'text-anchor="middle">Retry budget k</text>\n'
    )
    # Y ticks
    for pct in range(0, int(y_max) + 2, 2):
        if pct > y_max:
            break
        y = y_pos(pct)
        svg.append(
            f'  <text x="{ml - 8}" y="{y + 4}" font-size="11"'
            f' text-anchor="end" fill="#4b5563">{pct}</text>\n'
            f'  <line x1="{ml}" y1="{y}" x2="{ml + cw}" y2="{y}"'
            f' stroke="#e5e7eb" stroke-dasharray="3,3" />\n'
        )
    # X ticks
    for k in ks:
        xp = x_pos(k)
        svg.append(
            f'  <text x="{xp}" y="{mt + ch + 20}" font-size="12"'
            f' text-anchor="middle" fill="#4b5563">{k}</text>\n'
        )

    # Plot lines for each arm
    for arm, data in sweeps.items():
        color = _ARM_COLORS[arm]
        label = _ARM_LABELS[arm]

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

    # Legend
    ly = height - 38
    lx = ml + 10
    for i, arm in enumerate(["targeted", "random", "placebo"]):
        color = _ARM_COLORS[arm]
        label = _ARM_LABELS[arm]
        ox = lx + i * 160
        svg.append(
            f'  <line x1="{ox}" y1="{ly}" x2="{ox + 20}" y2="{ly}" stroke="{color}" stroke-width="2" />\n'
            f'  <circle cx="{ox + 10}" cy="{ly}" r="3" fill="{color}" />\n'
            f'  <text x="{ox + 26}" y="{ly + 4}" font-size="11" fill="#374151">{label} R</text>\n'
        )
        svg.append(
            f'  <line x1="{ox}" y1="{ly + 14}" x2="{ox + 20}" y2="{ly + 14}" '
            f'stroke="{color}" stroke-width="2" stroke-dasharray="6,4" />\n'
            f'  <rect x="{ox + 7}" y="{ly + 11}" width="6" height="6" fill="{color}" />\n'
            f'  <text x="{ox + 26}" y="{ly + 18}" font-size="11" fill="#374151">{label} +rel F1</text>\n'
        )
    svg.append("</svg>\n")
    out_path.write_text("".join(svg), encoding="utf-8")
    run_ids = ", ".join(_K_SWEEP_RUNS.values())
    print(f"Generated {out_path} from {run_ids}")


def render_fig6_cost_per_recovered(sweeps: dict[str, dict[str, Any]], out_path: Path) -> None:
    """Figure 6: Tokens per recovered triple vs k per retry arm."""
    if not sweeps:
        return

    width, height = 560, 360
    ml, mr, mt, mb = 90, 30, 50, 55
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
        f'  <text x="{width / 2}" y="28" font-size="14" font-weight="bold" '
        f'text-anchor="middle" fill="#111827">'
        f"Figure 6: Cost per Recovered Triple vs k</text>\n"
    ]

    # Axes
    svg.append(
        f'  <line x1="{ml}" y1="{mt + ch}" x2="{ml + cw}"'
        f' y2="{mt + ch}" stroke="#9ca3af" stroke-width="1.5" />\n'
        f'  <line x1="{ml}" y1="{mt}" x2="{ml}"'
        f' y2="{mt + ch}" stroke="#9ca3af" stroke-width="1.5" />\n'
    )
    svg.append(
        f'  <text x="16" y="{mt + ch / 2}" font-size="11"'
        f' fill="#4b5563" text-anchor="middle"'
        f' transform="rotate(-90,16,{mt + ch / 2})">'
        f"tokens / recovered triple</text>\n"
    )
    svg.append(
        f'  <text x="{ml + cw / 2}" y="{height - 8}" font-size="12" fill="#4b5563" '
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
            f'  <text x="{ml - 8}" y="{y + 4}" font-size="10"'
            f' text-anchor="end" fill="#4b5563">{val:,}</text>\n'
            f'  <line x1="{ml}" y1="{y}" x2="{ml + cw}" y2="{y}"'
            f' stroke="#e5e7eb" stroke-dasharray="3,3" />\n'
        )
    # X ticks
    for k in ks:
        xp = x_pos(k)
        svg.append(
            f'  <text x="{xp}" y="{mt + ch + 18}" font-size="12"'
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
        ox = ml + cw - 140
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


def render_fig1_architecture(out_path: Path) -> None:
    """Figure 1: VeriKG system architecture — static diagram, no run data needed."""
    width, height = 720, 420
    box_w, box_h = 90, 40
    gap = 20

    # Colours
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
        f'  <text x="{width / 2}" y="28" font-size="14" font-weight="bold" '
        f'text-anchor="middle" fill="{text_color}">Figure 1: VeriKG Architecture</text>\n'
    ]

    # Define the arrow marker
    svg.append(
        "  <defs>\n"
        '    <marker id="arrowhead" markerWidth="8" markerHeight="6" refX="8" refY="3" orient="auto">\n'
        f'      <polygon points="0 0, 8 3, 0 6" fill="{arrow_color}" />\n'
        "    </marker>\n"
        "  </defs>\n"
    )

    # Pipeline boxes in a row
    stages = ["Ingest", "Extract", "Detect", "Verify", "Graph"]
    y_main = 100
    positions: dict[str, tuple[float, float]] = {}
    for i, stage in enumerate(stages):
        x = 60 + i * (box_w + gap + 20)
        positions[stage] = (x, y_main)
        svg.append(
            f'  <rect x="{x}" y="{y_main}" width="{box_w}" height="{box_h}" rx="6" '
            f'fill="{fill_main}" stroke="{stroke_main}" stroke-width="1.5" />\n'
            f'  <text x="{x + box_w / 2}" y="{y_main + box_h / 2 + 5}" font-size="12" '
            f'font-weight="600" text-anchor="middle" fill="{text_color}">{stage}</text>\n'
        )
        # Arrow to next
        if i < len(stages) - 1:
            ax = x + box_w
            svg.append(
                f'  <line x1="{ax + 3}" y1="{y_main + box_h / 2}"'
                f' x2="{ax + gap + 15}" y2="{y_main + box_h / 2}"'
                f' stroke="{arrow_color}" stroke-width="1.5"'
                f' marker-end="url(#arrowhead)" />\n'
            )

    # Retry loop: a box below "Verify" with feedback arrows
    retry_x = positions["Verify"][0] - 30
    retry_y = y_main + box_h + 70
    retry_w = box_w + 60
    retry_h = 120

    svg.append(
        f'  <rect x="{retry_x}" y="{retry_y}" width="{retry_w}" height="{retry_h}" rx="8" '
        f'fill="{fill_retry}" stroke="{stroke_retry}" stroke-width="1.5" stroke-dasharray="5,3" />\n'
        f'  <text x="{retry_x + retry_w / 2}" y="{retry_y + 20}" font-size="12" '
        f'font-weight="bold" text-anchor="middle" fill="{text_color}">Retry Loop</text>\n'
    )

    # Three arms inside the retry box
    arms_data = [("Targeted", "#2563eb"), ("Placebo", "#d97706"), ("Random", "#059669")]
    arm_y = retry_y + 35
    for i, (arm_name, arm_color) in enumerate(arms_data):
        arm_x = retry_x + 12 + i * (retry_w // 3)
        svg.append(
            f'  <rect x="{arm_x}" y="{arm_y}" width="{retry_w // 3 - 8}" height="28" rx="4" '
            f'fill="#ffffff" stroke="{arm_color}" stroke-width="1.2" />\n'
            f'  <text x="{arm_x + (retry_w // 3 - 8) / 2}" y="{arm_y + 18}" font-size="10" '
            f'text-anchor="middle" fill="{arm_color}">{arm_name}</text>\n'
        )

    # Arrow: Verify -> Retry (rejected)
    vx, vy = positions["Verify"]
    svg.append(
        f'  <line x1="{vx + box_w / 2}" y1="{vy + box_h}"'
        f' x2="{retry_x + retry_w / 2}" y2="{retry_y}"'
        f' stroke="{stroke_retry}" stroke-width="1.5"'
        f' marker-end="url(#arrowhead)" />\n'
        f'  <text x="{vx + box_w / 2 + 10}" y="{vy + box_h + 30}"'
        f' font-size="10" fill="#92400e">rejected</text>\n'
    )

    # Arrow: Retry -> Extract (re-extract)
    ex, ey = positions["Extract"]
    svg.append(
        f'  <path d="M {retry_x},{retry_y + retry_h / 2} '
        f"C {retry_x - 60},{retry_y + retry_h / 2} "
        f'{ex - 30},{ey + box_h + 40} {ex + box_w / 2},{ey + box_h}" '
        f'fill="none" stroke="{stroke_retry}" stroke-width="1.5" stroke-dasharray="5,3" '
        f'marker-end="url(#arrowhead)" />\n'
        f'  <text x="{ex - 30}" y="{ey + box_h + 55}" font-size="10" fill="#92400e">re-extract</text>\n'
    )

    # Four terminations below retry box
    terms = ["Accepted", "Budget\nexhausted", "No change", "Oscillation"]
    term_y = retry_y + retry_h + 30
    for i, term in enumerate(terms):
        tx = retry_x - 20 + i * (retry_w + 40) // 4
        lines = term.split("\n")
        svg.append(
            f'  <rect x="{tx}" y="{term_y}" width="{(retry_w + 40) // 4 - 8}" height="32" rx="4" '
            f'fill="#f3f4f6" stroke="#9ca3af" stroke-width="1" />\n'
        )
        if len(lines) == 1:
            svg.append(
                f'  <text x="{tx + (retry_w + 40) // 8 - 4}" y="{term_y + 20}" font-size="9" '
                f'text-anchor="middle" fill="#4b5563">{lines[0]}</text>\n'
            )
        else:
            svg.append(
                f'  <text x="{tx + (retry_w + 40) // 8 - 4}" y="{term_y + 14}" font-size="9" '
                f'text-anchor="middle" fill="#4b5563">{lines[0]}</text>\n'
                f'  <text x="{tx + (retry_w + 40) // 8 - 4}" y="{term_y + 26}" font-size="9" '
                f'text-anchor="middle" fill="#4b5563">{lines[1]}</text>\n'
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


if __name__ == "__main__":
    main()
