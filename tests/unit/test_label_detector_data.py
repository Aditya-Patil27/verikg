"""Unit tests for scripts/label_detector_data.py. No network, no keys."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import orjson
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from label_detector_data import (  # noqa: E402
    MODELS,
    build_prompt,
    check_train_only,
    group_by_premise,
    parse_labels,
    summarize,
)


def _row(pair_id: str, premise: str, kind: str = "pos", passage: str = "psg:pubmed:1:0") -> dict[str, Any]:
    return {
        "pair_id": pair_id,
        "passage_id": passage,
        "premise": premise,
        "hypothesis": f"hyp {pair_id}",
        "label": "entailment" if kind == "pos" else "neutral",
        "kind": kind,
    }


def test_groups_share_a_premise_and_respect_batch_and_kind() -> None:
    rows = [_row(f"p{i}", "A") for i in range(5)] + [_row("q", "B"), _row("n", "A", kind="n1")]
    groups = group_by_premise(rows, {"pos"}, batch=2)
    assert [[r["pair_id"] for r in g] for g in groups] == [["p0", "p1"], ["p2", "p3"], ["p4"], ["q"]]


def test_prompt_numbers_hypotheses_from_one() -> None:
    prompt = build_prompt([_row("a", "Premise."), _row("b", "Premise.")])
    assert prompt.startswith("PREMISE: Premise.")
    assert "1. hyp a" in prompt and "2. hyp b" in prompt


def _answer(pairs: list[tuple[int, str]]) -> str:
    return orjson.dumps({"labels": [{"i": i, "label": lab} for i, lab in pairs]}).decode()


def test_parse_returns_labels_in_hypothesis_order() -> None:
    assert parse_labels(_answer([(2, "neutral"), (1, "entailment")]), 2) == ["entailment", "neutral"]


def test_parse_reads_json_wrapped_in_a_code_fence() -> None:
    nl = chr(10)
    fence = "`" * 3
    text = f"Here you go:{nl}{fence}json{nl}" + _answer([(1, "neutral")]) + f"{nl}{fence}"
    assert parse_labels(text, 1) == ["neutral"]


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        _answer([(1, "entailment")]),  # one missing
        _answer([(1, "entailment"), (1, "neutral")]),  # duplicate index
        _answer([(1, "entailment"), (3, "neutral")]),  # shifted index
        _answer([(1, "entailment"), (2, "maybe")]),  # unknown label
        '{"other": []}',
    ],
)
def test_parse_rejects_unusable_answers_whole(text: str) -> None:
    assert parse_labels(text, 2) is None


def test_refuses_non_train_passages() -> None:
    rows = [_row("a", "A", passage="psg:pubmed:1:0"), _row("b", "B", passage="psg:pubmed:999:0")]
    with pytest.raises(SystemExit, match="not in the train split"):
        check_train_only(rows, {"psg:pubmed:1:0"})
    check_train_only(rows[:1], {"psg:pubmed:1:0"})


def test_summary_counts_flips_and_failures() -> None:
    rows = [
        {"pair_id": "a", "kind": "pos", "distant_label": "entailment", "llm_label": "neutral"},
        {"pair_id": "b", "kind": "pos", "distant_label": "entailment", "llm_label": "entailment"},
        {"pair_id": "c", "kind": "pos", "distant_label": "entailment", "llm_label": None},
        {"pair_id": "d", "kind": "pos", "distant_label": "entailment", "llm_label": None},
        {"pair_id": "e", "kind": "n2", "label": "neutral", "llm_label": None},
    ]
    assert summarize(rows, {"pos"}, attempted={"a", "b", "c"}) == {
        "pos": {"entailment->entailment": 1, "entailment->neutral": 1, "failed": 1, "not_attempted": 1}
    }


def test_claude_presets_are_the_approved_models_only() -> None:
    from verikg.common.providers.claude import ALLOWED_MODELS

    claude = {model for provider, model in MODELS.values() if provider == "anthropic"}
    assert claude <= ALLOWED_MODELS
