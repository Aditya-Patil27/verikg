"""Semantic-cache benchmark: which cache serves wrong answers, and what each saves.

Two steps, so the slow model calls happen once:

    parse     read every benchmark question with one model -> runs/semcache/parsed_<name>.jsonl
    simulate  replay the questions in random orders through each cache -> runs/semcache/results.json

An answer is right when the key it was computed from equals the question's true
key (subject, relation, object, negation). On a cache hit that key is the stored
entry's key; on a miss it is this question's parse. So a cache can only add error
by serving a hit whose key differs: the near-miss traps measure exactly that.

    uv run python scripts/eval_semcache.py parse --model qwen4b
    uv run python scripts/eval_semcache.py simulate --parsers qwen4b oss20b haiku
"""

from __future__ import annotations

import argparse
import json
import random
import time
from collections import Counter, defaultdict
from collections.abc import Callable
from pathlib import Path
from typing import Any

import numpy as np

from verikg.qa.build import HAIKU, SMALL_MODELS, make_clients, research_grade_runs, seed_index
from verikg.qa.embed import MiniLMEmbedder
from verikg.qa.equiv import NLIEquivalence
from verikg.qa.keys import QueryKey
from verikg.qa.kg import FactIndex
from verikg.qa.parse import QuestionParser
from verikg.qa.semcache import Mode, SemanticCache, normalise_key

ROOT = Path("runs/semcache")
MODELS = {**SMALL_MODELS, "haiku": HAIKU}
TRAPS = ("flip", "reverse", "swap", "negated")


def tag(path: Path) -> str:
    """``queries.jsonl`` -> "" (dev), ``queries_test.jsonl`` -> "_test": keeps each set's files apart."""
    return path.stem.removeprefix("queries")


