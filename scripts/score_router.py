"""score_router.py — per-reason router evaluation across the three retry arms.

The targeted, random and placebo arms ran on the same split with the same
cached attempt-0 extraction and the same judges, so they retried the same
rejected candidates. This script lines those failures up across the three runs
and asks: which arm recovers which failure, and would sending each root reason
to its best arm beat running one arm for everything?

``cand_id`` hashes the run_id, so a root has a different id in every run. Roots
are matched by content instead (``KEY_FIELDS``: passage, subject / predicate /
object surface, entity types, span offsets). The script refuses to run unless
every arm has exactly the same roots with the same root reasons.

The output (metric ``router.v1``) holds:

* ``failures``: one row per root failure — which arms recovered it.
* ``overlap``: recovered by each arm, by each pair, by all three, the union.
* ``per_reason`` / ``policies``: the best arm per root reason, the router that
  sends each reason to it, each uniform arm (every failure to one arm), and the
  union (all three arms run). The router is chosen on the same failures it is
  scored on (in-sample oracle): an upper bound, not a validated policy.
* ``markov``: per arm, step transitions from the reason a retry was conditioned
  on to what came back (a new reason, ACCEPTED or NO_CANDIDATE), and how each
  chain was absorbed (accepted / not accepted).
* ``held_out`` (with ``--policy-from``): a router chosen on another split,
  scored here on the failures whose root reason it covers, against each
  uniform arm on the same failures (exact McNemar). Null without the option.

Tokens are the recorded usage of every retry step, cached or not — the same
count k_sweep.json and results.json use. Gold-matching recoveries are summed
from each run's regressions.json; gold is never read here (ADR-007).

usage: uv run python scripts/score_router.py [--targeted runs/<id>] [--random runs/<id>]
       [--placebo runs/<id>] [--out runs/router.json] [--force] [--policy-from runs/router.json]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate

ARMS = ("targeted", "random", "placebo")

#: The three threshold-0.0 dev runs.
DEFAULT_RUNS = {
    "targeted": Path("runs/run_2026_09_21_46af21"),
    "random": Path("runs/run_2026_09_23_8ef2d8"),
    "placebo": Path("runs/run_2026_09_23_3ba913"),
}

#: Config fields the runs must agree on for the arms to be comparable.
SHARED_CONFIG = (
    ("run", "split"),
    ("llm", "model_id"),
    ("extract", "prompt"),
    ("detect", "threshold"),
    ("retry", "budget"),
)

#: What a root candidate is matched on across runs (see ``_root_key``).
KEY_FIELDS = (
    "passage_id",
    "subject",
    "subject_type",
    "predicate",
    "object",
    "object_type",
    "span_start",
    "span_end",
)

ACCEPTED = "ACCEPTED"
NO_CANDIDATE = "NO_CANDIDATE"


def _load_chains(run_dir: Path) -> list[dict[str, Any]]:
    """Load and return every chain record from trajectories.jsonl."""
    chains: list[dict[str, Any]] = []
    with (run_dir / "trajectories.jsonl").open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                chains.append(orjson.loads(line))
    return chains


def _cfg(cfg: dict[str, Any], path: tuple[str, ...]) -> Any:
    """Read a nested config value, None if any level is missing."""
    node: Any = cfg
    for part in path:
        node = node.get(part) if isinstance(node, dict) else None
    return node


def _root_key(c: Candidate) -> tuple[Any, ...]:
    """Content key for a candidate, in ``KEY_FIELDS`` order."""
    return (
        c.passage_id,
        c.subject.surface,
        c.subject.type,
        c.predicate.surface,
        c.object.surface,
        c.object.type,
        c.span_start,
        c.span_end,
    )


def _chain_summary(chain: dict[str, Any]) -> dict[str, Any]:
    """One arm's outcome on one failure."""
    steps = chain.get("steps", [])
    accepted_at = next((int(s["attempt_index"]) for s in steps if s.get("decision") == "pass"), None)
    return {
        "root_cand_id": chain["root_cand_id"],
        "recovered": chain.get("accepted_cand_id") is not None,
        "accepted_at": accepted_at,
        "accepted_cand_id": chain.get("accepted_cand_id"),
        "termination": chain.get("termination"),
        "n_steps": len(steps),
        "tokens": sum(int(s.get("input_tokens", 0)) + int(s.get("output_tokens", 0)) for s in steps),
    }


