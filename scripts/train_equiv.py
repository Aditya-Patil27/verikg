"""Fine-tune a tiny NLI cross-encoder to say whether two questions ask the same thing.

Training pairs come from the DEV benchmark only (runs/semcache/queries.jsonl), with
no human labels: questions of one fact's base/paraphrase set entail each other;
each of them versus the fact's traps does not (flip, negated -> contradiction;
reverse, swap -> neutral). 15% of dev facts are held out to pick the threshold.
The TEST benchmark (queries_test.jsonl, other facts) is never read here.

    uv run python scripts/train_equiv.py --out data/equiv_out/xsmall-ft
"""

from __future__ import annotations

import argparse
import collections
import itertools
import json
import random
from pathlib import Path

import numpy as np

BASE = "cross-encoder/nli-deberta-v3-xsmall"
SAME = ("base", "para1", "para2", "para3")
TRAP_LABEL = {"flip": "contradiction", "negated": "contradiction", "reverse": "neutral", "swap": "neutral"}


def pairs_for(groups: dict[int, dict[str, str]]) -> list[tuple[str, str, str, str]]:
    """(a, b, label, kind) in both orders."""
    out = []
    for d in groups.values():
        same = [d[k] for k in SAME if k in d]
        for a, b in itertools.permutations(same, 2):
            out.append((a, b, "entailment", "same"))
        for kind, label in TRAP_LABEL.items():
            if kind not in d:
                continue
            for a in same:
                out.append((a, d[kind], label, kind))
                out.append((d[kind], a, label, kind))
        # Trap vs trap: "does X not increase Y" is not "does X decrease Y" (no effect is
        # not the opposite effect). v1 left these pairs out and served them as hits.
        traps = [k for k in TRAP_LABEL if k in d]
        for k1, k2 in itertools.permutations(traps, 2):
            out.append((d[k1], d[k2], "neutral", "trap-trap"))
    return out


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--queries", type=Path, default=Path("runs/semcache/queries.jsonl"))
    ap.add_argument("--out", type=Path, default=Path("data/equiv_out/xsmall-ft"))
    ap.add_argument("--epochs", type=int, default=3)
    ap.add_argument("--lr", type=float, default=3e-5)
    ap.add_argument("--seed", type=int, default=20261207)
    args = ap.parse_args()

    import torch
    from transformers import AutoModelForSequenceClassification, AutoTokenizer

    torch.manual_seed(args.seed)
    rng = random.Random(args.seed)
    groups: dict[int, dict[str, str]] = collections.defaultdict(dict)
    for line in args.queries.read_text(encoding="utf-8").splitlines():
        q = json.loads(line)
        groups[q["group"]][q["kind"]] = q["question"]
    ids = sorted(groups)
    rng.shuffle(ids)
    n_val = max(1, len(ids) * 15 // 100)
    val = pairs_for({g: groups[g] for g in ids[:n_val]})
    train = pairs_for({g: groups[g] for g in ids[n_val:]})
    print(f"train {len(train)} pairs / val {len(val)} pairs ({len(ids) - n_val}/{n_val} facts)")

    tok = AutoTokenizer.from_pretrained(BASE)
    model = AutoModelForSequenceClassification.from_pretrained(BASE)
    label_id = {v.lower(): k for k, v in model.config.id2label.items()}
    entail = label_id["entailment"]
    opt = torch.optim.AdamW(model.parameters(), lr=args.lr, weight_decay=0.01)
    batch = 16

    def score(rows: list[tuple[str, str, str, str]]) -> np.ndarray:
        model.eval()
        probs = []
        with torch.no_grad():
            for i in range(0, len(rows), 64):
                chunk = rows[i : i + 64]
                enc = tok([r[0] for r in chunk], [r[1] for r in chunk], padding=True, truncation=True,
                          max_length=128, return_tensors="pt")  # fmt: skip
                probs += model(**enc).logits.softmax(-1)[:, entail].tolist()
        return np.asarray(probs)

    def report(rows: list[tuple[str, str, str, str]], tag: str) -> dict[str, float]:
        p = score(rows)
        kinds = np.array([r[3] for r in rows])
        out = {k: float(np.mean(p[kinds == k] >= 0.5)) for k in ("same", *TRAP_LABEL, "trap-trap")}
        print(tag, " ".join(f"{k}={v:.3f}" for k, v in out.items()))
        return out

    report(val, "val before")
    for epoch in range(args.epochs):
        model.train()
        rng.shuffle(train)
        total = 0.0
        for i in range(0, len(train), batch):
            chunk = train[i : i + batch]
            enc = tok([r[0] for r in chunk], [r[1] for r in chunk], padding=True, truncation=True,
                      max_length=128, return_tensors="pt")  # fmt: skip
            y = torch.tensor([label_id[r[2]] for r in chunk])
            loss = torch.nn.functional.cross_entropy(model(**enc).logits, y)
            loss.backward()
            opt.step()
            opt.zero_grad()
            total += float(loss) * len(chunk)
        print(f"epoch {epoch + 1} loss {total / len(train):.4f}")
        report(val, f"val epoch {epoch + 1}")

    args.out.mkdir(parents=True, exist_ok=True)
    model.save_pretrained(args.out)
    tok.save_pretrained(args.out)
    (args.out / "train_info.json").write_text(
        json.dumps(
            {"base": BASE, "train_pairs": len(train), "val_pairs": len(val), **vars(args)},
            default=str,
            indent=1,
        ),
        encoding="utf-8",
    )
    print(f"saved {args.out}")


if __name__ == "__main__":
    main()
