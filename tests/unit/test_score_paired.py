"""Unit tests for scripts/score_paired.py using synthetic fixtures."""

from __future__ import annotations

import json
import math
import sys
from pathlib import Path
from typing import Any

import orjson
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

from score_paired import (  # noqa: E402
    Family,
    arm_summary,
    binom_two_sided,
    build_families,
    changes,
    cross_checks,
    load_run,
    main,
    match_families,
    mcnemar,
    pair_report,
    paired_bootstrap,
    sign_test,
)
from verikg.common.jsonl import write_rows  # noqa: E402
from verikg.common.schemas import Candidate  # noqa: E402
from verikg.ingest.biored import REFERENCE_FILE, SPLITS_FILE, ReferenceEntity, ReferenceRelation  # noqa: E402

NOW = "2026-09-21T20:00:00Z"
PSG = "psg:pubmed:1:0"


def _id(*parts: str) -> str:
    """A valid cand_id from readable parts (hex-encoded, so letters are allowed)."""
    return "cand:" + "".join(parts).encode().hex().rjust(64, "0")


def _cand(cand_id: str, attempt: int = 0, run_id: str = "run_2026_09_21_aaaaaa", **kw: Any) -> Candidate:
    return Candidate(
        cand_id=cand_id,
        passage_id=kw.get("passage_id", PSG),
        run_id=run_id,
        config_hash="cfg:0123456789ab",
        attempt_index=attempt,
        subject={"surface": kw.get("subject", "Aspirin"), "type": kw.get("subj_type", "Drug")},
        predicate={"surface": kw.get("predicate", "treats")},
        object={"surface": kw.get("obj", "headache"), "type": kw.get("obj_type", "Disease")},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref="cache:sha256:" + "b" * 64,
        retry_of=_id("0") if attempt > 0 else None,
        triggering_reason="RELATION_UNKNOWN" if attempt > 0 else None,
        created_at=NOW,
    )


def _step(
    attempt: int, cand_id: str | None = None, cached: bool = False, tokens: int = 100
) -> dict[str, Any]:
    return {
        "attempt_index": attempt,
        "cand_id": cand_id,
        "cached": cached,
        "input_tokens": tokens,
        "output_tokens": tokens // 2,
        "temperature": 0.0,
    }


def _chain(
    root_id: str | None,
    n_steps: int,
    accepted_id: str | None = None,
    passage_id: str = PSG,
    chain_id: str | None = None,
    parent: str | None = None,
) -> dict[str, Any]:
    steps = [_step(i + 1) for i in range(n_steps)]
    if accepted_id is not None:
        steps[-1]["cand_id"] = accepted_id
    return {
        "chain_id": chain_id or f"chain:{root_id}",
        "parent_chain_id": parent,
        "passage_id": passage_id,
        "kind": "candidate" if root_id else "passage",
        "root_cand_id": root_id,
        "root_reason": "RELATION_UNKNOWN" if root_id else "MALFORMED_OUTPUT",
        "accepted_cand_id": accepted_id,
        "termination": "accepted" if accepted_id else "budget_exhausted",
        "steps": steps,
    }


def _gold(subject: str, obj: str) -> ReferenceRelation:
    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id=PSG,
        relation_type="Negative_Correlation",
        novelty="Novel",
        entity1=ReferenceEntity(ids=["C0001"], type="Drug", mentions=[subject]),
        entity2=ReferenceEntity(ids=["C0002"], type="Disease", mentions=[obj]),
    )


# Three roots shared by both arms (A, B, C) plus D, rejected only in arm 2.
# Arm 1: A recovered in 1 step, B recovered in 2 (object changed), C fails after 1.
# Arm 2: A fails after 2, B recovered in 1, C recovered in 2.
ROOTS = {"A": "x", "B": "y", "C": "z", "D": "w"}
PLAN: dict[str, dict[str, tuple[int, bool]]] = {
    "1": {"A": (1, True), "B": (2, True), "C": (1, False)},
    "2": {"A": (2, False), "B": (1, True), "C": (2, True), "D": (1, False)},
}


def _arm(digit: str) -> tuple[list[Candidate], list[dict[str, Any]]]:
    run_id = f"run_2026_09_2{digit}_{digit * 6}"
    cands = [_cand(_id(digit, "ff"), run_id=run_id, subject="kept")]
    chains = []
    for name, (n_steps, ok) in PLAN[digit].items():
        root = _cand(_id(digit, name, "0"), run_id=run_id, subject=name, obj=ROOTS[name])
        cands.append(root)
        acc_id = None
        if ok:
            acc_id = _id(digit, name, "1")
            obj = ROOTS[name] + "2" if name == "B" and digit == "1" else ROOTS[name]
            cands.append(
                _cand(acc_id, attempt=n_steps, run_id=run_id, subject=name, obj=obj, predicate="causes")
            )
        chains.append(_chain(root.cand_id, n_steps, acc_id))
    return cands, chains