def load_queries(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def key_of(d: dict[str, Any] | None) -> QueryKey | None:
    if d is None:
        return None
    return QueryKey(d["subject"], d["relation"], d["object"], bool(d.get("negated", False)))


def cmd_parse(args: argparse.Namespace) -> None:
    queries = load_queries(args.queries)
    model = MODELS[args.model]
    clients = make_clients({model.provider}, Path("runs"), max_cost_usd=10.0)
    parser = QuestionParser(clients.by_provider, [model])
    out = ROOT / f"parsed{tag(args.queries)}_{args.model}.jsonl"
    done = (
        {json.loads(x)["i"] for x in out.read_text(encoding="utf-8").splitlines()} if out.exists() else set()
    )
    with out.open("a", encoding="utf-8") as fh:
        for i, q in enumerate(queries):
            if i in done:
                continue
            t0 = time.perf_counter()
            att = parser.parse(q["question"])[-1]
            ms = (time.perf_counter() - t0) * 1000
            row = {
                "i": i,
                "key": att.key.to_json() if att.key else None,
                "ms": round(ms, 1),
                "api": att.api_call,
            }
            fh.write(json.dumps(row) + "\n")
            fh.flush()
    print(f"{args.model}: parsed {len(queries)} -> {out}; {clients.meter.snapshot()}")


def embeddings(queries: list[dict[str, Any]], suffix: str) -> np.ndarray:
    path = ROOT / f"embeddings{suffix}_minilm.npy"
    if path.exists():
        mat = np.load(path)
        if len(mat) == len(queries):
            return mat
    emb = MiniLMEmbedder()
    rows: list[list[float]] = []
    for start in range(0, len(queries), 64):
        rows += emb.embed([q["question"] for q in queries[start : start + 64]])
    mat = np.asarray(rows, dtype=np.float32)
    np.save(path, mat)
    return mat


def replay(
    queries: list[dict[str, Any]],
    vecs: np.ndarray,
    parsed: list[QueryKey | None],
    parse_ms: list[float],
    index: FactIndex,
    mode: Mode | None,
    tau: float,
    order: list[int],
    equiv: Scorer | None = None,
    theta: float = 0.5,
) -> dict[str, Any]:
    """One pass in ``order``. ``mode=None`` is the no-cache baseline."""
    cache = SemanticCache(
        embedder=None,  # type: ignore[arg-type]
        mode=mode or Mode.EXACT,
        tau=tau,
        equiv=equiv,
        theta=theta,
    )
    c: Counter[str] = Counter()
    by_kind: dict[str, Counter[str]] = defaultdict(Counter)
    #: Per fact: [questions, right, hits, wrong hits]. Facts are the resampling unit for CIs.
    by_group: dict[int, list[int]] = defaultdict(lambda: [0, 0, 0, 0])
    lookup_ms: list[float] = []
    for i in order:
        q = queries[i]
        truth = key_of(q["truth"])
        assert truth is not None
        kind = q["kind"]
        hit = None
        if mode is not None:
            t0 = time.perf_counter()
            look = cache.lookup(q["question"], index, vector=list(vecs[i]))
            lookup_ms.append((time.perf_counter() - t0) * 1000)
            hit = look.entry if look.hit else None
        if hit is not None:
            used = hit.key
            c["hits"] += 1
            by_kind[kind]["hits"] += 1
            if used.canonical() != truth.canonical():
                c["wrong_hits"] += 1
                by_kind[kind]["wrong_hits"] += 1
        else:
            used = parsed[i]
            c["model_calls"] += 1
            c["model_ms"] += int(parse_ms[i])
            if used is not None and mode is not None:
                cache.put(q["question"], used, {}, index, vector=list(vecs[i]))
        right = used is not None and used.canonical() == truth.canonical()
        c["right"] += right
        by_kind[kind]["n"] += 1
        by_kind[kind]["right"] += right
        g = by_group[q["group"]]
        g[0] += 1
        g[1] += right
        g[2] += hit is not None
        g[3] += hit is not None and used.canonical() != truth.canonical()
    n = len(order)
    return {
        "n": n,
        "accuracy": c["right"] / n,
        "hit_rate": c["hits"] / n,
        "wrong_hit_rate": c["wrong_hits"] / max(c["hits"], 1),
        "wrong_answers_from_cache": c["wrong_hits"] / n,
        "model_calls": c["model_calls"],
        "model_seconds": c["model_ms"] / 1000,
        "lookup_ms_mean": float(np.mean(lookup_ms)) if lookup_ms else 0.0,
        "by_kind": {k: dict(v) for k, v in by_kind.items()},
        "by_group": dict(by_group),
    }


Scorer = Callable[[str, list[str]], list[float]]


def memo_scorer(model_id: str) -> Scorer:
    """Two-way NLI equivalence, memoised: the same pair recurs across orders and taus."""
    nli = NLIEquivalence(model_id)
    memo: dict[tuple[str, str], float] = {}

    def score(a: str, others: list[str]) -> list[float]:
        need = [b for b in dict.fromkeys(others) if (a, b) not in memo]
        if need:
            fwd = nli.entail([(a, b) for b in need])
            back = nli.entail([(b, a) for b in need])
            for b, x, y in zip(need, fwd, back, strict=True):
                memo[(a, b)] = memo[(b, a)] = min(x, y)
        return [memo[(a, b)] for b in others]

    return score


def mean_runs(runs: list[dict[str, Any]]) -> dict[str, Any]:
    keys = [k for k, v in runs[0].items() if isinstance(v, int | float)]
    out: dict[str, Any] = {k: float(np.mean([r[k] for r in runs])) for k in keys}
    kinds: dict[str, dict[str, float]] = {}
    for kind in runs[0]["by_kind"]:
        kinds[kind] = {
            m: float(np.mean([r["by_kind"].get(kind, {}).get(m, 0) for r in runs]))
            for m in ("n", "right", "hits", "wrong_hits")
        }
    out["by_kind"] = kinds
    out["n_orders"] = len(runs)
    out["ci95"] = fact_bootstrap(runs)
    return out


def fact_bootstrap(runs: list[dict[str, Any]], n_boot: int = 1000, seed: int = 0) -> dict[str, list[float]]:
    """95% intervals for accuracy, hit rate and wrong-hit rate, resampling facts.

    Each fact's counts are summed over all orders first, so one resample draws whole
    facts (all their questions, in every order), never single questions.
    """
    groups = sorted(runs[0]["by_group"])
    tot = np.array([[sum(r["by_group"][g][j] for r in runs) for j in range(4)] for g in groups], dtype=float)
    rng = np.random.default_rng(seed)
    stats: dict[str, list[float]] = {"accuracy": [], "hit_rate": [], "wrong_hit_rate": []}
    for _ in range(n_boot):
        s = tot[rng.integers(0, len(groups), len(groups))].sum(axis=0)
        stats["accuracy"].append(s[1] / s[0])
        stats["hit_rate"].append(s[2] / s[0])
        stats["wrong_hit_rate"].append(s[3] / max(s[2], 1.0))
    return {k: [float(np.percentile(v, 2.5)), float(np.percentile(v, 97.5))] for k, v in stats.items()}


def cmd_simulate(args: argparse.Namespace) -> None:
    queries = load_queries(args.queries)
    vecs = embeddings(queries, tag(args.queries))
    index = seed_index(research_grade_runs(Path("runs")))
    configs: list[tuple[str, Mode | None, float, str | None]] = [
        ("none", None, 0.0, None),
        ("exact", Mode.EXACT, 1.0, None),
    ]
    configs += [(f"plain@{t}", Mode.PLAIN, t, None) for t in args.taus]
    configs += [(f"key@{t}", Mode.KEY, t, None) for t in args.taus]
    scorers: dict[str, Scorer] = {}
    for spec in args.nli:
        name, _, model_id = spec.partition("=")
        scorers[name] = memo_scorer(model_id)
        configs += [(f"{name}@{t}", Mode.NLI, t, name) for t in args.taus]
    results: dict[str, Any] = {
        "n_questions": len(queries),
        "kinds": dict(Counter(q["kind"] for q in queries)),
    }
    for name in args.parsers:
        rows = [
            json.loads(x)
            for x in (ROOT / f"parsed{tag(args.queries)}_{name}.jsonl")
            .read_text(encoding="utf-8")
            .splitlines()
        ]
        by_i = {r["i"]: r for r in rows}
        raw = [key_of(by_i[i]["key"]) if i in by_i else None for i in range(len(queries))]
        parsed = [normalise_key(k, index) if k is not None else None for k in raw]
        ms = [by_i[i]["ms"] if i in by_i else 0.0 for i in range(len(queries))]
        per: dict[str, Any] = {}
        for label, mode, tau, scorer in configs:
            passes = []
            for seed in range(args.orders):
                order = list(range(len(queries)))
                random.Random(seed).shuffle(order)
                equiv = scorers[scorer] if scorer else None
                passes.append(replay(queries, vecs, parsed, ms, index, mode, tau, order, equiv, args.theta))
            per[label] = mean_runs(passes)
            r = per[label]
            print(
                f"{name:7s} {label:14s} acc {r['accuracy']:.3f}  hit {r['hit_rate']:.3f}  "
                f"wrong-hit {r['wrong_hit_rate']:.3f}  calls {r['model_calls']:.0f}  "
                f"model-s {r['model_seconds']:.0f}"
            )
        results[name] = per
    out = ROOT / f"results{tag(args.queries)}.json"
    out.write_text(json.dumps(results, indent=1), encoding="utf-8")
    print(f"wrote {out}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=Path, default=ROOT / "queries.jsonl")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("parse")
    p.add_argument("--model", choices=sorted(MODELS), required=True)
    s = sub.add_parser("simulate")
    s.add_argument("--parsers", nargs="+", default=["qwen4b"])
    s.add_argument("--taus", nargs="+", type=float, default=[0.8, 0.85, 0.9, 0.95])
    s.add_argument("--orders", type=int, default=5)
    s.add_argument(
        "--nli", nargs="*", default=[], help="name=model_id_or_path, e.g. nli-ft=data/equiv_out/xsmall-ft"
    )
    s.add_argument("--theta", type=float, default=0.5)
    args = ap.parse_args()
    {"parse": cmd_parse, "simulate": cmd_simulate}[args.cmd](args)


if __name__ == "__main__":
    main()
