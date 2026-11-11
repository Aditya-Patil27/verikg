"""build_detector_data.py — training pairs for the ADR-004 fine-tuned detector.

ADR-004 makes a fine-tuned encoder the primary groundedness detector and the
zero-shot NLI model only its fallback. The zero-shot model ranks dev candidates
no better than chance (AUROC 0.49, run_2026_09_21_46af21). This script builds
the data to fine-tune one. The training itself runs on a Kaggle GPU
(``scripts/kaggle/detector/``) and never imports verikg.

Every pair is an NLI pair: ``premise`` is one sentence, ``hypothesis`` is the
triple in exactly the form ``verikg.detect.nli.verbalize`` writes it, and the
label is one of ``entailment | neutral | contradiction`` (the warm-start
model's own label names).

Where the pairs come from — BioRED **train** only. Dev and test gold never
leave this machine (ADR-007: dev is for evaluation, test is frozen).

* ``pos``  entailment — a gold relation whose two entities are both mentioned in
  one sentence. Distant supervision: BioRED labels relations per abstract, so
  the sentence may not be the one that states it.
* ``n1``   neutral — two annotated entities in one sentence with no gold
  relation between them.
* ``n2``   neutral — a positive with one entity swapped for a same-type entity
  from elsewhere in the abstract (the span does not mention it).
* ``n3``   contradiction — a positive with its polarity flipped
  (Positive_Correlation <-> Negative_Correlation).

Only the four entity types BioRED relates (gene, disease, chemical, variant)
make pairs. Species and cell lines never appear in a BioRED relation, and the
extractor wrote none of them in 2,345 dev candidates, so pairs with them were
free negatives: a third of n1 before this rule.

Splits:

* ``train.jsonl`` — the 350 train passages outside ``smoke``.
* ``val.jsonl`` — the same construction over the 50 ``smoke`` passages.
* ``val_llm.jsonl`` — every distinct LLM candidate from the smoke runs, labelled
  by train gold (exact pair match). This is the in-distribution signal the
  Kaggle script selects checkpoints on; smoke passages are excluded from
  ``train.jsonl`` so it is held out.
* ``dev_pairs.jsonl`` — every candidate of the six canonical dev runs, with
  **no label**. Kaggle scores them; ``scripts/eval_detector.py`` joins the
  scores with dev gold locally.

With ``--llm-labels``, one large model's labels replace the distant train labels
(ADR-025). val, val_llm and dev_pairs do not change.

usage: uv run python scripts/build_detector_data.py [--out data/detector] [--force]
       [--llm-labels data/detector/train_llm_qwen3-30b.jsonl]
"""

from __future__ import annotations

import argparse
import hashlib
import os
import random
import re
import sys
from collections import Counter, defaultdict
from dataclasses import dataclass
from itertools import combinations
from pathlib import Path
from typing import Any, Final

import orjson

from verikg.common.jsonl import read_rows
from verikg.common.schemas import Candidate
from verikg.detect.nli import verbalize
from verikg.eval.pair_match import MATCHERS, score_passage
from verikg.ingest.biored import (
    REFERENCE_FILE,
    SPLITS_FILE,
    Article,
    Mention,
    ReferenceRelation,
    load_raw,
    parse_bioc,
    passage_id_for,
)

#: The canonical dev runs (EXPERIMENTS.md): B0, targeted, random, placebo, and
#: the two threshold-0.5 runs.
DEV_RUNS: Final[tuple[str, ...]] = (
    "run_2026_09_21_dc7bbb",
    "run_2026_09_21_46af21",
    "run_2026_09_23_8ef2d8",
    "run_2026_09_23_3ba913",
    "run_2026_09_21_ce3aba",
    "run_2026_09_21_842e0b",
)

LABELS: Final[tuple[str, ...]] = ("entailment", "neutral", "contradiction")
SPLITTER_ID: Final[str] = "regex_sentences.v1"

DISEASE: Final[str] = "DiseaseOrPhenotypicFeature"
CHEMICAL: Final[str] = "ChemicalEntity"