def _families(digit: str) -> dict[Any, Family]:
    families, _ = build_families(*_arm(digit))
    return families


class TestBinomial:
    def test_known_values(self) -> None:
        assert binom_two_sided(4, 15) == pytest.approx(2 * 1941 / 2**15)
        assert binom_two_sided(2, 19) == pytest.approx(2 * 191 / 2**19)
        assert binom_two_sided(0, 3) == pytest.approx(0.25)

    def test_symmetric_and_capped(self) -> None:
        assert binom_two_sided(11, 15) == binom_two_sided(4, 15)
        assert binom_two_sided(5, 10) == 1.0
        assert binom_two_sided(0, 0) == 1.0

    def test_matches_brute_force(self) -> None:
        """Two-sided = twice the smaller tail, capped at 1."""
        for n in range(1, 12):
            for k in range(n + 1):
                lo = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
                hi = sum(math.comb(n, i) for i in range(k, n + 1)) / 2**n
                assert binom_two_sided(k, n) == pytest.approx(min(1.0, 2 * min(lo, hi)))


class TestSignTestAndMcNemar:
    def test_ties_dropped(self) -> None:
        result = sign_test([-2, -1, 0, 0, 1, -1])
        assert (result["n_plus"], result["n_minus"], result["n_ties"], result["n_untied"]) == (1, 3, 2, 4)
        assert result["p_two_sided"] == pytest.approx(binom_two_sided(1, 4))

    def test_all_ties(self) -> None:
        assert sign_test([0, 0])["p_two_sided"] == 1.0

    def test_mcnemar_cells(self) -> None:
        pairs = [(True, True), (True, False), (True, False), (False, True), (False, False)]
        result = mcnemar(pairs)
        assert (result["both"], result["b"], result["c"], result["neither"]) == (1, 2, 1, 1)
        assert result["a_only"] == result["b"]
        assert result["p_exact"] == pytest.approx(binom_two_sided(2, 3))


class TestPairedBootstrap:
    def test_value_and_percentiles(self) -> None:
        draws = [[0, 0], [1, 1], [0, 1], [1, 0]]
        result = paired_bootstrap([-3.0, 1.0], draws)
        assert result["value"] == -2.0
        assert result["valid_resamples"] == 4
        # Resampled totals: -6, 2, -2, -2 -> sorted [-6, -2, -2, 2].
        assert result["ci_low"] == pytest.approx(-6 + 4 * 0.025 * 3)
        assert result["ci_high"] == pytest.approx(-2 + 4 * (0.975 * 3 - 2))

    def test_no_draws(self) -> None:
        result = paired_bootstrap([], [])
        assert result["ci_low"] is None and result["ci_high"] is None


class TestChanges:
    def test_predicate_compares_normalised(self) -> None:
        root = _cand(_id("1"), predicate="associated with")
        flags = changes(root, _cand(_id("2"), attempt=1, predicate="associated_with"))
        assert flags["predicate_changed"] is False
        assert flags["predicate_surface_changed"] is True

    def test_surface_uses_exact_normalisation(self) -> None:
        root = _cand(_id("1"), subject="Aspirin", obj="headache")
        same = changes(root, _cand(_id("2"), attempt=1, subject=" ASPIRIN.", obj="Headache"))
        assert not (same["subject_changed"] or same["object_changed"] or same["entity_changed"])
        other = changes(root, _cand(_id("3"), attempt=1, obj="migraine"))
        assert other["object_changed"] and other["entity_changed"] and not other["subject_changed"]

    def test_swap_is_not_an_entity_change(self) -> None:
        root = _cand(_id("1"), subject="Aspirin", obj="headache", subj_type="Drug", obj_type="Disease")
        flipped = _cand(
            _id("2"), attempt=1, subject="headache", obj="Aspirin", subj_type="Disease", obj_type="Drug"
        )
        flags = changes(root, flipped)
        assert flags["swapped"] and flags["subject_changed"] and flags["object_changed"]
        assert not flags["entity_changed"]
        assert not flags["type_changed"]  # types compared crosswise

    def test_type_blanked_filled_replaced(self) -> None:
        root = _cand(_id("1"), subj_type="Drug", obj_type=None)
        blanked = changes(root, _cand(_id("2"), attempt=1, subj_type="", obj_type=None))
        assert blanked["type_blanked"] and blanked["type_changed"] and not blanked["type_filled"]
        filled = changes(root, _cand(_id("3"), attempt=1, subj_type="Drug", obj_type="Disease"))
        assert filled["type_filled"] and not filled["type_blanked"]
        replaced = changes(root, _cand(_id("4"), attempt=1, subj_type="Chemical", obj_type=None))
        assert replaced["type_replaced"] and not replaced["type_blanked"]
        assert not changes(root, _cand(_id("5"), attempt=1, subj_type=" Drug ", obj_type=""))["type_changed"]


