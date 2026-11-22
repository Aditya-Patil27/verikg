"""score_agreement.py — does agreement with independent resamples predict a correct repair?

Post-hoc, dev-only analysis (Future Work item "accept on agreement"). It makes no
LLM call: every sample is read back from the response cache.

**Samples.** The random arm re-asks the full extraction request at temperature
0.7 for every rejected triple. Each such retry response is an independent sample
of the extractor's output for that passage, drawn without any failure feedback.
For each passage we parse every random-arm retry response in the cache and keep
the set of entity pairs it states (subject and object surfaces under the
``exact`` normaliser of ``verikg.eval.pair_match``, unordered).

**Agreement.** A triple *agrees* when its entity pair occurs in at least one
random-arm sample of its passage. For a triple that itself came from a random
retry, the response it came from is left out, so a sample cannot agree with
itself. The signal never reads gold.

**Outcome.** For each arm's recovered triples (each chain's
``accepted_cand_id``), and for first-try accepted triples as a reference, the
exact gold-match rate among agreeing and non-agreeing triples, and their
difference. CIs: percentile bootstrap over passages with shared draws, as in
``score_vsh.py``. A triple on a passage with no random sample is counted under
``no_sample`` and left out of both rates.

usage: uv run python scripts/score_agreement.py --label oss20b_dev \\
           runs/<targeted> runs/<random> runs/<placebo> [--data data/biored] [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any

import orjson

from score_vsh import _load_trajectories, _matches_gold
from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate
from verikg.eval.pair_match import (
    CONFIDENCE,
    DEFAULT_RESAMPLES,
    MATCHERS,
    bootstrap_indices,
    percentile,
)
from verikg.extract.agent import _parse_triples
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceRelation

CACHE_ROOT = Path("runs/.cache")
NORMALIZE: Callable[[str], str] = MATCHERS["exact"][0]

Pair = frozenset[str]


def entity_pair(subject: str, obj: str) -> Pair:
    """Unordered, normalised entity pair; the unit the gold matcher scores."""
    return frozenset({NORMALIZE(subject), NORMALIZE(obj)})


def _cache_path(ref: str, root: Path) -> Path:
    digest = ref.removeprefix("cache:sha256:")
    return root / digest[:2] / digest[2:4] / f"{digest}.json"


def pairs_in_response(text: str) -> set[Pair]:
    """Entity pairs stated in one raw extraction response; empty if malformed."""
    items = _parse_triples(text) or []
    out: set[Pair] = set()
    for item in items:
        if not isinstance(item, dict):
            continue
        subj, obj = item.get("subject"), item.get("object")
        if not (isinstance(subj, dict) and isinstance(obj, dict)):
            continue
        s, o = subj.get("surface"), obj.get("surface")
        if isinstance(s, str) and isinstance(o, str) and s.strip() and o.strip():
            out.add(entity_pair(s, o))
    return out


def random_samples(chains: Iterable[dict[str, Any]], cache_root: Path) -> dict[str, dict[str, set[Pair]]]:
    """passage_id -> {response_ref: pairs} over every cached random-arm retry response."""
    samples: dict[str, dict[str, set[Pair]]] = defaultdict(dict)
    for ch in chains:
        for step in ch.get("steps", []):
            ref = step.get("response_ref")
            if not ref or ref in samples[ch["passage_id"]]:
                continue
            path = _cache_path(ref, cache_root)
            if not path.is_file():
                sys.exit(f"ERROR: cache entry missing for {ref} ({path})")
            text = orjson.loads(path.read_bytes())["response"].get("text") or ""
            samples[ch["passage_id"]][ref] = pairs_in_response(text)
    return samples


def agrees(cand: Candidate, samples: dict[str, set[Pair]]) -> bool | None:
    """True/False, or None when the passage has no sample other than the triple's own."""
    others = [pairs for ref, pairs in samples.items() if ref != cand.raw_response_ref]
    if not others:
        return None
    pair = entity_pair(cand.subject.surface, cand.object.surface)
    return any(pair in pairs for pairs in others)


def recovered(cands: Sequence[Candidate], chains: Iterable[dict[str, Any]]) -> list[Candidate]:
    """Each chain's accepted retry, once (same rule as score_vsh._tally)."""
    by_id = {c.cand_id: c for c in cands}
    out: list[Candidate] = []
    seen: set[str] = set()
    for ch in chains:
        acc = ch.get("accepted_cand_id")
        if acc and acc not in seen and acc in by_id:
            seen.add(acc)
            out.append(by_id[acc])
    return out


def first_try(cands: Sequence[Candidate], chains: Iterable[dict[str, Any]]) -> list[Candidate]:
    """Attempt-0 triples that never needed a chain."""
    roots = {ch["root_cand_id"] for ch in chains if ch.get("root_cand_id")}
    return [c for c in cands if c.attempt_index == 0 and c.cand_id not in roots]


def tally(
    triples: Iterable[Candidate],
    samples: dict[str, dict[str, set[Pair]]],
    gold: dict[str, list[ReferenceRelation]],
) -> dict[str, Counter[str]]:
    """Per-passage counts of agreeing / non-agreeing triples and their gold matches."""
    counts: dict[str, Counter[str]] = defaultdict(Counter)
    for c in triples:
        n = counts[c.passage_id]
        a = agrees(c, samples.get(c.passage_id, {}))
        if a is None:
            n["no_sample"] += 1
            continue
        hit = _matches_gold(c, gold.get(c.passage_id, []))
        key = "agree" if a else "disagree"
        n[key] += 1
        n[f"{key}_gold"] += hit
    return counts


