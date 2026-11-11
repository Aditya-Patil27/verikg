"""label_detector_data.py — relabel detector training pairs with the big model.

The fine-tuned DeBERTa detector ranks dev candidates at AUROC 0.565 (bf48cb3),
barely above chance. One likely cause is its training labels. ``pos`` pairs in
``data/detector/train.jsonl`` are distant supervision: BioRED labels relations
per abstract, so the sentence used as the premise may not state the relation at
all. Those pairs are marked ``entailment`` anyway.

This script asks a big model to read each premise and give its own NLI label.
``--model`` picks it from :data:`MODELS`: gpt-oss-120b (the project's extraction
model, on Groq) by default, or one of three Claude models (org credits, approved
list only). Run two of them to keep only the labels they agree on. The output
is a copy of the training file with the big model's labels, ready for the
existing Kaggle flow. This is distillation: the big model teaches the small one
through data, not through its weights.

Rules:

* **Train passages only.** Every input ``passage_id`` must be in the BioRED
  ``train`` split, or the script refuses before spending a call (ADR-007: dev is
  for evaluation, test is frozen).
* **Every call goes through ``CachedLLMClient``.** A rerun after a daily-limit
  stop serves finished groups from disk for free and carries on.
* Pairs that share a premise go into one call (``--batch`` hypotheses per call),
  which cuts prompt tokens several times over.
* A failed or malformed answer keeps the distant label and is counted. Nothing
  is guessed.

Outputs, next to the input:

* ``train_llm_<model>.jsonl`` — every input row. Relabelled rows get ``label`` = the big
  model's label plus ``distant_label`` = the old one. Rows of other kinds, and
  rows whose call failed, are copied unchanged with ``llm_label: null``.
* ``train_llm_<model>.summary.json`` — counts, agreement per kind, and token spend.

usage:
  uv run python scripts/label_detector_data.py --limit 30          # pilot: 30 premises
  uv run python scripts/label_detector_data.py                     # the full pos set
  uv run python scripts/label_detector_data.py --dry-run           # count calls, spend nothing
  uv run python scripts/label_detector_data.py --model haiku --limit 30 --calls-per-minute 20
  uv run python scripts/label_detector_data.py --model haiku --thinking minimal --batch-api  # half price

``--batch-api`` (Claude only) sends every uncached call as one Message Batch at
half price, writes each answer into the same cache, then labels from the cache.
It makes no live calls. If the wait is interrupted, rerun with ``--batch-id``
(printed at the start) to collect that batch instead of paying for a new one.

Results from this are *added after the freeze*. Report them that way.
"""

from __future__ import annotations

import argparse
import sys
from collections import Counter, defaultdict
from collections.abc import Iterable, Sequence
from pathlib import Path
from typing import Any, Final

import orjson

LABELS: Final[tuple[str, ...]] = ("entailment", "neutral", "contradiction")

#: --model name -> (provider, exact model id). The Claude ids are the only three
#: the org credits may be spent on.
MODELS: Final[dict[str, tuple[str, str]]] = {
    "gpt-oss-120b": ("groq", "openai/gpt-oss-120b"),
    "haiku": ("anthropic", "claude-haiku-5-5"),
    "sonnet": ("anthropic", "claude-sonnet-5"),
    "opus": ("anthropic", "claude-opus-4-6"),
    # No structured output: the JSON shape goes in the prompt instead. Licence:
    # a model trained on its labels is a Derivative and must say
    # "Built with Muse Spark Open" and ship the Muse licence.
    "muse-spark": ("baseten", "meta-models/muse-spark-open-1026"),
    # Self-hosted on Modal credits (scripts/modal_vllm.py). Apache 2.0, non-thinking.
    "qwen3-30b": ("modal", "Qwen/Qwen3-30B-A3B-Instruct-2507"),
}

SYSTEM_PROMPT: Final[str] = """\
You label natural-language-inference pairs from biomedical abstracts.

You get one PREMISE sentence and several numbered HYPOTHESES. Each hypothesis
states a relation between two entities. Label each hypothesis using ONLY what
the premise sentence says. Do not use outside knowledge or the rest of the
abstract.

- entailment: the premise states or directly implies this relation between these
  two entities, with this direction of effect if one is given.
- contradiction: the premise states the opposite effect between these two
  entities (for example, it says X increases Y and the hypothesis says X
  decreases Y).
- neutral: anything else. Both entities may appear, but the premise does not
  say they are related this way.

Return one label for every hypothesis number."""

