"""Unit tests for scripts/score_vsh.py using synthetic fixtures."""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

import orjson
import pytest

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "scripts"))

import score_vsh  # noqa: E402
from score_vsh import (  # noqa: E402
    _blank_type,
    _bootstrap,
    _matches_gold,
    _passes_both,
    _tally,
    _type_dropped,
)
from verikg.common.jsonl import write_rows  # noqa: E402
from verikg.common.schemas import Candidate, Verdict  # noqa: E402
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation  # noqa: E402

NOW = "2026-09-21T20:00:00Z"
PSG = "psg:pubmed:1:0"
NLI = "detect.nli_zeroshot.v1:test-model"
SHACL = "verify.shacl.v1"


def _cand(cand_id: str, attempt: int = 0, **kw: Any) -> Candidate:
    return Candidate(
        cand_id=f"cand:{cand_id:0>64}",
        passage_id=kw.get("passage_id", PSG),
        run_id="run_2026_09_21_aaaaaa",
        config_hash="cfg:0123456789ab",
        attempt_index=attempt,
        subject={"surface": kw.get("subject", "Aspirin"), "type": kw.get("subj_type", "Drug")},
        predicate={"surface": kw.get("predicate", "decreases")},
        object={"surface": kw.get("obj", "headache"), "type": kw.get("obj_type", "Disease")},
        span_start=0,
        span_end=10,
        span_text="test span.",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id="extract.v1#sha256:" + "a" * 64,
        raw_response_ref="cache:sha256:" + "b" * 64,
        retry_of=f"cand:{'0' * 64}" if attempt > 0 else None,
        triggering_reason="RANGE_VIOLATION" if attempt > 0 else None,
        created_at=NOW,
    )


def _verdict(cand_id: str, verifier_id: str, decision: str = "pass") -> Verdict:
    return Verdict(
        verdict_id=f"vdt:{cand_id}:{verifier_id.split(':')[0]}",
        cand_id=f"cand:{cand_id:0>64}",
        verifier_id=verifier_id,
        decision=decision,
        reason_code="RANGE_VIOLATION" if decision == "fail" else None,
        ts=NOW,
    )


def _both_pass(cand_id: str) -> list[Verdict]:
    return [_verdict(cand_id, NLI), _verdict(cand_id, SHACL)]


def _chain(root_id: str, accepted_id: str | None, root_reason: str = "RANGE_VIOLATION") -> dict[str, Any]:
    return {
        "chain_id": f"chain:{root_id:0>64}",
        "passage_id": PSG,
        "arm": "targeted",
        "budget": 3,
        "kind": "candidate",
        "root_cand_id": f"cand:{root_id:0>64}",
        "root_reason": root_reason,
        "termination": "accepted" if accepted_id else "budget_exhausted",
        "accepted_cand_id": f"cand:{accepted_id:0>64}" if accepted_id else None,
        "steps": [],
    }


def _gold(
    mentions1: list[str], mentions2: list[str], relation_type: str = "Negative_Correlation"
) -> ReferenceRelation:
    return ReferenceRelation(
        doc_id="doc:pubmed:1",
        passage_id=PSG,
        relation_type=relation_type,
        novelty="Novel",
        entity1=ReferenceEntity(ids=["C0001"], type="Drug", mentions=mentions1),
        entity2=ReferenceEntity(ids=["C0002"], type="Disease", mentions=mentions2),
    )


class TestMatchesGold:
    def test_exact(self) -> None:
        assert _matches_gold(_cand("1"), [_gold(["Aspirin"], ["headache"])]) is True

    def test_no_gold(self) -> None:
        assert _matches_gold(_cand("1"), []) is False

    def test_rel_needs_right_type(self) -> None:
        """'increases' maps to Positive_Correlation, so a Negative_Correlation gold misses under +rel."""
        cand = _cand("1", predicate="increases")
        rels = [_gold(["Aspirin"], ["headache"])]
        assert _matches_gold(cand, rels) is True
        assert _matches_gold(cand, rels, relation_aware=True) is False

    def test_rel_right_type(self) -> None:
        assert _matches_gold(_cand("1"), [_gold(["Aspirin"], ["headache"])], relation_aware=True) is True


class TestBlankType:
    def test_typed(self) -> None:
        assert _blank_type(_cand("1")) is False

    def test_null_object(self) -> None:
        assert _blank_type(_cand("1", obj_type=None)) is True

    def test_empty_subject(self) -> None:
        assert _blank_type(_cand("1", subj_type="")) is True

    def test_dropped_vs_root(self) -> None:
        root = _cand("1", obj_type="CellLine")
        assert _type_dropped(_cand("2", 1, obj_type=None), root) is True

    def test_inherited_blank_is_not_dropped(self) -> None:
        """The root already had no object type: the retry did not drop it."""
        root = _cand("1", obj_type=None)
        assert _type_dropped(_cand("2", 1, obj_type=None), root) is False


