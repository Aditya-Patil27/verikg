"""score_cellgemma.py — Stage 1 gate: can CellGemma reproduce gold directions?

The verifier pilot only earns a place in the paper if an independent,
different-modality model recovers the direction of a Chemical-Gene relation
better than a trivial guess. This script measures that and nothing else. It
makes no API calls and starts no extraction run: it reads the Kaggle kernel's
raw output (scripts/kaggle/cellgemma/run_cellgemma.py) against the dev-split
gold claims the kernel's chemical list was built from.

Three outcomes per claim, never two:

    agree     the gene is called, in the gold direction
    disagree  the gene is called, in the opposite direction
    absent    the gene is not in the residual DEG list at all

``absent`` is not a contradiction. CellGemma reports a truncated ranked
residual, so silence means "no predicted change at this dose in this cell
line", which is a different statement from "no effect". Coverage is therefore
reported separately from agreement and the two are never multiplied together.

The bar is deliberately not 0.5. Gold is 49 up / 40 down, so a model that
answered "up" every time would score 55%; the always-majority baseline is
printed beside the agreement rate and the gate is read against it. A pass
also needs at least MIN_CALLS direction calls (fixed before the full run was
read), so a model that abstains on nearly everything cannot pass. CIs
resample passages, not claims, because claims from one abstract share a
chemical and an author's framing.

Known limits, to be carried into the paper rather than scored away: Tahoe
control cells are the A549 lung line at a fixed 0.5 uM dose, while BioRED
abstracts rarely state either; and BioRED "correlation" often concerns protein
level or activity, which need not track transcript.

usage: uv run python scripts/score_cellgemma.py <cellgemma_preds.jsonl> \
           [--claims scripts/kaggle/cellgemma/claims_final.json] [--json out.json]
"""

from __future__ import annotations

import argparse
import math
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

import orjson

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from verikg.eval.pair_match import bootstrap_indices, percentile

RESAMPLES = 2000
SEED = 20261203
CONFIDENCE = 0.95
# Fixed 2026-12-04, before the full 5-cell run was read: a pass needs at least
# this many direction calls. The 1-cell partial "passed" on 4/4 calls, which
# says nothing; ~30 calls at ~75% agreement is where the CI can clear ~0.55.
MIN_CALLS = 30
DEFAULT_CLAIMS = Path("scripts/kaggle/cellgemma/claims_final.json")


def binom_tail(k: int, n: int, p: float) -> float:
    """P(X >= k) for X ~ Binomial(n, p). Exact; n is small here."""
    if n == 0:
        return 1.0
    k = max(k, 0)
    return sum(math.comb(n, i) * p**i * (1 - p) ** (n - i) for i in range(k, n + 1))


def load_preds(path: Path) -> dict[str, list[dict[str, Any]]]:
    """chem_id -> one record per cell, each holding rank lookups."""
    by_chem: dict[str, list[dict[str, Any]]] = defaultdict(list)
    with path.open("rb") as fh:
        for line in fh:
            line = line.strip()
            if not line:
                continue
            rec = orjson.loads(line)
            by_chem[rec["chem_id"]].append(
                {
                    "cell_idx": rec["cell_idx"],
                    "up": {g: i for i, g in enumerate(rec["up"])},
                    "down": {g: i for i, g in enumerate(rec["down"])},
                    "n_up": len(rec["up"]),
                    "n_down": len(rec["down"]),
                    "n_new_tokens": rec.get("n_new_tokens"),
                    "n_unknown_tokens": rec.get("n_unknown_tokens"),
                }
            )
    return by_chem


def call_claim(cells: list[dict[str, Any]], gene: str) -> dict[str, Any]:
    """Majority direction for one gene across the cells run for its chemical."""
    votes = Counter()
    ranks: list[int] = []
    for cell in cells:
        if gene in cell["up"]:
            votes["up"] += 1
            ranks.append(cell["up"][gene])
        elif gene in cell["down"]:
            votes["down"] += 1
            ranks.append(cell["down"][gene])
    if not votes:
        call = "absent"
    elif votes["up"] == votes["down"]:
        call = "split"
    else:
        call = votes.most_common(1)[0][0]
    return {
        "call": call,
        "votes_up": votes["up"],
        "votes_down": votes["down"],
        "n_cells": len(cells),
        "mean_rank": (sum(ranks) / len(ranks)) if ranks else None,
    }


def score(claims: list[dict[str, Any]], by_chem: dict[str, list[dict[str, Any]]]) -> list[dict[str, Any]]:
    rows = []
    for claim in claims:
        cells = by_chem.get(claim["chem_id"], [])
        res = call_claim(cells, claim["gene_symbol"])
        if res["call"] in ("up", "down"):
            outcome = "agree" if res["call"] == claim["direction"] else "disagree"
        elif res["call"] == "split":
            outcome = "split"
        else:
            outcome = "absent"
        rows.append({**claim, **res, "outcome": outcome, "ran": bool(cells)})
    return rows