#: Appended to the system prompt for providers without structured output.
JSON_INSTRUCTION: Final[str] = """

Answer with JSON only, no other text, in exactly this shape:
{"labels": [{"i": 1, "label": "entailment"}, {"i": 2, "label": "neutral"}]}"""

LABEL_SCHEMA: Final[dict[str, Any]] = {
    "type": "OBJECT",
    "properties": {
        "labels": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "i": {"type": "INTEGER"},
                    "label": {"type": "STRING", "enum": list(LABELS)},
                },
                "required": ["i", "label"],
            },
        }
    },
    "required": ["labels"],
}


def read_jsonl(path: Path) -> list[dict[str, Any]]:
    with path.open("rb") as fh:
        return [orjson.loads(line) for line in fh if line.strip()]


def check_train_only(rows: Iterable[dict[str, Any]], train_ids: set[str]) -> None:
    """Refuse any row whose passage is not a BioRED train passage (ADR-007)."""
    bad = sorted({r["passage_id"] for r in rows if r["passage_id"] not in train_ids})
    if bad:
        raise SystemExit(
            f"{len(bad)} passage(s) are not in the train split, e.g. {bad[:3]}. "
            "Dev and test must never be labelled by the model (ADR-007)."
        )


def group_by_premise(
    rows: Sequence[dict[str, Any]], kinds: set[str], batch: int
) -> list[list[dict[str, Any]]]:
    """Rows of the chosen kinds, grouped by identical premise, at most ``batch`` per group.

    Order is the input order, so the groups — and so the prompts and cache keys —
    are the same on every run over the same file.
    """
    by_premise: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        if row["kind"] in kinds:
            by_premise[row["premise"]].append(row)
    groups: list[list[dict[str, Any]]] = []
    for members in by_premise.values():
        for start in range(0, len(members), batch):
            groups.append(members[start : start + batch])
    return groups


def build_prompt(group: Sequence[dict[str, Any]]) -> str:
    lines = [f"PREMISE: {group[0]['premise']}", "", "HYPOTHESES:"]
    lines += [f"{i}. {row['hypothesis']}" for i, row in enumerate(group, start=1)]
    return "\n".join(lines)


def parse_labels(text: str, n: int) -> list[str] | None:
    """The model's labels in hypothesis order, or None when the answer is unusable.

    Unusable means: not JSON, a label outside :data:`LABELS`, or numbers that are
    not exactly 1..n once each. A partial answer is thrown away whole — a
    shifted index would silently put a label on the wrong pair.
    """
    start, end = text.find("{"), text.rfind("}")
    if start != -1 and end > start:
        text = text[start : end + 1]  # a model without JSON mode may wrap it in prose or a code fence
    try:
        payload = orjson.loads(text)
        items = payload["labels"]
        found = {int(item["i"]): str(item["label"]) for item in items}
    except (orjson.JSONDecodeError, KeyError, TypeError, ValueError):
        return None
    if len(items) != n or set(found) != set(range(1, n + 1)):
        return None
    if any(label not in LABELS for label in found.values()):
        return None
    return [found[i] for i in range(1, n + 1)]


def summarize(rows_out: Sequence[dict[str, Any]], kinds: set[str], attempted: set[str]) -> dict[str, Any]:
    """Label moves per kind. ``failed`` counts only pairs that were sent; the rest are ``not_attempted``."""
    agreement: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows_out:
        if row["kind"] not in kinds:
            continue
        if row["pair_id"] not in attempted:
            agreement[row["kind"]]["not_attempted"] += 1
        elif row.get("llm_label") is None:
            agreement[row["kind"]]["failed"] += 1
        else:
            agreement[row["kind"]][f"{row['distant_label']}->{row['llm_label']}"] += 1
    return {kind: dict(sorted(counts.items())) for kind, counts in sorted(agreement.items())}