def _match_failures(
    arms: dict[str, tuple[list[Candidate], list[dict[str, Any]]]],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Line up each arm's root failures by content key.

    ``arms`` maps arm -> (candidates, chains). Returns (rows, matching info).
    Raises ValueError unless every arm has the same roots with the same reasons.
    """
    roots: dict[str, dict[tuple[Any, ...], tuple[Candidate, dict[str, Any]]]] = {}
    attempt0: dict[str, Counter[tuple[Any, ...]]] = {}
    skipped: dict[str, int] = {}
    for arm, (cands, chains) in arms.items():
        by_id = {c.cand_id: c for c in cands}
        attempt0[arm] = Counter(_root_key(c) for c in cands if c.attempt_index == 0)
        roots[arm], skipped[arm] = {}, 0
        for chain in chains:
            root_id = chain.get("root_cand_id")
            if root_id is None:
                skipped[arm] += 1  # passage chain: no root candidate to match
                continue
            if root_id not in by_id:
                raise ValueError(f"{arm}: root {root_id} is not in candidates.jsonl")
            key = _root_key(by_id[root_id])
            if key in roots[arm]:
                raise ValueError(f"{arm}: two chains have the same root content {key}")
            roots[arm][key] = (by_id[root_id], chain)

    first, *rest = arms
    keys = set(roots[first])
    for arm in rest:
        if set(roots[arm]) != keys:
            n_diff = len(keys ^ set(roots[arm]))
            raise ValueError(f"root failures differ between {first} and {arm} ({n_diff} unmatched)")

    rows: list[dict[str, Any]] = []
    for key in sorted(keys, key=lambda k: tuple(str(x) for x in k)):
        reasons = {roots[arm][key][1].get("root_reason") for arm in arms}
        if len(reasons) != 1:
            raise ValueError(f"root reason differs across arms for {key}: {sorted(map(str, reasons))}")
        root = roots[first][key][0]
        per_arm = {arm: _chain_summary(roots[arm][key][1]) for arm in arms}
        rows.append(
            {
                "passage_id": root.passage_id,
                "subject": root.subject.surface,
                "predicate": root.predicate.surface,
                "object": root.object.surface,
                "root_reason": reasons.pop(),
                "recovered_by": [arm for arm in arms if per_arm[arm]["recovered"]],
                "arms": per_arm,
            }
        )
    rows.sort(key=lambda r: str(r["root_reason"]))  # stable: keeps key order within a reason

    # Evidence the attempt-0 extraction is shared, not just the roots.
    same_response = sum(1 for key in keys if len({roots[arm][key][0].raw_response_ref for arm in arms}) == 1)
    info = {
        "method": "content key over the root candidate; cand_id hashes the run_id so it cannot match",
        "key": list(KEY_FIELDS),
        "n_roots": {arm: len(roots[arm]) for arm in arms},
        "n_matched": len(keys),
        "same_root_reason": True,
        "n_same_raw_response_ref": same_response,
        "attempt0_identical": all(attempt0[arm] == attempt0[first] for arm in rest),
        "n_attempt0": {arm: sum(attempt0[arm].values()) for arm in arms},
        "n_passage_chains_skipped": skipped,
    }
    return rows, info


def _overlap(rows: list[dict[str, Any]], arms: tuple[str, ...]) -> dict[str, Any]:
    """Which failures each arm, each pair, and all arms recovered."""
    rec = {arm: {i for i, r in enumerate(rows) if r["arms"][arm]["recovered"]} for arm in arms}
    union = set().union(*rec.values())
    return {
        "n_failures": len(rows),
        "recovered": {arm: len(rec[arm]) for arm in arms},
        "both": {f"{a}&{b}": len(rec[a] & rec[b]) for i, a in enumerate(arms) for b in arms[i + 1 :]},
        "all": len(set.intersection(*rec.values())),
        "only": {a: len(rec[a] - set().union(*(rec[o] for o in arms if o != a))) for a in arms},
        "union": len(union),
        "none": len(rows) - len(union),
    }


def _per_reason(rows: list[dict[str, Any]], arms: tuple[str, ...]) -> dict[str, dict[str, Any]]:
    """Per root reason: failures, recoveries and tokens per arm, and the best arm."""
    out: dict[str, dict[str, Any]] = {}
    for reason in sorted({str(r["root_reason"]) for r in rows}):
        group = [r for r in rows if str(r["root_reason"]) == reason]
        recovered = {arm: sum(r["arms"][arm]["recovered"] for r in group) for arm in arms}
        tokens = {arm: sum(r["arms"][arm]["tokens"] for r in group) for arm in arms}
        # Most recoveries; a tie goes to fewer tokens, then to arm order.
        best = min(arms, key=lambda a: (-recovered[a], tokens[a], arms.index(a)))
        out[reason] = {
            "n_failures": len(group),
            "recovered": recovered,
            "tokens": tokens,
            "union": sum(1 for r in group if r["recovered_by"]),
            "best_arm": best,
        }
    return out


def _score_policy(
    rows: list[dict[str, Any]],
    assign: dict[str, str],
    gold: dict[str, dict[str, int]] | None,
) -> dict[str, Any]:
    """Recoveries and cost when each failure goes to the arm its root reason is assigned to.

    ``gold`` is arm -> reason -> gold-matching recoveries (from regressions.json).
    """
    chosen = [r["arms"][assign[str(r["root_reason"])]] for r in rows]
    n_rec = sum(c["recovered"] for c in chosen)
    tokens = sum(c["tokens"] for c in chosen)
    return {
        "assignment": assign,
        "n_failures": len(rows),
        "n_recovered": n_rec,
        "retry_calls": sum(c["n_steps"] for c in chosen),
        "tokens": tokens,
        "tokens_per_recovered": tokens / n_rec if n_rec else None,
        "n_recovered_matching_gold": (
            sum(gold[arm].get(reason, 0) for reason, arm in assign.items()) if gold is not None else None
        ),
    }


def _score_union(rows: list[dict[str, Any]], arms: tuple[str, ...]) -> dict[str, Any]:
    """Run every arm on every failure; a failure counts if any arm recovered it."""
    n_rec = sum(1 for r in rows if r["recovered_by"])
    tokens = sum(r["arms"][arm]["tokens"] for r in rows for arm in arms)
    return {
        "assignment": "all arms",
        "n_failures": len(rows),
        "n_recovered": n_rec,
        "retry_calls": sum(r["arms"][arm]["n_steps"] for r in rows for arm in arms),
        "tokens": tokens,
        "tokens_per_recovered": tokens / n_rec if n_rec else None,
        "n_recovered_matching_gold": None,  # needs per-failure gold, which regressions.json does not keep
    }


def _score_held_out(
    rows: list[dict[str, Any]],
    assign: dict[str, str],
    gold: dict[str, dict[str, int]] | None,
) -> dict[str, Any]:
    """Score a router chosen elsewhere on the failures whose root reason it covers.

    Each uniform arm is scored on the same failures, with an exact McNemar test
    of router vs that arm on per-failure recovery.
    """
    # score_paired imports from this module, so import it here, not at the top.
    from score_paired import mcnemar

    covered = [r for r in rows if str(r["root_reason"]) in assign]
    reasons = sorted({str(r["root_reason"]) for r in covered})
    # Only the reasons seen here, so the gold sum skips reasons this split never had.
    used = {reason: assign[reason] for reason in reasons}
    router = _score_policy(covered, used, gold)
    uniform = {arm: _score_policy(covered, dict.fromkeys(used, arm), gold) for arm in ARMS}
    return {
        "assignment": assign,
        "n_failures": len(rows),
        "n_covered": len(covered),
        "not_covered": dict(
            Counter(str(r["root_reason"]) for r in rows if str(r["root_reason"]) not in assign).most_common()
        ),
        "router": router,
        "uniform": uniform,
        "vs_uniform": {
            arm: mcnemar(
                (bool(r["arms"][used[str(r["root_reason"])]]["recovered"]), bool(r["arms"][arm]["recovered"]))
                for r in covered
            )
            for arm in ARMS
        },
    }


def _markov(chains: list[dict[str, Any]]) -> dict[str, Any]:
    """Step transitions and absorbing outcomes for one arm's chains.

    A step goes from the reason its retry was conditioned on (``triggering_reason``)
    to the reason its answer was rejected for, to ACCEPTED, to MALFORMED, or to
    NO_CANDIDATE (the model declined, or proposed nothing usable as a retry).
    """
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    rejected_for: Counter[str] = Counter()
    by_root: dict[str, Counter[str]] = defaultdict(Counter)
    terminations: Counter[str] = Counter()
    last_reason: Counter[str] = Counter()
    n_steps = 0
    for chain in chains:
        seen: set[str] = set()
        last = str(chain.get("root_reason"))
        for step in chain.get("steps", []):
            n_steps += 1
            if step.get("decision") == "pass":
                dst = ACCEPTED
            elif step.get("outcome") == "malformed":
                dst = "MALFORMED"
            else:
                dst = step.get("reason_code") or NO_CANDIDATE
            if dst not in (ACCEPTED, NO_CANDIDATE):
                seen.add(dst)
                last = dst
            counts[str(step.get("triggering_reason"))][dst] += 1
        rejected_for.update(seen)
        accepted = chain.get("accepted_cand_id") is not None
        by_root[str(chain.get("root_reason"))]["accepted" if accepted else "not_accepted"] += 1
        terminations[str(chain.get("termination"))] += 1
        if not accepted:
            last_reason[last] += 1

    transitions: dict[str, Any] = {}
    for src, row in sorted(counts.items()):
        total = sum(row.values())
        transitions[src] = {
            "n": total,
            "counts": dict(row.most_common()),
            "probs": {dst: n / total for dst, n in row.most_common()},
        }
    n_accepted = sum(c["accepted"] for c in by_root.values())
    return {
        "n_chains": len(chains),
        "n_steps": n_steps,
        "transitions": transitions,
        "chains_rejected_for": dict(rejected_for.most_common()),
        "absorbing": {
            "accepted": n_accepted,
            "not_accepted": len(chains) - n_accepted,
            "p_accepted": n_accepted / len(chains) if chains else None,
            "by_root_reason": {
                reason: {
                    "n": c["accepted"] + c["not_accepted"],
                    "accepted": c["accepted"],
                    "not_accepted": c["not_accepted"],
                    "p_accepted": c["accepted"] / (c["accepted"] + c["not_accepted"]),
                }
                for reason, c in sorted(by_root.items())
            },
            "terminations": dict(terminations.most_common()),
            "not_accepted_last_reason": dict(last_reason.most_common()),
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    for arm in ARMS:
        parser.add_argument(f"--{arm}", type=Path, default=DEFAULT_RUNS[arm], help=f"The {arm} run dir.")
    parser.add_argument("--out", type=Path, default=Path("runs/router.json"))
    parser.add_argument("--force", action="store_true", help="Overwrite an existing output file.")
    parser.add_argument(
        "--policy-from",
        type=Path,
        help="A router.json from another split: also score its router here, held out (key 'held_out').",
    )
    args = parser.parse_args()
    runs: dict[str, Path] = {arm: getattr(args, arm) for arm in ARMS}

    out_path = args.out
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    # Each run must be the arm it is passed as, and agree on everything else that matters.
    configs: dict[str, dict[str, Any]] = {}
    for arm, run in runs.items():
        if not (run / "trajectories.jsonl").is_file():
            sys.exit(f"{run}: no trajectories.jsonl — router evaluation requires retry runs")
        cfg = orjson.loads((run / "config.json").read_bytes())["config"]
        run_arm = _cfg(cfg, ("retry", "arm"))
        if run_arm != arm:
            sys.exit(f"{run}: config arm is {run_arm!r}, but it was passed as --{arm}")
        configs[arm] = cfg
    shared: dict[str, Any] = {}
    for path in SHARED_CONFIG:
        values = {arm: _cfg(configs[arm], path) for arm in ARMS}
        if len(set(values.values())) != 1:
            sys.exit(f"runs disagree on {'.'.join(path)}: {values}")
        shared[".".join(path)] = values[ARMS[0]]

    loaded: dict[str, tuple[list[Candidate], list[dict[str, Any]]]] = {}
    for arm, run in runs.items():
        cands = [
            c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)
        ]
        loaded[arm] = (cands, _load_chains(run))
    try:
        rows, matching = _match_failures(loaded)
    except ValueError as exc:
        sys.exit(f"cannot line up the arms: {exc}")

    by_reason = _per_reason(rows, ARMS)

    # Cross-check each arm against its own k_sweep.json (top k) and regressions.json, when present.
    checks: list[str] = []
    gold_by_arm: dict[str, dict[str, int]] = {}
    for arm, run in runs.items():
        n_rec = sum(r["arms"][arm]["recovered"] for r in rows)
        # k_sweep.json also counts the format repairs of skipped passage chains.
        passage_tokens = sum(
            int(s.get("input_tokens", 0)) + int(s.get("output_tokens", 0))
            for c in loaded[arm][1]
            if c.get("root_cand_id") is None
            for s in c.get("steps", [])
        )
        tokens = sum(r["arms"][arm]["tokens"] for r in rows) + passage_tokens
        ks_path = run / "k_sweep.json"
        if ks_path.is_file():
            sweep = orjson.loads(ks_path.read_bytes())["sweep"]
            top = sweep[max(sweep, key=int)]
            if (top["n_recovered"], top["total_tokens"]) != (n_rec, tokens):
                sys.exit(
                    f"ERROR: {arm} recovered={n_rec} tokens={tokens} != k_sweep.json "
                    f"k={top['k']} recovered={top['n_recovered']} tokens={top['total_tokens']}"
                )
            checks.append(f"{arm} k_sweep k={top['k']}")
        reg_path = run / "regressions.json"
        if reg_path.is_file():
            per = orjson.loads(reg_path.read_bytes())["per_reason"]
            for reason, block in by_reason.items():
                stats = per.get(reason, {})
                ours = (block["n_failures"], block["recovered"][arm])
                theirs = (stats.get("n_rejected_attempt0"), stats.get("n_recovered"))
                if ours != theirs:
                    sys.exit(
                        f"ERROR: {arm} {reason} (failures, recovered)={ours} != regressions.json {theirs}"
                    )
            gold_by_arm[arm] = {reason: int(s["n_recovered_matching_gold"]) for reason, s in per.items()}
            checks.append(f"{arm} regressions")
    # One arm without regressions.json leaves the gold column empty.
    gold = gold_by_arm if len(gold_by_arm) == len(ARMS) else None

    router = {reason: block["best_arm"] for reason, block in by_reason.items()}
    policies: dict[str, dict[str, Any]] = {
        f"uniform:{arm}": _score_policy(rows, dict.fromkeys(by_reason, arm), gold) for arm in ARMS
    }
    policies["router"] = _score_policy(rows, router, gold)
    policies["union"] = _score_union(rows, ARMS)
    held_out: dict[str, Any] | None = None
    if args.policy_from is not None:
        source = orjson.loads(args.policy_from.read_bytes())
        if source.get("split") == shared["run.split"]:
            sys.exit(
                f"{args.policy_from} was chosen on {source.get('split')!r} too; it would not be held out"
            )
        held_out = {
            "source": args.policy_from.name,
            "source_split": source.get("split"),
            **_score_held_out(rows, source["router"]["assignment"], gold),
        }
    router_vs_uniform = {
        arm: {
            "extra_recovered": policies["router"]["n_recovered"] - policies[f"uniform:{arm}"]["n_recovered"],
            "extra_tokens": policies["router"]["tokens"] - policies[f"uniform:{arm}"]["tokens"],
        }
        for arm in ARMS
    }

    n = len(rows)
    report: dict[str, Any] = {
        "metric": "router.v1",
        "derived_from": {arm: run.name for arm, run in runs.items()},
        "split": shared["run.split"],
        "shared_config": shared,
        "n_failures": n,
        "note": (
            "Per-reason router evaluation over the root failures the three arms share. The router "
            "sends each root reason to the arm that recovers the most of that reason's failures. It "
            f"is chosen on the same {shared['run.split']} failures it is scored on (in-sample oracle, "
            f"n={n}), so it is an upper bound on per-reason routing, not a validated policy; it needs "
            "a held-out split before it can be claimed. 'union' counts a failure recovered if any arm "
            "recovered it, at the cost of running all three arms. Roots are matched across runs by "
            "content (see 'matching'). Tokens are the recorded usage of every retry step, cached or "
            "not. Gold-matching recoveries are summed from each run's regressions.json; gold is not "
            "read here (ADR-007)."
        ),
        "matching": matching,
        "cross_checks": checks,
        "failures": rows,
        "overlap": _overlap(rows, ARMS),
        "per_reason": by_reason,
        "router": {
            "assignment": router,
            "selection": "per root reason, the arm with most recoveries; ties to fewer tokens, then order",
            "in_sample": True,
        },
        "policies": policies,
        "router_vs_uniform": router_vs_uniform,
        "held_out": held_out,
        "markov": {arm: _markov([c for c in loaded[arm][1] if c.get("root_cand_id")]) for arm in ARMS},
    }

    # Print summary
    print(f"router over {n} shared root failures: " + ", ".join(f"{a} {r.name}" for a, r in runs.items()))
    print(
        f"matched by content key: {matching['n_matched']} roots in every arm, same root reasons, "
        f"{matching['n_same_raw_response_ref']}/{n} share the attempt-0 response, "
        f"attempt-0 sets identical: {matching['attempt0_identical']}"
    )
    print(f"cross-checks passed: {', '.join(checks) if checks else 'none (no k_sweep / regressions files)'}")

    print(f"\n{'reason':<24} {'n':>3} {'T':>3} {'R':>3} {'P':>3} {'union':>5}  best")
    for reason, b in by_reason.items():
        rec = b["recovered"]
        print(
            f"{reason:<24} {b['n_failures']:>3} {rec['targeted']:>3} {rec['random']:>3} "
            f"{rec['placebo']:>3} {b['union']:>5}  {b['best_arm']}"
        )

    ov = report["overlap"]
    print(
        f"\noverlap: T={ov['recovered']['targeted']} R={ov['recovered']['random']} "
        f"P={ov['recovered']['placebo']} T&R={ov['both']['targeted&random']} all={ov['all']} "
        f"union={ov['union']} none={ov['none']}"
    )

    print(f"\n{'policy':<18} {'recov':>7} {'calls':>5} {'tokens':>8} {'tok/recov':>9} {'gold':>5}")
    for name, p in policies.items():
        tpr = f"{p['tokens_per_recovered']:9.0f}" if p["tokens_per_recovered"] is not None else f"{'---':>9}"
        g = p["n_recovered_matching_gold"]
        print(
            f"{name:<18} {p['n_recovered']:>3}/{p['n_failures']:<3} {p['retry_calls']:>5} "
            f"{p['tokens']:>8} {tpr} {g if g is not None else '---':>5}"
        )
    print(f"router = {router}; in-sample oracle on n={n}, an upper bound, not a validated policy")

    if held_out is not None:
        h = held_out
        print(
            f"\nheld out: router from {h['source']} ({h['source_split']}) = {h['assignment']}; "
            f"covers {h['n_covered']}/{h['n_failures']}, not covered {h['not_covered']}"
        )
        hr = h["router"]
        print(f"  {'router':<17} {hr['n_recovered']:>3}/{hr['n_failures']:<3} tokens {hr['tokens']}")
        for arm in ARMS:
            u, m = h["uniform"][arm], h["vs_uniform"][arm]
            print(
                f"  {'uniform:' + arm:<17} {u['n_recovered']:>3}/{u['n_failures']:<3} tokens {u['tokens']}  "
                f"router-only {m['a_only']}, {arm}-only {m['b_only']}, McNemar p={m['p_exact']:.4f}"
            )

    print("\nmarkov: top step transitions (from -> to: count, p) and chains rejected for each reason")
    for arm in ARMS:
        m = report["markov"][arm]
        flat = [
            (src, dst, t["counts"][dst], t["probs"][dst])
            for src, t in m["transitions"].items()
            for dst in t["counts"]
        ]
        flat.sort(key=lambda x: -x[2])
        print(f"  {arm} ({m['n_steps']} steps, {m['absorbing']['accepted']}/{m['n_chains']} accepted)")
        for src, dst, cnt, p in flat[:5]:
            print(f"    {src} -> {dst}: {cnt} ({p:.2f})")
        print(f"    rejected for: {m['chains_rejected_for']}")

    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"\nwrote {out_path}")


if __name__ == "__main__":
    main()
