"""score_edits.py — after the type-drop guard, where do the type-dropping repairs go?

Post-hoc, dev-only loophole audit of ``retry.forbid_type_drop``. It makes no LLM
call and reads only run files.

**Edit kinds.** Each accepted repair is compared with its chain's root (the
rejected first try): ``type_dropped`` (``score_vsh._type_dropped``),
``pair_changed`` (the exact-normalised, unordered entity pair differs),
``predicate_changed``, and ``to_generic`` (the predicate became
``associated_with``, the schema's least specific relation, from something
else). The kinds overlap. Each comes with its gold-match count (exact pair).

**Pairing.** The unguarded and guarded runs of one extractor share their
first tries through the response cache, so their chains have the same roots.
For every root whose unguarded repair dropped a type, the audit reports what
the guarded run did with the same root: declined, ran out of attempts, or
accepted a different edit, and whether that edit matches gold.

usage: uv run python scripts/score_edits.py --label oss20b_dev runs/<unguarded> runs/<guarded> [--force]
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import orjson

from score_agreement import _load_run, entity_pair
from score_vsh import _matches_gold, _type_dropped
from verikg.common.schemas import Candidate
from verikg.ingest.biored import REFERENCE_FILE, ReferenceRelation

GENERIC = "associated_with"
KINDS = ("type_dropped", "pair_changed", "predicate_changed", "to_generic")


def edit_kinds(repair: Candidate, root: Candidate) -> dict[str, bool]:
    """Which edits turned the rejected root into the accepted repair."""
    pred_changed = repair.predicate.surface.strip() != root.predicate.surface.strip()
    return {
        "type_dropped": _type_dropped(repair, root),
        "pair_changed": entity_pair(repair.subject.surface, repair.object.surface)
        != entity_pair(root.subject.surface, root.object.surface),
        "predicate_changed": pred_changed,
        "to_generic": pred_changed and repair.predicate.surface.strip() == GENERIC,
    }


Key = tuple[str, ...]


def root_key(c: Candidate) -> Key:
    """Run-independent identity of a first try (``cand_id`` hashes the run id)."""
    return (
        c.passage_id,
        c.raw_response_ref or "",
        c.subject.surface,
        c.subject.type or "",
        c.predicate.surface,
        c.object.surface,
        c.object.type or "",
    )


def outcomes(
    cands: Sequence[Candidate], chains: Sequence[Mapping[str, Any]]
) -> dict[Key, tuple[str, Candidate | None, Candidate | None]]:
    """root key -> (termination, root, accepted repair or None), candidate chains only.

    A triple stated twice in one answer gives two roots with the same content; the
    key ends in its occurrence number, in chain order, so both are kept.
    """
    by_id = {c.cand_id: c for c in cands}
    seen: Counter[Key] = Counter()
    out: dict[Key, tuple[str, Candidate | None, Candidate | None]] = {}
    for ch in chains:
        root = by_id.get(ch.get("root_cand_id") or "")
        if ch.get("kind") != "candidate" or root is None:
            continue
        key = root_key(root)
        seen[key] += 1
        acc = by_id.get(ch.get("accepted_cand_id") or "")
        out[(*key, str(seen[key]))] = (str(ch.get("termination")), root, acc)
    return out


def audit_run(
    outs: Mapping[Key, tuple[str, Candidate | None, Candidate | None]],
    gold: Mapping[str, list[ReferenceRelation]],
) -> dict[str, Any]:
    """Chain terminations, and per edit kind the accepted repairs and their gold matches."""
    terms: Counter[str] = Counter(t for t, _, _ in outs.values())
    kinds: Counter[str] = Counter()
    for _, root, rep in outs.values():
        if rep is None or root is None:
            continue
        hit = _matches_gold(rep, gold.get(rep.passage_id, []))
        kinds["accepted"] += 1
        kinds["accepted_gold"] += hit
        for k, v in edit_kinds(rep, root).items():
            kinds[k] += v
            kinds[f"{k}_gold"] += v and hit
    return {"terminations": dict(sorted(terms.items())), "edits": dict(sorted(kinds.items()))}


def follow_droppers(
    base: Mapping[Key, tuple[str, Candidate | None, Candidate | None]],
    guarded: Mapping[Key, tuple[str, Candidate | None, Candidate | None]],
    gold: Mapping[str, list[ReferenceRelation]],
) -> dict[str, Any]:
    """For roots whose unguarded repair dropped a type: the guarded run's outcome on the same root."""
    tally: Counter[str] = Counter()
    for key, (_, root, rep) in base.items():
        if rep is None or root is None or not _type_dropped(rep, root):
            continue
        tally["droppers"] += 1
        tally["droppers_gold"] += _matches_gold(rep, gold.get(rep.passage_id, []))
        if key not in guarded:
            tally["guarded_missing"] += 1
            continue
        term, groot, grep = guarded[key]
        if grep is None or groot is None:
            tally[f"guarded_{term}"] += 1
            continue
        kinds = edit_kinds(grep, groot)
        bucket = "guarded_accepted_" + ("pair_changed" if kinds["pair_changed"] else "pair_kept")
        tally[bucket] += 1
        tally[f"{bucket}_gold"] += _matches_gold(grep, gold.get(grep.passage_id, []))
        tally["guarded_accepted_to_generic"] += kinds["to_generic"]
    return dict(sorted(tally.items()))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("unguarded", type=Path)
    parser.add_argument("guarded", type=Path)
    parser.add_argument("--label", required=True)
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    out_path = Path("runs") / f"edits_{args.label}.json"
    if out_path.exists() and not args.force:
        sys.exit(f"{out_path} exists; pass --force to overwrite")

    loaded = {run: _load_run(run) for run in (args.unguarded, args.guarded)}
    for run, (cfg, _, _) in loaded.items():
        if cfg["run"]["split"] != "dev":
            sys.exit(f"ERROR: dev runs only (test touches are used): {run}")
    guard_flags = [bool(cfg.get("retry", {}).get("forbid_type_drop")) for cfg, _, _ in loaded.values()]
    if guard_flags != [False, True]:
        sys.exit(f"ERROR: expected an unguarded then a guarded run, got forbid_type_drop={guard_flags}")

    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (args.data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                gold[rel.passage_id].append(rel)

    outs = {run: outcomes(cands, chains) for run, (_, cands, chains) in loaded.items()}
    shared = set(outs[args.unguarded]) & set(outs[args.guarded])
    report: dict[str, Any] = {
        "metric": "edits.v1",
        "label": args.label,
        "derived_from": {"unguarded": args.unguarded.name, "guarded": args.guarded.name},
        "split": "dev",
        "post_hoc": True,
        "note": (
            "Edit kinds of each accepted repair against its chain's root; kinds overlap. "
            f"to_generic = predicate changed to {GENERIC}. Gold = exact pair matcher. "
            "followed_droppers: roots whose unguarded repair dropped a type, and the guarded "
            "run's outcome on the same root."
        ),
        "n_roots": {"unguarded": len(outs[args.unguarded]), "guarded": len(outs[args.guarded])},
        "n_shared_roots": len(shared),
        "unguarded": audit_run(outs[args.unguarded], gold),
        "guarded": audit_run(outs[args.guarded], gold),
        "followed_droppers": follow_droppers(outs[args.unguarded], outs[args.guarded], gold),
    }
    print(f"{args.label}: roots {report['n_roots']}, shared {len(shared)}")
    for side in ("unguarded", "guarded"):
        e = report[side]["edits"]
        kinds = ", ".join(f"{k} {e.get(k, 0)} ({e.get(f'{k}_gold', 0)} gold)" for k in KINDS)
        print(f"  {side:<9} terminations {report[side]['terminations']}")
        print(f"  {'':<9} accepted {e.get('accepted', 0)} ({e.get('accepted_gold', 0)} gold): {kinds}")
    print(f"  droppers followed: {report['followed_droppers']}")
    out_path.write_bytes(orjson.dumps(report, option=orjson.OPT_INDENT_2))
    print(f"wrote {out_path}")


if __name__ == "__main__":
    main()