#: Who goes in the subject slot. The extractor writes "X causes <disease>", so a
#: disease is always the object; a chemical acts on a gene, not the reverse.
_SUBJECT_RANK: Final[dict[str, int]] = {
    CHEMICAL: 0,
    "SequenceVariant": 1,
    "GeneOrGeneProduct": 2,
    DISEASE: 3,
}

#: Relation types a predicate in prompts/extract.v2.md can express. Cotreatment,
#: Comparison and Conversion have no predicate there, so they make no pairs.
USABLE_TYPES: Final[frozenset[str]] = frozenset(
    {"Association", "Positive_Correlation", "Negative_Correlation", "Bind", "Drug_Interaction"}
)

#: n1 pairs have no gold relation to verbalize, so their predicate is drawn from
#: the train relation-type mix. Otherwise "associated with" alone would mark a
#: positive and the model could learn the predicate instead of the span.
_N1_TYPE_WEIGHTS: Final[dict[str, float]] = {
    "Association": 0.52,
    "Positive_Correlation": 0.26,
    "Negative_Correlation": 0.18,
    "Bind": 0.04,
}

_FLIP: Final[dict[str, str]] = {
    "Positive_Correlation": "Negative_Correlation",
    "Negative_Correlation": "Positive_Correlation",
}

_SYMMETRIC: Final[frozenset[str]] = frozenset({"associated_with", "interacts_with"})

#: A break after . ! or ? when the next sentence starts like one, and at the
#: title/abstract newline.
_SENTENCE_BREAK: Final[re.Pattern[str]] = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\[])|\n")


@dataclass(frozen=True)
class Pair:
    """One NLI training pair. ``kind`` is pos/n1/n2/n3; see the module docstring."""

    passage_id: str
    premise: str
    hypothesis: str
    label: str
    kind: str

    def row(self) -> dict[str, str]:
        digest = hashlib.sha256(f"{self.premise}\x1f{self.hypothesis}".encode()).hexdigest()[:16]
        return {
            "pair_id": f"{self.kind}:{digest}",
            "passage_id": self.passage_id,
            "premise": self.premise,
            "hypothesis": self.hypothesis,
            "label": self.label,
            "kind": self.kind,
        }


# --------------------------------------------------------------------------- #
# Pure helpers
# --------------------------------------------------------------------------- #
def sentence_spans(text: str) -> list[tuple[int, int]]:
    """``(start, end)`` of each sentence, whitespace trimmed, empty ones dropped."""
    spans: list[tuple[int, int]] = []
    start = 0
    for match in [*_SENTENCE_BREAK.finditer(text), None]:
        end = match.start() if match else len(text)
        lo, hi = start, end
        while lo < hi and text[lo].isspace():
            lo += 1
        while hi > lo and text[hi - 1].isspace():
            hi -= 1
        if hi > lo:
            spans.append((lo, hi))
        if match:
            start = match.end()
    return spans


def hypothesis(subject: str, predicate: str, obj: str) -> str:
    """The same sentence ``verikg.detect.nli.verbalize`` builds from a Candidate."""
    return f"{subject.strip()} {predicate.replace('_', ' ').strip()} {obj.strip()}."


def orient(first: tuple[str, str], second: tuple[str, str]) -> tuple[tuple[str, str], tuple[str, str]]:
    """Order two ``(surface, type)`` entities as (subject, object). Ties keep the given order."""
    if _SUBJECT_RANK.get(second[1], 2) < _SUBJECT_RANK.get(first[1], 2):
        return second, first
    return first, second


def predicate_for(relation_type: str, subject_type: str, object_type: str, rng: random.Random) -> str:
    """An extract.v2 predicate that ``eval.pair_match.RELATION_TYPES`` maps back to this type."""
    if relation_type == "Association":
        return "associated_with"
    if relation_type in ("Bind", "Drug_Interaction"):
        return "interacts_with"
    to_disease = object_type == DISEASE
    if relation_type == "Positive_Correlation":
        return "causes" if to_disease else rng.choice(("increases", "activates"))
    if relation_type == "Negative_Correlation":
        if to_disease:
            return rng.choice(("treats", "prevents")) if subject_type == CHEMICAL else "prevents"
        return rng.choice(("decreases", "inhibits"))
    raise ValueError(f"relation type {relation_type!r} has no extract.v2 predicate")