def rates(rows: list[dict[str, Any]]) -> dict[str, float | None]:
    n = len(rows)
    decided = [r for r in rows if r["outcome"] in ("agree", "disagree")]
    agree = sum(r["outcome"] == "agree" for r in decided)
    return {
        "coverage": (len(decided) / n) if n else None,
        "agreement": (agree / len(decided)) if decided else None,
        "n_claims": n,
        "n_decided": len(decided),
        "n_agree": agree,
    }


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("preds", type=Path, help="cellgemma_preds.jsonl from the Kaggle kernel")
    ap.add_argument("--claims", type=Path, default=DEFAULT_CLAIMS)
    ap.add_argument("--json", type=Path, default=None, help="write the full per-claim table here")
    args = ap.parse_args()

    claims = orjson.loads(args.claims.read_bytes())
    by_chem = load_preds(args.preds)
    rows = score(claims, by_chem)

    ran = [r for r in rows if r["ran"]]
    if len(ran) < len(rows):
        print(
            f"!! {len(rows) - len(ran)} of {len(rows)} claims have no generation "
            f"(kernel stopped early); scoring the {len(ran)} that ran"
        )
    rows = ran

    overall = rates(rows)
    counts = Counter(r["outcome"] for r in rows)
    cells_seen = sorted({c["cell_idx"] for cs in by_chem.values() for c in cs})

    print(f"\n{len(by_chem)} chemicals x {len(cells_seen)} cells -> {len(rows)} scorable claims")
    print("outcomes: " + "  ".join(f"{k}={counts[k]}" for k in ("agree", "disagree", "absent", "split")))

    if not overall["n_decided"]:
        print("\nno claim got a direction call: nothing to gate on. Stage 1 fails.")
        return 1

    # Baselines. The honest one is always-majority, not a coin flip.
    decided = [r for r in rows if r["outcome"] in ("agree", "disagree")]
    gold = Counter(r["direction"] for r in decided)
    majority = max(gold.values()) / len(decided)
    pred = Counter(r["call"] for r in decided)
    agree, n = overall["n_agree"], overall["n_decided"]

    print(f"\ncoverage   {overall['coverage']:.3f}  ({n}/{overall['n_claims']} claims got a call)")
    print(f"agreement  {overall['agreement']:.3f}  ({agree}/{n})")
    print(
        f"baselines  coin flip 0.500 | always-majority {majority:.3f} "
        f"(gold {gold['up']} up / {gold['down']} down)"
    )
    print(f"model calls {pred['up']} up / {pred['down']} down")
    print(f"p(>= observed | coin flip)       {binom_tail(agree, n, 0.5):.4g}")
    print(f"p(>= observed | always-majority) {binom_tail(agree, n, majority):.4g}")

    # Bootstrap over passages, so claims sharing an abstract move together.
    passages = sorted({r["passage_id"] for r in rows})
    per_passage = {p: [r for r in rows if r["passage_id"] == p] for p in passages}
    draws = bootstrap_indices(len(passages), RESAMPLES, SEED)
    samples: dict[str, list[float]] = {"coverage": [], "agreement": []}
    for draw in draws:
        drawn = [r for i in draw for r in per_passage[passages[i]]]
        for key, value in rates(drawn).items():
            if key in samples and value is not None:
                samples[key].append(value)
    alpha = (1 - CONFIDENCE) / 2
    print()
    for key in ("coverage", "agreement"):
        vals = sorted(samples[key])
        if vals:
            print(
                f"{key:<10} {overall[key]:.3f}  95% CI [{percentile(vals, alpha):.3f}, "
                f"{percentile(vals, 1 - alpha):.3f}]  "
                f"({len(vals)} resamples over {len(passages)} passages)"
            )

    # Does the model do better on the directions it calls more confidently?
    for label in ("agree", "disagree"):
        ranked = [r["mean_rank"] for r in rows if r["outcome"] == label and r["mean_rank"] is not None]
        if ranked:
            print(f"mean rank of {label:<9} {sum(ranked) / len(ranked):7.1f}  (n={len(ranked)})")

    # Asymmetry check: a model that only ever says "down" can still look fine overall.
    print()
    for direction in ("up", "down"):
        sub = [r for r in rows if r["direction"] == direction]
        sub_rates = rates(sub)
        if sub_rates["n_decided"]:
            print(
                f"gold {direction:<5} coverage {sub_rates['coverage']:.3f}  "
                f"agreement {sub_rates['agreement']:.3f}  "
                f"({sub_rates['n_agree']}/{sub_rates['n_decided']})"
            )
        else:
            print(f"gold {direction:<5} coverage 0.000  no calls")

    low = percentile(sorted(samples["agreement"]), alpha) if samples["agreement"] else 0.0
    enough = n >= MIN_CALLS
    verdict = "PASS" if (enough and low > majority) else "FAIL"
    print(
        f"\ngate: {verdict} -- agreement CI low {low:.3f} vs always-majority {majority:.3f}; "
        f"calls {n} vs minimum {MIN_CALLS}"
    )
    if not enough:
        print(
            "Too few direction calls: the model abstains on most claims, so agreement "
            "cannot be trusted whatever its value."
        )
    elif verdict == "FAIL":
        print("Stage 1 does not clear the trivial baseline; keep the Future Work sentence only.")

    if args.json:
        args.json.write_bytes(
            orjson.dumps(
                {
                    "overall": overall,
                    "counts": counts,
                    "majority_baseline": majority,
                    "verdict": verdict,
                    "claims": rows,
                },
                option=orjson.OPT_INDENT_2,
            )
        )
        print(f"wrote {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