def run_batch(
    client: Any, cache: Any, reqs: Sequence[Any], batch_id: str | None
) -> tuple[set[int], dict[str, Any]]:
    """Send the uncached requests as one Message Batch and cache every good answer.

    Returns the indexes of requests answered by this batch, and a record for the
    summary. Each answer passes the same one-model check as a live call (D-01)
    before it is written to the cache.
    """
    from verikg.common.llm import CachedLLMClient

    todo = [i for i, req in enumerate(reqs) if cache.get(req) is None]
    if not todo:
        print("every call is already cached; no batch sent", file=sys.stderr)
        return set(), {}
    print(f"{len(todo)} uncached call(s) go into one batch", file=sys.stderr)

    def status(bid: str, batch: Any) -> None:
        counts = batch.request_counts
        print(
            f"batch {bid}: {batch.processing_status} "
            f"(processing {counts.processing}, done {counts.succeeded}, errored {counts.errored})",
            file=sys.stderr,
        )

    seen: dict[str, str] = {}

    def remember(bid: str, batch: Any) -> None:
        seen["id"] = bid
        status(bid, batch)

    results = client.provider.complete_batch([reqs[i] for i in todo], batch_id=batch_id, on_status=remember)
    fresh: set[int] = set()
    errors: Counter[str] = Counter()
    for i, result in zip(todo, results, strict=True):
        if isinstance(result, str):
            errors[result] += 1
            continue
        CachedLLMClient._assert_same_model(reqs[i], result)
        cache.put(reqs[i], result)
        fresh.add(i)
    return fresh, {
        "batch_id": seen.get("id"),
        "sent": len(todo),
        "answered": len(fresh),
        "errors": dict(errors),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--data", type=Path, default=Path("data/detector/train.jsonl"))
    parser.add_argument("--splits", type=Path, default=Path("data/biored/splits.json"))
    parser.add_argument("--model", choices=sorted(MODELS), default="gpt-oss-120b")
    parser.add_argument("--kinds", default="pos", help="comma-separated pair kinds to relabel (default: pos)")
    parser.add_argument("--batch", type=int, default=12, help="hypotheses per call")
    parser.add_argument("--limit", type=int, default=None, help="only the first N groups (a pilot)")
    parser.add_argument("--calls-per-minute", type=int, default=3)
    parser.add_argument("--calls-per-day", type=int, default=None)
    parser.add_argument("--max-tokens", type=int, default=2048)
    parser.add_argument(
        "--thinking",
        choices=["minimal", "low", "medium", "high"],
        default="low",
        help="reasoning budget; for Claude, minimal turns thinking off (cheapest)",
    )
    parser.add_argument("--dry-run", action="store_true", help="count groups and calls, call nothing")
    parser.add_argument("--batch-api", action="store_true", help="Claude only: one Message Batch, half price")
    parser.add_argument("--batch-id", default=None, help="with --batch-api: collect this existing batch")
    args = parser.parse_args()

    if args.batch < 1:
        raise SystemExit("--batch must be at least 1")
    kinds = {k.strip() for k in args.kinds.split(",") if k.strip()}

    rows = read_jsonl(args.data)
    unknown = kinds - {r["kind"] for r in rows}
    if unknown:
        raise SystemExit(f"no rows of kind(s) {sorted(unknown)} in {args.data}")
    check_train_only(rows, set(orjson.loads(args.splits.read_bytes())["train"]))

    provider, model_id = MODELS[args.model]
    if (args.batch_api or args.batch_id) and provider != "anthropic":
        raise SystemExit("--batch-api / --batch-id work only with the Claude models")
    if args.batch_id:
        args.batch_api = True
    groups = group_by_premise(rows, kinds, args.batch)
    if args.limit is not None:
        groups = groups[: args.limit]
    n_pairs = sum(len(g) for g in groups)
    print(f"{n_pairs} pair(s) of kind {sorted(kinds)} in {len(groups)} call(s)", file=sys.stderr)
    if args.dry_run:
        return

    # Imported late so --dry-run and the unit tests need neither keys nor network.
    from dotenv import load_dotenv

    from verikg.common.cache import ResponseCache
    from verikg.common.llm import CachedLLMClient
    from verikg.common.llm_types import LLMRequest
    from verikg.common.providers import make_provider
    from verikg.common.providers.openai_compat import NO_JSON_SCHEMA_PROVIDERS
    from verikg.common.ratelimit import DailyLimitReached, RateLimitBudget

    load_dotenv()
    cache = ResponseCache(Path("runs/.cache"))
    client = CachedLLMClient(
        make_provider(provider),
        cache=cache,
        limiter=RateLimitBudget(calls_per_minute=args.calls_per_minute, calls_per_day=args.calls_per_day),
    )

    schema_mode = provider not in NO_JSON_SCHEMA_PROVIDERS
    # vLLM forces the schema but never shows it to the model; without the shape in the
    # prompt Qwen opened the array and then padded with spaces or closed it empty.
    show_shape = not schema_mode or provider == "modal"
    system_prompt = SYSTEM_PROMPT + JSON_INSTRUCTION if show_shape else SYSTEM_PROMPT
    reqs = [
        LLMRequest(
            provider=provider,
            model_id=model_id,
            prompt_text=build_prompt(group),
            system_prompt=system_prompt,
            temperature=0.0,
            max_tokens=args.max_tokens,
            response_format=LABEL_SCHEMA if schema_mode else None,
            thinking_level=None if provider == "modal" else args.thinking,
        )
        for group in groups
    ]

    batch_info: dict[str, Any] = {}
    fresh: set[int] = set()
    if args.batch_api:
        fresh, batch_info = run_batch(client, cache, reqs, args.batch_id)

    llm_labels: dict[str, str] = {}
    tokens = Counter[str]()
    failed_calls = 0
    stopped_early = False
    attempted: set[str] = set()
    for done, (group, req) in enumerate(zip(groups, reqs, strict=True), start=1):
        if args.batch_api:
            # Batch mode makes no live calls: an answer is in the cache or the call failed.
            hit = cache.get(req)
            attempted.update(row["pair_id"] for row in group)
            if hit is None:
                failed_calls += 1
                continue
            resp = hit
        else:
            try:
                resp = client.complete(req)
            except DailyLimitReached as exc:
                print(f"stopped after {done - 1} call(s): {exc}", file=sys.stderr)
                stopped_early = True
                break
            attempted.update(row["pair_id"] for row in group)
        bucket = "batch" if done - 1 in fresh else ("cached" if resp.cached else "live")
        tokens[bucket] += resp.input_tokens + resp.output_tokens
        labels = parse_labels(resp.text, len(group))
        if labels is None:
            failed_calls += 1
            continue
        for row, label in zip(group, labels, strict=True):
            llm_labels[row["pair_id"]] = label
        if done % 25 == 0:
            print(f"{done}/{len(groups)} calls", file=sys.stderr)

    rows_out: list[dict[str, Any]] = []
    for row in rows:
        new = dict(row)
        new_label = llm_labels.get(row["pair_id"])
        new["llm_label"] = new_label
        if new_label is not None:
            new["distant_label"] = row["label"]
            new["label"] = new_label
        elif row["kind"] in kinds:
            new["distant_label"] = row["label"]
        rows_out.append(new)

    stem = f"{args.data.stem}_llm_{args.model}"
    out = args.data.with_name(stem + ".jsonl")
    with out.open("wb") as fh:
        for row in rows_out:
            fh.write(orjson.dumps(row) + b"\n")

    summary = {
        "source": str(args.data),
        "model": f"{provider}:{model_id}",
        "thinking": None if provider == "modal" else args.thinking,
        "kinds": sorted(kinds),
        "groups_planned": len(groups),
        "pairs_planned": n_pairs,
        "pairs_relabelled": len(llm_labels),
        "failed_calls": failed_calls,
        "stopped_early": stopped_early,
        "tokens": dict(tokens),
        **({"batch": batch_info} if batch_info else {}),
        "agreement": summarize(rows_out, kinds, attempted),
        "note": "Added after the test freeze. Not pre-specified.",
    }
    summary_path = args.data.with_name(stem + ".summary.json")
    summary_path.write_bytes(orjson.dumps(summary, option=orjson.OPT_INDENT_2) + b"\n")
    print(orjson.dumps(summary, option=orjson.OPT_INDENT_2).decode(), file=sys.stderr)


if __name__ == "__main__":
    main()
