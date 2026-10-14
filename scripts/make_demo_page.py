"""make_demo_page.py — build frontend/demo.html, a self-contained review viewer.

Reads every ``runs/<run_id>/`` directory and inlines the numbers into
``frontend/demo.template.html``. No network, no build step, no server: the output
opens by double-click and works offline, which is what a live review demo needs.

The page is a convenience layer (FR-10.4) — the CLI stays authoritative. Nothing
here computes a metric; it renders what ``verikg eval`` already wrote.

usage: uv run python scripts/make_demo_page.py
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parents[1]
RUNS = ROOT / "runs"
OUT = ROOT / "frontend" / "demo.html"
TEMPLATE = ROOT / "frontend" / "demo.template.html"
PLACEHOLDER = "/*__VERIKG_DATA__*/"

#: Prompt versions whose numbers may be compared with one another. extract.v1 scores
#: about half of v2 (docs/MIDSEM_REVIEW_TALKING_POINTS.md), so a v1 run sitting in the
#: same table as a v2 run reads as a regression that never happened.
COMPARABLE_PROMPT = "prompts/extract.v2.md"


def _rows(path: Path) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    out = []
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            try:
                out.append(json.loads(line))
            except json.JSONDecodeError:
                continue
    return out


def _json(path: Path) -> dict[str, Any] | None:
    if not path.exists():
        return None
    try:
        data: dict[str, Any] = json.loads(path.read_text(encoding="utf-8"))
        return data
    except json.JSONDecodeError:
        return None


def load_run(d: Path) -> dict[str, Any] | None:
    record = _json(d / "config.json")
    if not record:
        return None
    cfg = record.get("config", {})
    retry = cfg.get("retry", {})
    cands = _rows(d / "candidates.jsonl")
    arm = retry.get("arm") if retry.get("enabled") else "none"
    return {
        "run_id": d.name,
        "arm": arm,
        "system": "B0" if arm == "none" else "A4-" + str(arm),
        "prompt": cfg.get("extract", {}).get("prompt", "?"),
        "threshold": cfg.get("detect", {}).get("threshold"),
        "detect_on": bool(cfg.get("detect", {}).get("enabled")),
        "verify_on": bool(cfg.get("verify", {}).get("enabled")),
        "split": cfg.get("run", {}).get("split", "?"),
        "created_at": record.get("created_at", ""),
        "passages": len({c["passage_id"] for c in cands if "passage_id" in c}),
        "results": _json(d / "results.json") or {},
        "eval": _json(d / "eval_pair_match.json"),
        "_dir": d,
        "_cands": cands,
    }


def verdicts_by_cand(run: dict[str, Any]) -> dict[str, list[dict[str, Any]]]:
    if "_vmap" not in run:
        vmap: dict[str, list[dict[str, Any]]] = {}
        for v in _rows(run["_dir"] / "verdicts.jsonl"):
            vmap.setdefault(v["cand_id"], []).append(v)
        run["_vmap"] = vmap
    cached: dict[str, list[dict[str, Any]]] = run["_vmap"]
    return cached


def metric_block(ev: dict[str, Any] | None, matcher: str) -> dict[str, Any] | None:
    """Pull one matcher's headline numbers out of an eval_pair_match.json."""
    if not ev:
        return None
    m = ev.get("matchers", {}).get(matcher)
    if not m:
        return None

    def val(key: str) -> dict[str, Any] | None:
        v = m.get(key)
        if not v:
            return None
        return {"value": v["value"], "lo": v.get("ci_low"), "hi": v.get("ci_high")}

    return {"precision": val("triple_precision"), "recall": val("relation_recall"), "f1": val("f1")}


def _fail(verdicts: list[dict[str, Any]]) -> dict[str, Any] | None:
    for v in verdicts:
        if v.get("decision") != "pass":
            return v
    return None


def node_id(surface: str) -> str:
    return " ".join(surface.lower().split())


def _stage(bad: dict[str, Any] | None) -> str | None:
    """Which judge rejected an attempt, or None when nothing did."""
    if not bad:
        return None
    return "detect" if bad["verifier_id"].startswith("detect.") else "verify"