class TestPassesBoth:
    def test_both_pass(self) -> None:
        assert _passes_both(_both_pass("1")) is True

    def test_one_judge_missing(self) -> None:
        assert _passes_both([_verdict("1", SHACL)]) is False

    def test_one_fail(self) -> None:
        assert _passes_both([_verdict("1", NLI), _verdict("1", SHACL, "fail")]) is False


def _scenario() -> tuple[list[Candidate], list[dict[str, Any]], dict[str, list[Verdict]], dict[str, Any]]:
    """3 first-try passes (2 on gold), 3 chains: 1 gold recovery, 1 VSH with a dropped type, 1 failed."""
    cands = [
        _cand("01"),  # first try, gold
        _cand("02", subject="aspirin"),  # first try, gold
        _cand("03", subject="Ibuprofen", obj_type=None),  # first try, not gold, blank
        _cand("04", obj_type="CellLine"),  # root of chain 04
        _cand("05", subject="Caffeine"),  # root of chain 05
        _cand("06", subject="Caffeine"),  # root of chain 06, never recovered
        _cand("41", 1),  # recovery of 04, gold
        _cand("51", 1, subject="Caffeine", obj_type=None),  # recovery of 05, VSH, blank
    ]
    chains = [_chain("04", "41"), _chain("05", "51"), _chain("06", None)]
    verdicts = {f"cand:{i:0>64}": _both_pass(i) for i in ("01", "02", "03", "41", "51")}
    gold = {PSG: [_gold(["Aspirin"], ["headache"])]}
    return cands, chains, verdicts, gold


class TestTally:
    def test_counts(self) -> None:
        counts, recoveries = _tally(*_scenario())
        n = counts[PSG]
        assert n["first_try"] == 3
        assert n["first_try_gold_exact"] == 2
        assert n["first_try_blank"] == 1
        assert n["recovered"] == 2
        assert n["recovered_both_pass"] == 2
        assert n["recovered_gold_exact"] == 1
        assert n["vsh_exact"] == 1
        assert n["blank"] == 1
        assert n["blank_type_dropped"] == 1  # root 05 had object type Disease
        assert [r["gold_exact"] for r in recoveries] == [True, False]

    def test_inherited_blank_not_dropped(self) -> None:
        cands, chains, verdicts, gold = _scenario()
        root = f"cand:{'05':0>64}"
        cands = [c for c in cands if c.cand_id != root]
        cands.append(_cand("05", subject="Caffeine", obj_type=None))
        counts, _ = _tally(cands, chains, verdicts, gold)
        assert counts[PSG]["blank"] == 1
        assert counts[PSG]["blank_type_dropped"] == 0

    def test_not_both_pass_is_not_vsh(self) -> None:
        cands, chains, verdicts, gold = _scenario()
        verdicts[f"cand:{'51':0>64}"] = [_verdict("51", SHACL)]  # detect verdict missing
        counts, _ = _tally(cands, chains, verdicts, gold)
        assert counts[PSG]["recovered"] == 2
        assert counts[PSG]["recovered_both_pass"] == 1
        assert counts[PSG]["vsh_exact"] == 0

    def test_duplicate_accepted_counted_once(self) -> None:
        cands, chains, verdicts, gold = _scenario()
        counts, _ = _tally(cands, [*chains, _chain("05", "51")], verdicts, gold)
        assert counts[PSG]["recovered"] == 2


class TestFormatRepair:
    """A malformed first answer is re-asked; its triples are not recoveries."""

    def _repaired(self) -> tuple[list[Candidate], list[dict[str, Any]]]:
        psg2 = "psg:pubmed:2:0"
        cands = [
            _cand("71", 1, passage_id=psg2),  # format repair, accepted
            _cand("72", 1, passage_id=psg2),  # format repair, failed: root of chain 72
            _cand("73", 2, passage_id=psg2),  # retry of 72, accepted
            _cand("74", 1),  # attempt 1 in a passage with no format repair
        ]
        passage_chain = {
            "chain_id": f"chain:passage:{psg2}",
            "passage_id": psg2,
            "kind": "passage",
            "root_cand_id": None,
            "root_reason": "MALFORMED",
            "accepted_cand_id": None,
            "steps": [{"attempt_index": 1, "cand_id": None, "format_repair": True}],
        }
        retry_chain = {**_chain("72", "73"), "passage_id": psg2}
        retry_chain["steps"] = [{"attempt_index": 2, "cand_id": f"cand:{'73':0>64}"}]
        return cands, [passage_chain, retry_chain]

    def test_counts_only_unrejected_repair_triples(self) -> None:
        assert score_vsh._format_repair_accepted(*self._repaired()) == 1

    def test_no_passage_chain_counts_zero(self) -> None:
        cands, chains = _scenario()[:2]
        assert score_vsh._format_repair_accepted(cands, chains) == 0