def verbalize_pair(
    first: tuple[str, str], second: tuple[str, str], relation_type: str, rng: random.Random
) -> str:
    """One hypothesis for two ``(surface, type)`` entities under ``relation_type``."""
    subj, obj = orient(first, second)
    predicate = predicate_for(relation_type, subj[1], obj[1], rng)
    if predicate in _SYMMETRIC and rng.random() < 0.5:
        subj, obj = obj, subj
    return hypothesis(subj[0], predicate, obj[0])


@dataclass(frozen=True)
class Concept:
    concept_id: str
    type: str
    mentions: tuple[Mention, ...]

    def longest_in(self, lo: int, hi: int) -> Mention | None:
        inside = [m for m in self.mentions if lo <= m.start and m.end <= hi]
        return max(inside, key=lambda m: (len(m.surface), -m.start)) if inside else None

    def longest(self) -> Mention:
        return max(self.mentions, key=lambda m: (len(m.surface), -m.start))


def concepts_of(article: Article) -> dict[str, Concept]:
    """Concept ID -> its kept mentions. A comma-joined annotation counts for each ID."""
    grouped: dict[str, list[Mention]] = defaultdict(list)
    for mention in article.mentions:
        for cid in mention.ids:
            if cid and cid != "-":
                grouped[cid].append(mention)
    return {
        cid: Concept(cid, Counter(m.type for m in ms).most_common(1)[0][0], tuple(ms))
        for cid, ms in grouped.items()
    }


def article_pairs(article: Article, rng: random.Random) -> dict[str, list[Pair]]:
    """Every candidate pair of each kind for one article, before balancing."""
    pid = passage_id_for(article.pmid)
    concepts = {cid: c for cid, c in concepts_of(article).items() if c.type in _SUBJECT_RANK}
    gold: dict[frozenset[str], str] = {}
    for rel in article.relations:
        if rel.entity1 != rel.entity2:
            gold[frozenset((rel.entity1, rel.entity2))] = rel.relation_type

    out: dict[str, list[Pair]] = {"pos": [], "n1": [], "n2": [], "n3": []}
    for lo, hi in sentence_spans(article.text):
        premise = article.text[lo:hi]
        present = {cid: m for cid, c in concepts.items() if (m := c.longest_in(lo, hi)) is not None}
        for a, b in combinations(sorted(present), 2):
            ma, mb = present[a], present[b]
            if ma.surface.lower() == mb.surface.lower() or (ma.start < mb.end and mb.start < ma.end):
                continue  # one span annotated as two concepts: no pair to state
            ea, eb = (ma.surface, concepts[a].type), (mb.surface, concepts[b].type)
            relation_type = gold.get(frozenset((a, b)))
            if relation_type is None:
                drawn = rng.choices(list(_N1_TYPE_WEIGHTS), weights=list(_N1_TYPE_WEIGHTS.values()))[0]
                out["n1"].append(Pair(pid, premise, verbalize_pair(ea, eb, drawn, rng), "neutral", "n1"))
                continue
            if relation_type not in USABLE_TYPES:
                continue
            out["pos"].append(
                Pair(pid, premise, verbalize_pair(ea, eb, relation_type, rng), "entailment", "pos")
            )
            if relation_type in _FLIP:
                flipped = verbalize_pair(ea, eb, _FLIP[relation_type], rng)
                out["n3"].append(Pair(pid, premise, flipped, "contradiction", "n3"))
            # n2: keep one side, swap the other for an entity this sentence never mentions.
            keep, drop = (a, b) if rng.random() < 0.5 else (b, a)
            swaps = sorted(
                cid
                for cid, c in concepts.items()
                if cid not in present
                and c.type == concepts[drop].type
                and frozenset((keep, cid)) not in gold
                and c.longest().surface.lower() not in premise.lower()
            )
            if swaps:
                other = concepts[rng.choice(swaps)]
                ek = (present[keep].surface, concepts[keep].type)
                es = (other.longest().surface, other.type)
                out["n2"].append(
                    Pair(pid, premise, verbalize_pair(ek, es, relation_type, rng), "neutral", "n2")
                )
    return out