class TestFamilies:
    def test_roots_match_by_content_not_id(self) -> None:
        matched, only_a, only_b = match_families(_families("1"), _families("2"))
        assert [fa.root.subject.surface for fa, _ in matched if fa.root] == ["A", "B", "C"]
        assert all(fa.root and fb.root and fa.root.cand_id != fb.root.cand_id for fa, fb in matched)
        assert only_a == [] and [f.root.subject.surface for f in only_b if f.root] == ["D"]

    def test_child_chain_folds_into_passage_chain(self) -> None:
        cands, chains = _arm("1")
        child_root = _cand(_id("1", "p", "0"), attempt=1, subject="P")
        child_acc = _cand(_id("1", "p", "1"), attempt=2, subject="P", predicate="causes")
        parent = _chain(None, 1, chain_id=f"chain:passage:{PSG}")
        child = _chain(child_root.cand_id, 1, child_acc.cand_id, parent=parent["chain_id"])
        families, n_children = build_families([*cands, child_root, child_acc], [*chains, parent, child])
        assert n_children == 1
        fam = families[("passage", PSG)]
        assert fam.root is None and fam.calls == 2 and fam.recovered
        assert fam.tokens == 2 * 150
        assert arm_summary(families, {})["n_passage_families_skipped"] == 1

    def test_duplicate_root_content_raises(self) -> None:
        cands, chains = _arm("1")
        twin = _cand(_id("1", "A", "9"), subject="A", obj="x")
        with pytest.raises(ValueError, match="same root content"):
            build_families([*cands, twin], [*chains, _chain(twin.cand_id, 1)])

    def test_missing_accepted_raises(self) -> None:
        cands, chains = _arm("1")
        with pytest.raises(ValueError, match="accepted"):
            build_families(cands, [*chains, _chain(cands[0].cand_id, 1, _id("dead"))])

    def test_dangling_parent_raises(self) -> None:
        cands, chains = _arm("1")
        with pytest.raises(ValueError, match="missing or cyclic"):
            build_families(cands, [*chains, _chain(None, 1, chain_id="orphan", parent="chain:nowhere")])


class TestPairReport:
    def test_calls_tokens_and_tests(self) -> None:
        report = pair_report(_families("1"), _families("2"), [PSG], [[0], [0]])
        m = report["matching"]
        assert m["n_matched"] == 3 and m["n_unmatched"] == {"a": 0, "b": 1}
        assert m["n_same_root_cand_id"] == 0
        # Per-root call differences: A 1-2, B 2-1, C 1-2.
        assert [r["call_difference"] for r in report["roots"]] == [-1, 1, -1]
        st = report["calls"]["sign_test"]
        assert (st["n_plus"], st["n_minus"], st["n_ties"]) == (1, 2, 0)
        assert report["calls"]["difference"]["value"] == -1
        assert report["tokens"]["difference"]["value"] == -150
        # One passage: every draw is the full sample, so the CI collapses to the point.
        assert report["calls"]["difference"]["ci_low"] == report["calls"]["difference"]["ci_high"] == -1
        rec = report["recovery"]
        assert (rec["both"], rec["b"], rec["c"], rec["neither"]) == (1, 1, 1, 0)
        assert rec["by_cell"]["a_only"] == {
            "n": 1,
            "calls_a": 1,
            "calls_b": 2,
            "tokens_a": 150,
            "tokens_b": 300,
        }
        # Totals include the unmatched root D; matched totals do not.
        assert report["totals"]["b"]["calls"] == 6 and report["matched_totals"]["b"]["calls"] == 5

    def test_passage_outside_bootstrap_set_raises(self) -> None:
        with pytest.raises(ValueError, match="bootstrap passage set"):
            pair_report(_families("1"), _families("2"), ["psg:other"], [[0]])


class TestArmSummary:
    def test_changes_and_gold(self) -> None:
        gold = {PSG: [_gold("A", "x"), _gold("C", "z")]}
        summary = arm_summary(_families("1"), gold)
        assert summary["n_rejected_roots"] == 3 and summary["n_recovered"] == 2
        g = summary["gold_exact"]
        assert g["n_rejected_roots_matching"] == 2  # A and C
        assert g["n_recovered_roots_matching"] == 1  # A (B's root is not gold)
        assert g["n_recovered_accepted_matching"] == 1
        assert g["recovered_root_to_accepted"] == {"kept": 1, "lost": 0, "gained": 0, "neither": 1}
        ch = summary["changes"]
        assert ch["n_predicate_changed"] == 2 and ch["n_object_changed"] == 1 and ch["n_entity_changed"] == 1
        assert ch["n_subject_changed"] == 0 and ch["n_type_changed"] == 0
        assert [r["root"]["subject"]["surface"] for r in summary["recoveries"]] == ["A", "B"]