def attempts_for(run: dict[str, Any], chain: dict[str, Any]) -> list[dict[str, Any]]:
    """Walk a retry chain into an ordered list of attempts, each with its verdicts."""
    by_id = {c["cand_id"]: c for c in run["_cands"]}
    vmap = verdicts_by_cand(run)
    ids = [chain["root_cand_id"]]
    ids += [s["cand_id"] for s in chain.get("steps", []) if s.get("cand_id")]

    out = []
    for cid in ids:
        c = by_id.get(cid)
        if not c:
            continue
        vs = vmap.get(cid, [])
        bad = _fail(vs)
        out.append(
            {
                "attempt": c.get("attempt_index"),
                "s": c["subject"]["surface"],
                "o": c["object"]["surface"],
                "st": c["subject"].get("type"),
                "ot": c["object"].get("type"),
                "pred": c["predicate"]["surface"],
                "ok": bool(vs) and bad is None,
                "stage": _stage(bad),
                "reason": bad.get("reason_code") if bad else None,
                "detail": bad.get("detail") if bad else None,
                "span": (c.get("span_text") or "")[:300],
            }
        )
    return out


def passage_graph(run: dict[str, Any], passage_id: str, focus: tuple[str, ...]) -> dict[str, Any]:
    """The whole passage as a graph: every first-try triple, and how it was judged.

    This is the view the panel sees — one abstract's extracted subgraph, with the
    edge under repair marked. Retries then act on that one edge in place.
    """
    vmap = verdicts_by_cand(run)
    nodes: dict[str, dict[str, Any]] = {}
    edges = []
    for c in run["_cands"]:
        if c.get("attempt_index") != 0 or c.get("passage_id") != passage_id:
            continue
        s, o = c["subject"]["surface"], c["object"]["surface"]
        for surface, typ in ((s, c["subject"].get("type")), (o, c["object"].get("type"))):
            n = nodes.setdefault(node_id(surface), {"id": node_id(surface), "label": surface, "type": typ})
            if not n.get("type") and typ:
                n["type"] = typ
        vs = vmap.get(c["cand_id"], [])
        bad = _fail(vs)
        key = (passage_id, s.lower(), c["predicate"]["surface"].lower(), o.lower())
        edges.append(
            {
                "s": node_id(s),
                "o": node_id(o),
                "pred": c["predicate"]["surface"],
                "ok": bool(vs) and bad is None,
                "reason": bad.get("reason_code") if bad else None,
                "focus": key == focus,
            }
        )
    return {"nodes": list(nodes.values()), "edges": edges}


def chain_index(run: dict[str, Any]) -> dict[tuple[str, ...], dict[str, Any]]:
    """Key every retry chain by its root triple, so arms can be matched across runs.

    cand_id hashes fold in config_hash, so they never match between two runs — the
    surface triple is the only stable join key.
    """
    by_id = {c["cand_id"]: c for c in run["_cands"]}
    out: dict[tuple[str, ...], dict[str, Any]] = {}
    for t in _rows(run["_dir"] / "trajectories.jsonl"):
        c = by_id.get(t.get("root_cand_id"))
        if not c:
            continue
        key = (
            c["passage_id"],
            c["subject"]["surface"].lower(),
            c["predicate"]["surface"].lower(),
            c["object"]["surface"].lower(),
        )
        out[key] = t
    return out


def build_pairs(targeted: dict[str, Any], random_run: dict[str, Any]) -> list[dict[str, Any]]:
    """Every triple both arms had to repair, with each arm's attempts and the graph."""
    tg, rd = chain_index(targeted), chain_index(random_run)
    pairs: list[dict[str, Any]] = []
    for key in sorted(set(tg) & set(rd)):
        t, r = tg[key], rd[key]
        t_ok = t.get("disposition") == "accepted"
        r_ok = r.get("disposition") == "accepted"
        if t_ok and not r_ok:
            outcome = "targeted_only"
        elif r_ok and not t_ok:
            outcome = "random_only"
        elif t_ok:
            outcome = "both"
        else:
            outcome = "neither"
        pairs.append(
            {
                "pmid": key[0].split(":")[2] if key[0].count(":") >= 2 else key[0],
                "triple": {"s": key[1], "pred": key[2], "o": key[3]},
                "reason": t.get("root_reason"),
                "outcome": outcome,
                "graph": passage_graph(targeted, key[0], key),
                "targeted": {"disposition": t.get("disposition"), "steps": attempts_for(targeted, t)},
                "random": {"disposition": r.get("disposition"), "steps": attempts_for(random_run, r)},
            }
        )

    # Relation-name failures lead each group: they are the cleanest illustration of
    # what a reason code buys, and the one category where targeting measurably wins.
    # Richer graphs first, so the scene the room opens on is worth drawing.
    rank = {"targeted_only": 0, "neither": 1, "both": 2, "random_only": 3}
    reason_rank = {"RELATION_UNKNOWN": 0, "RANGE_VIOLATION": 1, "NO_SPAN_SUPPORT": 2}
    pairs.sort(
        key=lambda p: (
            rank.get(p["outcome"], 9),
            reason_rank.get(p["reason"] or "", 8),
            -len(p["graph"]["edges"]),
            len(p["targeted"]["steps"]),
        )
    )
    return pairs