class TestBootstrap:
    def test_point_and_gap(self) -> None:
        rows = [
            Counter(first_try=4, first_try_gold_exact=2, recovered=2, recovered_gold_exact=0, vsh_exact=2),
            Counter(first_try=2, first_try_gold_exact=1),
        ]
        stats = _bootstrap(rows, [[0, 1], [0, 0], [1, 1]])
        assert stats["first_try_gold_exact"]["value"] == pytest.approx(0.5)
        assert stats["first_try_gold_exact"]["matched"] == 3
        assert stats["recovered_gold_exact"]["value"] == 0.0
        assert stats["vsh_exact"]["value"] == 1.0
        assert stats["gap_exact"]["value"] == pytest.approx(0.5)

    def test_zero_denominator_skipped(self) -> None:
        """The draw [1, 1] has no recoveries, so it gives no recovered rate."""
        rows = [Counter(first_try=1, recovered=1), Counter(first_try=1)]
        stats = _bootstrap(rows, [[0, 1], [1, 1]])
        assert stats["recovered_gold_exact"]["valid_resamples"] == 1
        assert stats["first_try_gold_exact"]["valid_resamples"] == 2
        assert stats["gap_exact"]["valid_resamples"] == 1


def _write_run(tmp_path: Path, results: dict[str, Any] | None = None) -> tuple[Path, Path]:
    cands, chains, verdicts, gold = _scenario()
    run = tmp_path / "run_2026_09_21_aaaaaa"
    data = tmp_path / "biored"
    run.mkdir()
    data.mkdir()
    config = {"config": {"run": {"seed": 7, "split": "dev"}, "retry": {"arm": "targeted"}}}
    config["config"]["eval"] = {"bootstrap_resamples": 50}
    (run / "config.json").write_text(json.dumps(config), encoding="utf-8")
    write_rows(run / "candidates.jsonl", cands, table="candidates")
    write_rows(run / "verdicts.jsonl", [v for vs in verdicts.values() for v in vs], table="verdicts")
    (run / "trajectories.jsonl").write_text("".join(json.dumps(c) + "\n" for c in chains), encoding="utf-8")
    if results is not None:
        (run / "results.json").write_text(json.dumps(results), encoding="utf-8")
    (data / "splits.json").write_text(json.dumps({"dev": [PSG]}), encoding="utf-8")
    (data / "reference_relations.jsonl").write_text(gold[PSG][0].model_dump_json() + "\n", encoding="utf-8")
    return run, data


def _main(monkeypatch: pytest.MonkeyPatch, *argv: str) -> None:
    monkeypatch.setattr(sys, "argv", ["score_vsh.py", *argv])
    score_vsh.main()


class TestMain:
    def test_writes_report(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        run, data = _write_run(tmp_path, {"n_recovered": 2, "n_accepted_attempt0": 3})
        _main(monkeypatch, str(run), "--data", str(data))
        report = orjson.loads((run / "vsh.json").read_bytes())
        assert report["metric"] == "vsh.v1"
        assert report["derived_from"] == run.name
        assert report["n_recovered"] == 2
        assert report["n_first_try_accepted"] == 3
        assert report["vsh_rate"]["exact"]["matched"] == 1
        assert report["gold_match"]["exact"]["recovered"]["value"] == pytest.approx(0.5)
        assert report["gold_match"]["exact"]["first_try"]["value"] == pytest.approx(2 / 3)
        assert report["blank_type"]["n_recovered"] == 1
        assert report["bootstrap"]["unit"] == "passage"
        assert report["bootstrap"]["resamples"] == 50

    def test_refuses_overwrite(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        run, data = _write_run(tmp_path)
        _main(monkeypatch, str(run), "--data", str(data))
        with pytest.raises(SystemExit, match="--force"):
            _main(monkeypatch, str(run), "--data", str(data))
        _main(monkeypatch, str(run), "--data", str(data), "--force")

    def test_results_mismatch_exits(self, tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
        run, data = _write_run(tmp_path, {"n_recovered": 5})
        with pytest.raises(SystemExit, match="n_recovered"):
            _main(monkeypatch, str(run), "--data", str(data))
        assert not (run / "vsh.json").exists()