def balance(pools: dict[str, list[Pair]], rng: random.Random) -> list[Pair]:
    """All positives; n1 capped at the positive count, n2 and n3 at half of it each.

    Pairs whose (premise, hypothesis) also occurs under another label are dropped:
    the text alone cannot tell them apart.
    """
    labels_of: dict[tuple[str, str], set[str]] = defaultdict(set)
    for pool in pools.values():
        for p in pool:
            labels_of[(p.premise, p.hypothesis)].add(p.label)
    seen: set[tuple[str, str]] = set()
    unique: dict[str, list[Pair]] = {}
    for kind in ("pos", "n1", "n2", "n3"):
        unique[kind] = []
        for p in pools[kind]:
            key = (p.premise, p.hypothesis)
            if len(labels_of[key]) == 1 and key not in seen:
                seen.add(key)
                unique[kind].append(p)
    n_pos = len(unique["pos"])
    caps = {"pos": n_pos, "n1": n_pos, "n2": n_pos // 2, "n3": n_pos // 2}
    chosen: list[Pair] = []
    for kind, kept in unique.items():
        chosen.extend(kept if len(kept) <= caps[kind] else rng.sample(kept, caps[kind]))
    return sorted(chosen, key=lambda p: (p.passage_id, p.kind, p.hypothesis))


def matches_gold(cand: Candidate, relations: list[ReferenceRelation]) -> bool:
    """The candidate's entity pair matches a gold relation (exact matcher, as the eval uses)."""
    if not relations:
        return False
    normalize, contains, _ = MATCHERS["exact"]
    found = score_passage(
        [(cand.subject.surface, cand.object.surface)], relations, normalize, contains=contains
    )
    return found.n_candidates_matched > 0


def apply_llm_labels(
    rows: list[dict[str, Any]], labelled: list[dict[str, Any]], allowed_passages: set[str]
) -> tuple[list[dict[str, Any]], dict[str, int]]:
    """Put one model's labels (``scripts/label_detector_data.py`` output) on the train rows.

    ADR-025. The distant label stays in ``distant_label``. A pair the model did not
    label keeps its distant label. Returns the new rows and ``old->new`` counts.
    """
    if [r["pair_id"] for r in labelled] != [r["pair_id"] for r in rows]:
        sys.exit("the LLM label file was made from a different train.jsonl; rebuild it or relabel")
    stray = {r["passage_id"] for r in labelled} - allowed_passages
    if stray:
        sys.exit(f"LLM labels on non-train passages {sorted(stray)[:3]} (ADR-007): refusing")
    out: list[dict[str, Any]] = []
    stats: Counter[str] = Counter()
    for row, lab in zip(rows, labelled, strict=True):
        new = lab.get("llm_label")
        if new is None:
            stats["unlabelled"] += 1
            out.append(row)
            continue
        if new not in LABELS:
            sys.exit(f"{row['pair_id']}: unknown LLM label {new!r}")
        stats[f"{row['label']}->{new}"] += 1
        out.append(row | {"label": new, "distant_label": row["label"]})
    return out, dict(sorted(stats.items()))


# --------------------------------------------------------------------------- #
# I/O
# --------------------------------------------------------------------------- #
def _write_jsonl(path: Path, rows: list[dict[str, Any]]) -> str:
    """Write rows and return the file's sha256, for the manifest."""
    data = b"".join(orjson.dumps(r) + b"\n" for r in rows)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def _candidates(run: Path) -> list[Candidate]:
    return [c for c in read_rows(run / "candidates.jsonl", table="candidates") if isinstance(c, Candidate)]


def _smoke_runs(runs: Path, smoke_ids: set[str]) -> list[Path]:
    """Runs on smoke or smoke25 whose every candidate is on a smoke passage."""
    found = []
    for config in sorted(runs.glob("*/config.json")):
        cfg = orjson.loads(config.read_bytes())["config"]
        if cfg["run"]["split"] in ("smoke", "smoke25") and (config.parent / "candidates.jsonl").is_file():
            found.append(config.parent)
    for run in found:
        stray = {c.passage_id for c in _candidates(run)} - smoke_ids
        if stray:
            sys.exit(f"{run.name}: candidates outside smoke ({sorted(stray)[:3]}...) — refusing")
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--raw", type=Path, default=Path("data/raw/biored"))
    parser.add_argument("--data", type=Path, default=Path("data/biored"))
    parser.add_argument("--runs", type=Path, default=Path("runs"))
    parser.add_argument("--out", type=Path, default=Path("data/detector"))
    parser.add_argument("--seed", type=int, default=13)
    parser.add_argument(
        "--kaggle-owner",
        default=os.environ.get("KAGGLE_USERNAME", "aditya32211"),
        help="Kaggle account that owns the (private) dataset.",
    )
    parser.add_argument("--force", action="store_true", help="Overwrite an existing output directory.")
    parser.add_argument(
        "--llm-labels",
        type=Path,
        help="A scripts/label_detector_data.py output whose labels replace the train labels (ADR-025).",
    )
    args = parser.parse_args()
    out: Path = args.out

    if (out / "manifest.json").exists() and not args.force:
        sys.exit(f"{out} already built; pass --force to rebuild")
    out.mkdir(parents=True, exist_ok=True)

    splits = orjson.loads((args.data / SPLITS_FILE).read_bytes())
    train_ids, smoke_ids = set(splits["train"]), set(splits["smoke"]) | set(splits["smoke25"])
    if not smoke_ids <= train_ids:
        sys.exit("smoke is not inside train — refusing to build (it would leak held-out passages)")
    held_out = set(splits["dev"]) | set(splits["test"])

    articles = parse_bioc(load_raw(args.raw)["train"])
    if {passage_id_for(a.pmid) for a in articles} != train_ids:
        sys.exit("BioRED Train.BioC.XML does not match splits.json train — rebuild data/biored first")

    rng = random.Random(args.seed)
    pools: dict[str, dict[str, list[Pair]]] = {
        "train": {"pos": [], "n1": [], "n2": [], "n3": []},
        "val": {"pos": [], "n1": [], "n2": [], "n3": []},
    }
    for article in sorted(articles, key=lambda a: int(a.pmid)):
        split = "val" if passage_id_for(article.pmid) in smoke_ids else "train"
        for kind, pairs in article_pairs(article, rng).items():
            pools[split][kind].extend(pairs)
    chosen = {split: balance(pool, rng) for split, pool in pools.items()}

    # val_llm: real extractor output on the held-out smoke passages, labelled by train gold.
    gold: dict[str, list[ReferenceRelation]] = defaultdict(list)
    with (args.data / REFERENCE_FILE).open("r", encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                rel = ReferenceRelation.model_validate(orjson.loads(line))
                if rel.passage_id in smoke_ids:
                    gold[rel.passage_id].append(rel)
    smoke_runs = _smoke_runs(args.runs, smoke_ids)
    val_llm: dict[tuple[str, str], dict[str, Any]] = {}
    for run in smoke_runs:
        for c in _candidates(run):
            key = (c.span_text, verbalize(c))
            if key not in val_llm:
                digest = hashlib.sha256("\x1f".join(key).encode()).hexdigest()[:16]
                val_llm[key] = {
                    "pair_id": f"llm:{digest}",
                    "passage_id": c.passage_id,
                    "premise": c.span_text,
                    "hypothesis": key[1],
                    "gold": matches_gold(c, gold[c.passage_id]),
                    "source_run": run.name,
                }

    # dev_pairs: unlabelled. Dev gold stays here; eval_detector.py joins it later.
    dev_rows: list[dict[str, Any]] = []
    for run_id in DEV_RUNS:
        for c in _candidates(args.runs / run_id):
            if c.passage_id not in held_out:
                sys.exit(f"{run_id}: candidate on a non-dev passage {c.passage_id}")
            dev_rows.append(
                {"cand_id": c.cand_id, "run_id": run_id, "premise": c.span_text, "hypothesis": verbalize(c)}
            )

    leaked = {p.passage_id for rows in chosen.values() for p in rows} & held_out
    if leaked:
        sys.exit(f"dev/test passages in training pairs: {sorted(leaked)[:3]} — refusing")

    train_rows = [p.row() for p in chosen["train"]]
    train_labels: dict[str, Any] = {"source": "distant supervision (see the module docstring)"}
    if args.llm_labels:
        labelled = [orjson.loads(line) for line in args.llm_labels.read_bytes().splitlines() if line.strip()]
        train_rows, changes = apply_llm_labels(train_rows, labelled, train_ids - smoke_ids)
        summary_path = args.llm_labels.with_suffix(".summary.json")
        summary = orjson.loads(summary_path.read_bytes()) if summary_path.is_file() else {}
        train_labels = {
            "source": "llm (ADR-025)",
            "file": args.llm_labels.name,
            "sha256": hashlib.sha256(args.llm_labels.read_bytes()).hexdigest(),
            "model": summary.get("model"),
            "changes": changes,
            "note": "Added after the test freeze. Not pre-specified.",
        }

    hashes = {
        "train.jsonl": _write_jsonl(out / "train.jsonl", train_rows),
        "val.jsonl": _write_jsonl(out / "val.jsonl", [p.row() for p in chosen["val"]]),
        "val_llm.jsonl": _write_jsonl(
            out / "val_llm.jsonl", sorted(val_llm.values(), key=lambda r: r["pair_id"])
        ),
        "dev_pairs.jsonl": _write_jsonl(out / "dev_pairs.jsonl", dev_rows),
    }
    counts = {
        split: dict(sorted(Counter(p.kind for p in rows).items())) | {"total": len(rows)}
        for split, rows in chosen.items()
    }
    n_llm_gold = sum(r["gold"] for r in val_llm.values())
    manifest: dict[str, Any] = {
        "metric": "detector_data.v1",
        "seed": args.seed,
        "labels": list(LABELS),
        "sentence_splitter": SPLITTER_ID,
        "sources": {
            "train_and_val": "BioRED Train.BioC.XML; val = the smoke passages, train = the rest",
            "val_llm_runs": [r.name for r in smoke_runs],
            "dev_runs": list(DEV_RUNS),
        },
        "counts": counts,
        "train_labels": train_labels
        | {"by_label": dict(sorted(Counter(r["label"] for r in train_rows).items()))},
        "val_llm": {"n": len(val_llm), "n_gold": n_llm_gold},
        "dev_pairs": {"n": len(dev_rows)},
        "sha256": hashes,
        "note": "No dev or test gold is written here; dev_pairs carries no label (ADR-007).",
    }
    (out / "manifest.json").write_bytes(orjson.dumps(manifest, option=orjson.OPT_INDENT_2))
    # Kaggle creates datasets private unless --public is passed; keep it that way.
    kaggle_meta = {
        "title": "verikg-detector-data",
        "id": f"{args.kaggle_owner}/verikg-detector-data",
        # BioRED / PubMed text is not ours to relicense; the dataset stays private.
        "licenses": [{"name": "other"}],
    }
    (out / "dataset-metadata.json").write_bytes(orjson.dumps(kaggle_meta, option=orjson.OPT_INDENT_2))

    print(f"{'split':<6} {'pos':>6} {'n1':>6} {'n2':>6} {'n3':>6} {'total':>7}")
    for split, kinds in counts.items():
        print(
            f"{split:<6} {kinds.get('pos', 0):>6} {kinds.get('n1', 0):>6} {kinds.get('n2', 0):>6} "
            f"{kinds.get('n3', 0):>6} {kinds['total']:>7}"
        )
    print(f"val_llm: {len(val_llm)} smoke candidates from {len(smoke_runs)} runs, {n_llm_gold} gold-correct")
    print(f"dev_pairs: {len(dev_rows)} candidates from {len(DEV_RUNS)} runs (unlabelled)")
    print(f"train labels: {train_labels['source']} -> {train_labels.get('changes', '')}")
    print(f"wrote {out}")


if __name__ == "__main__":
    main()