def pick_pair(runs: list[dict[str, Any]]) -> tuple[Any, Any]:
    """The most complete targeted/random pair sharing a prompt, threshold and split.

    Auto-selects, so re-running this script once the pending control arm lands swaps
    the viewer onto the tuned-threshold comparison with no code change.
    """
    best = None
    for t in runs:
        if t["arm"] != "targeted":
            continue
        for r in runs:
            if r["arm"] != "random":
                continue
            if (t["prompt"], t["threshold"], t["split"]) != (r["prompt"], r["threshold"], r["split"]):
                continue
            score = min(t["passages"], r["passages"])
            if best is None or score > best[0]:
                best = (score, t, r)
    return (best[1], best[2]) if best else (None, None)


def main() -> None:
    dirs = [d for d in sorted(RUNS.iterdir()) if d.is_dir() and not d.name.startswith(".")]
    runs = [r for r in (load_run(d) for d in dirs) if r]
    dev = [r for r in runs if r["split"] == "dev" and r["eval"]]

    table = []
    for r in sorted(dev, key=lambda x: x["created_at"]):
        ev = r["eval"] or {}
        table.append(
            {
                "run_id": r["run_id"],
                "system": r["system"],
                "prompt": "v2" if r["prompt"] == COMPARABLE_PROMPT else "v1",
                "threshold": r["threshold"] if r["detect_on"] else None,
                "detect_on": r["detect_on"],
                "comparable": r["prompt"] == COMPARABLE_PROMPT,
                "candidates": ev.get("n_candidates"),
                "exact": metric_block(r["eval"], "exact"),
                "exact_rel": metric_block(r["eval"], "exact+rel"),
            }
        )

    targeted, random_run = pick_pair([r for r in runs if r["split"] == "dev"])
    pairs = build_pairs(targeted, random_run) if targeted and random_run else []

    reasons: dict[str, dict[str, int]] = {}
    for p in pairs:
        slot = reasons.setdefault(p["reason"] or "UNKNOWN", {"total": 0, "targeted": 0, "random": 0})
        slot["total"] += 1
        if p["targeted"]["disposition"] == "accepted":
            slot["targeted"] += 1
        if p["random"]["disposition"] == "accepted":
            slot["random"] += 1

    pair_context = None
    if targeted and random_run:
        pair_context = {
            "targeted": targeted["run_id"],
            "random": random_run["run_id"],
            "prompt": "v2" if targeted["prompt"] == COMPARABLE_PROMPT else "v1",
            "threshold": targeted["threshold"],
            "passages": min(targeted["passages"], random_run["passages"]),
        }

    data = {
        "generated_at": datetime.now(UTC).strftime("%Y-%m-%d %H:%M UTC"),
        "table": table,
        "pairs": pairs,
        "reasons": reasons,
        "pair_context": pair_context,
        "metric": (dev[0]["eval"] or {}).get("metric") if dev else None,
    }

    template = TEMPLATE.read_text(encoding="utf-8")
    if PLACEHOLDER not in template:
        raise SystemExit(str(TEMPLATE) + ": missing " + PLACEHOLDER + " placeholder")
    # A verifier detail string containing "</script>" would close the tag early and
    # blank the page. JSON reads \/ as /, so this is invisible to the parser.
    blob = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    OUT.write_text(template.replace(PLACEHOLDER, blob), encoding="utf-8")

    print("wrote " + str(OUT.relative_to(ROOT)) + " (" + str(OUT.stat().st_size // 1024) + " KB)")
    print("  " + str(len(table)) + " scored dev runs, " + str(len(pairs)) + " paired retry chains")
    if pairs:
        top = pairs[0]
        print(
            "  opening scene: pmid "
            + top["pmid"]
            + " — "
            + top["triple"]["s"]
            + " ["
            + top["triple"]["pred"]
            + "] "
            + top["triple"]["o"]
            + "  ("
            + str(len(top["graph"]["nodes"]))
            + " entities, "
            + str(len(top["graph"]["edges"]))
            + " triples)"
        )
    if pair_context:
        print("  arms: " + pair_context["targeted"] + " vs " + pair_context["random"])


if __name__ == "__main__":
    main()
