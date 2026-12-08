"""Pair-level check: how often does each method call a question pair "the same question"?

For every fact: base vs each paraphrase (should be same) and base/paraphrases vs
each trap (should be different), both orders. Methods: MiniLM cosine >= tau (what
plain semantic caches use) and two-way NLI entailment >= theta for each NLI model.

    uv run python scripts/eval_equiv_pairs.py runs/semcache/queries_test.jsonl \
        --nli nli-zs=cross-encoder/nli-deberta-v3-xsmall nli-ft=data/equiv_out/xsmall-ft
"""

from __future__ import annotations

import argparse
import collections
import itertools
import json
from pathlib import Path

import numpy as np

from verikg.qa.embed import MiniLMEmbedder
from verikg.qa.equiv import NLIEquivalence

SAME = ("base", "para1", "para2", "para3")
TRAPS = ("flip", "negated", "reverse", "swap")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("queries", type=Path)
    ap.add_argument("--nli", nargs="*", default=[])
    ap.add_argument("--taus", nargs="+", type=float, default=[0.85, 0.9])
    ap.add_argument("--theta", type=float, default=0.5)
    args = ap.parse_args()

    groups: dict[int, dict[str, str]] = collections.defaultdict(dict)
    for line in args.queries.read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        groups[q["group"]][q["kind"]] = q["question"]
    pairs: list[tuple[str, str, str]] = []
    for d in groups.values():
        same = [d[k] for k in SAME if k in d]
        pairs += [(a, b, "same") for a, b in itertools.combinations(same, 2)]
        pairs += [(a, d[t], t) for t in TRAPS if t in d for a in same]
        traps = [d[t] for t in TRAPS if t in d]
        pairs += [(a, b, "trap-trap") for a, b in itertools.combinations(traps, 2)]
    kinds = np.array([k for _, _, k in pairs])
    texts = sorted({t for a, b, _ in pairs for t in (a, b)})
    vec = dict(zip(texts, MiniLMEmbedder().embed(texts), strict=True))
    cos = np.array([float(np.dot(vec[a], vec[b])) for a, b, _ in pairs])

    rows: dict[str, np.ndarray] = {f"cosine>={t}": cos >= t for t in args.taus}
    for spec in args.nli:
        name, _, model_id = spec.partition("=")
        nli = NLIEquivalence(model_id)
        fwd = nli.entail([(a, b) for a, b, _ in pairs])
        back = nli.entail([(b, a) for a, b, _ in pairs])
        rows[f"{name}>={args.theta}"] = np.minimum(fwd, back) >= args.theta

    cols = ("same", *TRAPS, "trap-trap")
    print(f"{len(groups)} facts, {len(pairs)} pairs  |  share judged 'same question'")
    print(f"{'method':22s}" + "".join(f"{c:>10s}" for c in cols))
    out = {}
    for name, judged in rows.items():
        vals = {c: float(np.mean(judged[kinds == c])) for c in cols}
        out[name] = vals
        print(f"{name:22s}" + "".join(f"{vals[c]:10.3f}" for c in cols))
    dest = args.queries.with_name(args.queries.stem.replace("queries", "pairs") + ".json")
    dest.write_text(json.dumps({"n_facts": len(groups), "n_pairs": len(pairs), "rates": out}, indent=1))
    print(f"wrote {dest}")


if __name__ == "__main__":
    main()