def _rate(num: str, den: str) -> Callable[[Counter[str]], float | None]:
    return lambda c: c[num] / c[den] if c[den] else None


def _diff(c: Counter[str]) -> float | None:
    a, d = _rate("agree_gold", "agree")(c), _rate("disagree_gold", "disagree")(c)
    return None if a is None or d is None else a - d


STATS: dict[str, Callable[[Counter[str]], float | None]] = {
    "gold_if_agree": _rate("agree_gold", "agree"),
    "gold_if_disagree": _rate("disagree_gold", "disagree"),
    "diff": _diff,
    "agree_rate": lambda c: c["agree"] / (c["agree"] + c["disagree"]) if c["agree"] + c["disagree"] else None,
    "gold_kept": lambda c: (
        c["agree_gold"] / (c["agree_gold"] + c["disagree_gold"])
        if c["agree_gold"] + c["disagree_gold"]
        else None
    ),
}


def summarise(rows: Sequence[Counter[str]], draws: Sequence[Sequence[int]]) -> dict[str, Any]:
    """Counts, and point value + percentile CI for every stat, over shared passage draws."""
    total: Counter[str] = Counter()
    for r in rows:
        total.update(r)
    samples: dict[str, list[float]] = {k: [] for k in STATS}
    for draw in draws:
        drawn: Counter[str] = Counter()
        for i in draw:
            drawn.update(rows[i])
        for k, f in STATS.items():
            v = f(drawn)
            if v is not None:
                samples[k].append(v)
    alpha = (1 - CONFIDENCE) / 2
    out: dict[str, Any] = {"counts": {k: total[k] for k in sorted(total)}}
    for k, f in STATS.items():
        vals = sorted(samples[k])
        out[k] = {
            "value": f(total),
            "ci_low": percentile(vals, alpha) if vals else None,
            "ci_high": percentile(vals, 1 - alpha) if vals else None,
        }
    return out


def _load_run(run: Path) -> tuple[dict[str, Any], list[Candidate], list[dict[str, Any]]]:
    cfg = orjson.loads((run / "config.json").read_bytes())["config"]
    cands = [c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]
    return cfg, cands, _load_trajectories(run)


def _pct(block: dict[str, Any]) -> str:
    if block["value"] is None:
        return "---"
    ci = (
        f" [{block['ci_low'] * 100:.0f}, {block['ci_high'] * 100:.0f}]" if block["ci_low"] is not None else ""
    )
    return f"{block['value'] * 100:.1f}{ci}"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument(
        "runs", type=Path, nargs="+", help="The targeted, random and placebo runs of one extractor."
    )
    parser.add_argument("--label", required=True)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--cache", type=Path, default=CACHE_ROOT)
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_path = Path("runs") / f"agreement_{args.label}.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    loaded = {run: _load_run(run) for run in args.runs}
    arms = {run: cfg.get("retry", {}).get("arm") for run, (cfg, _, _) in loaded.items()}
    random_runs = [r for r, a in arms.items() if a == "random"]
    if len(random_runs) != 1:
        sys.exit(f"ERROR: need exactly one random-arm run, got {arms}")
    splits = {cfg["run"]["split"] for cfg, _, _ in loaded.values()}
    if splits != {"dev"}:
        sys.exit(f"ERROR: dev runs only (test touches are used), got {splits}")
    seed = int(loaded[args.runs[0]][0]["run"]["seed"])

    samples = random_samples(loaded[random_runs[0]][2], args.cache)

    split_ids = orjson.loads((args.data / SPLITS_FILE).read_bytes())["dev"]
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (args.data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)
    passages = sorted(set(split_ids) | {c.passage_id for _, cands, _ in loaded.values() for c in cands})
    draws = bootstrap_indices(len(passages), DEFAULT_RESAMPLES, seed)

    groups: dict[str, list[Candidate]] = {}
    for run, (_, cands, chains) in loaded.items():
        groups[f"recovered_{arms[run]}"] = recovered(cands, chains)
    _, cands0, chains0 = loaded[args.runs[0]]
    groups["first_try"] = first_try(cands0, chains0)

    report: dict[str, Any] = {
        "metric": "agreement.v1",
        "label": args.label,
        "derived_from": [r.name for r in args.runs],
        "arms": {r.name: a for r, a in arms.items()},
        "split": "dev",
        "post_hoc": True,
        "note": (
            "Agreement = the triple's exact-normalised entity pair occurs in at least one random-arm "
            "retry response (T=0.7 full re-extraction) for its passage, excluding the triple's own "
            "response. Gold match = exact pair matcher. CIs: passage bootstrap, shared draws. "
            "See module docstring."
        ),
        "n_passages_with_samples": len(samples),
        "n_samples": sum(len(v) for v in samples.values()),
        "groups": {},
    }
    print(f"{args.label}: {report['n_samples']} random samples on {len(samples)} passages")
    print(
        f"{'group':<20} {'agree':>9} {'gold|agree':>18} {'gold|disagree':>18} "
        f"{'diff (pts)':>18} {'gold kept':>10}"
    )
    for name, triples in groups.items():
        counts = tally(triples, samples, gold)
        block = summarise([counts[p] for p in passages], draws)
        report["groups"][name] = block
        c = block["counts"]
        n = c.get("agree", 0) + c.get("disagree", 0)
        print(
            f"{name:<20} {c.get('agree', 0):>4}/{n:<4} {_pct(block['gold_if_agree']):>18} "
            f"{_pct(block['gold_if_disagree']):>18} {_pct(block['diff']):>18} {_pct(block['gold_kept']):>10}"
        )
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
