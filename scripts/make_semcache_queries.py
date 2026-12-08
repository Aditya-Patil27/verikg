"""Build the semantic-cache benchmark: questions about verified facts, paraphrases, and near-miss traps.

For each sampled fact one model call writes natural questions; the ground-truth
QueryKey of every question is fixed by construction, not by the model:

* ``base``, ``para1..3`` ask the fact itself (same key);
* ``flip`` asks the opposite relation (increases <-> decreases, ...);
* ``reverse`` swaps subject and object (asymmetric relations only);
* ``swap`` replaces the object with another entity of the graph;
* ``negated`` asks whether the fact does NOT hold.

Usage: uv run python scripts/make_semcache_queries.py --n 150 --out runs/semcache/queries.jsonl
"""

from __future__ import annotations

import argparse
import json
import random
import re
from pathlib import Path

from verikg.common.llm_types import LLMRequest
from verikg.qa.build import make_clients, research_grade_runs, seed_index
from verikg.qa.keys import SYMMETRIC, QueryKey
from verikg.qa.kg import Fact, entity_key
from verikg.qa.service import OPPOSITE

MODEL = "claude-sonnet-5-5"

PROMPT = """You write test questions for a biomedical question-answering system.

Fact: "{s}" {rel} "{o}".

Write each question as a researcher would type it: natural, varied wording, use the entity names exactly as given (you may add "the" or change capitalisation, nothing else).
Return JSON only, with these string fields:
- "base": a yes/no question asking whether {s} {rel} {o}.
- "para1", "para2", "para3": three differently worded questions with exactly the same meaning as "base" (use synonyms, passive voice, or a different sentence shape; at least one passive).
- "flip": a yes/no question asking whether {s} {opp} {o}.
- "reverse": a yes/no question asking whether {o} {rel} {s}.
- "swap": a yes/no question asking whether {s} {rel} {other}.
- "negated": a yes/no question asking whether {s} does NOT {rel_base} {o}.
JSON:"""

_JSON = re.compile(r"\{.*\}", re.S)
_VERB = {
    "increases": ("increases", "increase"), "decreases": ("decreases", "decrease"),
    "activates": ("activates", "activate"), "inhibits": ("inhibits", "inhibit"),
    "causes": ("causes", "cause"), "prevents": ("prevents", "prevent"), "treats": ("treats", "treat"),
}  # fmt: skip


def usable(f: Fact) -> bool:
    return (
        f.predicate in _VERB
        and f.predicate in OPPOSITE
        and 1 <= len(f.subject.split()) <= 5
        and 1 <= len(f.object.split()) <= 5
        and f.subject_key != f.object_key
        and len(f.subject_key) > 1
        and len(f.object_key) > 1
    )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=150)
    ap.add_argument("--seed", type=int, default=20261207)
    ap.add_argument("--runs", type=Path, default=Path("runs"))
    ap.add_argument("--out", type=Path, default=Path("runs/semcache/queries.jsonl"))
    ap.add_argument("--provider", default="anthropic")
    ap.add_argument(
        "--model", default=MODEL, help="the question writer; a second writer tests style overfitting"
    )
    ap.add_argument("--exclude", type=Path, nargs="*", default=[], help="query files whose facts to skip")
    args = ap.parse_args()

    index = seed_index(research_grade_runs(args.runs))
    rng = random.Random(args.seed)
    skip: set[str] = set()
    for path in args.exclude:
        skip |= {json.loads(x)["fact_id"] for x in path.read_text(encoding="utf-8").splitlines() if x.strip()}
    skip_pairs = {(index.facts[f].subject_key, index.facts[f].object_key) for f in skip if f in index.facts}
    pool = sorted(
        (f for f in index.facts.values() if usable(f) and (f.subject_key, f.object_key) not in skip_pairs),
        key=lambda f: f.fact_id,
    )
    # One fact per (subject, object) pair, so two seeds never share a key.
    seen: set[tuple[str, str]] = set()
    unique = []
    for f in pool:
        pair = (f.subject_key, f.object_key)
        if pair not in seen:
            seen.add(pair)
            unique.append(f)
    facts = rng.sample(unique, min(args.n, len(unique)))
    by_type: dict[str | None, list[str]] = {}
    for g in unique:
        by_type.setdefault(g.object_type, []).append(g.object)
    by_type = {t: sorted(set(v)) for t, v in by_type.items()}

    clients = make_clients({args.provider}, args.runs, max_cost_usd=10.0)
    client = clients.by_provider[args.provider]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    n_written = 0
    with args.out.open("w", encoding="utf-8") as fh:
        for i, f in enumerate(facts):
            rel, rel_base = _VERB[f.predicate]
            opp = OPPOSITE[f.predicate]
            same = by_type.get(f.object_type) or sorted({g.object for g in unique})
            choices = [o for o in same if entity_key(o) not in (f.subject_key, f.object_key)]
            if not choices:
                choices = [g.object for g in unique if g.object_key not in (f.subject_key, f.object_key)]
            other = rng.choice(choices)
            req = LLMRequest(
                provider=args.provider,
                model_id=args.model,
                prompt_text=PROMPT.format(
                    s=f.subject, o=f.object, rel=rel, rel_base=rel_base, opp=_VERB[opp][0], other=other
                ),
                temperature=0.0,
                max_tokens=2000 if args.provider == "groq" else 800,
                thinking_level="low" if args.provider == "groq" else None,
            )
            text = client.complete(req).text
            m = _JSON.search(text)
            if m is None:
                continue
            try:
                q = json.loads(m.group(0))
            except ValueError:
                continue
            s, o, ok = f.subject_key, f.object_key, entity_key(other)
            truth = {
                "base": QueryKey(s, f.predicate, o),
                "para1": QueryKey(s, f.predicate, o),
                "para2": QueryKey(s, f.predicate, o),
                "para3": QueryKey(s, f.predicate, o),
                "flip": QueryKey(s, opp, o),
                "reverse": QueryKey(o, f.predicate, s),
                "swap": QueryKey(s, f.predicate, ok),
                "negated": QueryKey(s, f.predicate, o, negated=True),
            }
            for kind, key in truth.items():
                if kind == "reverse" and f.predicate in SYMMETRIC:
                    continue
                if not isinstance(q.get(kind), str):
                    continue
                row = {
                    "group": i,
                    "fact_id": f.fact_id,
                    "kind": kind,
                    "question": q[kind].strip(),
                    "truth": key.to_json(),
                }
                fh.write(json.dumps(row, ensure_ascii=False) + "\n")
                n_written += 1
    print(f"wrote {n_written} questions for {len(facts)} facts -> {args.out}")
    print(clients.meter.snapshot())


if __name__ == "__main__":
    main()