def _config(digit: str, arm: str, threshold: float = 0.0) -> dict[str, Any]:
    return {
        "run_id": f"run_2026_09_2{digit}_{digit * 6}",
        "config": {
            "run": {"split": "dev", "seed": 7},
            "eval": {"bootstrap_resamples": 20},
            "llm": {"model_id": "test-model"},
            "extract": {"prompt": "prompts/extract.v2.md"},
            "detect": {"threshold": threshold},
            "retry": {"arm": arm, "budget": 3},
        },
    }


def _write_run(root: Path, digit: str, arm: str, threshold: float = 0.0) -> Path:
    run = root / f"run_{arm}_{digit}"
    run.mkdir()
    cands, chains = _arm(digit)
    (run / "config.json").write_text(json.dumps(_config(digit, arm, threshold)), encoding="utf-8")
    write_rows(run / "candidates.jsonl", cands, table="candidates")
    (run / "trajectories.jsonl").write_text("".join(json.dumps(c) + "\n" for c in chains), encoding="utf-8")
    return run


def _write_data(root: Path) -> Path:
    data = root / "biored"
    data.mkdir()
    (data / SPLITS_FILE).write_text(json.dumps({"dev": [PSG, "psg:pubmed:2:0"]}), encoding="utf-8")
    (data / REFERENCE_FILE).write_text(_gold("A", "x").model_dump_json() + "\n", encoding="utf-8")
    return data


class TestCrossChecks:
    def test_mismatch_is_reported_not_forced(self, tmp_path: Path) -> None:
        run_dir = _write_run(tmp_path, "1", "targeted")
        results = {
            "extra_calls": 99,
            "extra_api_calls": 4,
            "extra_input_tokens": 400,
            "extra_output_tokens": 200,
        }
        (run_dir / "results.json").write_text(json.dumps(results), encoding="utf-8")
        run = load_run(run_dir)
        checks = {c["field"]: c for c in cross_checks(run, arm_summary(run.families, {}))}
        assert checks["extra_calls"] == {
            "source": "results.json",
            "field": "extra_calls",
            "ours": 4,
            "theirs": 99,
            "ok": False,
        }
        assert checks["extra_api_calls"]["ok"] and checks["extra_input_tokens"]["ok"]
        assert checks["extra_output_tokens"]["ok"]


class TestMain:
    def _argv(
        self, out: Path, data: Path, *pairs: tuple[Path, Path], extra: tuple[str, ...] = ()
    ) -> list[str]:
        argv = ["score_paired.py", "--out", str(out), "--data", str(data), *extra]
        for a, b in pairs:
            argv += ["--pair", str(a), str(b)]
        return argv

    def test_end_to_end(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        targeted, random = _write_run(tmp_path, "1", "targeted"), _write_run(tmp_path, "2", "random")
        data, out = _write_data(tmp_path), tmp_path / "paired.json"
        monkeypatch.setattr(sys, "argv", self._argv(out, data, (targeted, random)))
        main()
        report = orjson.loads(out.read_bytes())

        assert report["metric"] == "paired.v1"
        assert report["derived_from"] == [targeted.name, random.name]
        assert report["split"] == "dev"
        assert "child chains" in report["note"].lower()
        assert report["bootstrap"]["seed"] == 7 and report["bootstrap"]["resamples"] == 20
        pair = report["pairs"]["targeted_vs_random@0.0"]
        assert pair["n_passages"] == 2  # whole split, including the passage with no chains
        assert pair["matching"]["attempt0_identical"] is False  # random also rejected D
        assert pair["calls"]["difference"]["valid_resamples"] == 20
        assert report["arms"][targeted.name]["gold_exact"]["n_rejected_roots_matching"] == 1
        assert report["arms"][random.name]["n_rejected_roots"] == 4
        assert report["arms"][targeted.name]["cross_checks"] == []

        with pytest.raises(SystemExit, match="--force"):
            main()
        monkeypatch.setattr(sys, "argv", self._argv(out, data, (targeted, random), extra=("--force",)))
        main()

    def test_config_disagreement_exits(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        targeted = _write_run(tmp_path, "1", "targeted", threshold=0.5)
        random = _write_run(tmp_path, "2", "random", threshold=0.0)
        data = _write_data(tmp_path)
        monkeypatch.setattr(sys, "argv", self._argv(tmp_path / "paired.json", data, (targeted, random)))
        with pytest.raises(SystemExit, match=r"detect\.threshold"):
            main()
        assert not (tmp_path / "paired.json").exists()
