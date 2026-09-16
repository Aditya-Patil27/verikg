"""Entity-pair match metric (verikg.eval.pair_match).

Every test writes into ``tmp_path``; nothing reads the repo's real data/ or runs/.
"""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path

import orjson
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from typer.testing import CliRunner

from verikg.cli import app
from verikg.common.jsonl import write_rows
from verikg.common.schemas import Candidate, Term
from verikg.eval.pair_match import (
    OUTPUT_FILENAME,
    PassageScore,
    bootstrap_cis,
    bootstrap_indices,
    metrics,
    normalize_exact,
    normalize_relaxed,
    score_passage,
    score_run,
    write_report,
)
from verikg.ingest.biored import ReferenceEntity, ReferenceRelation

RUN_ID = "run_2026_09_14_abcdef"
PSG_A = "psg:pubmed:1:0"
PSG_B = "psg:pubmed:2:0"


def rel(e1: tuple[str, list[str]], e2: tuple[str, list[str]], passage: str = PSG_A) -> ReferenceRelation:
    return ReferenceRelation(
        doc_id=f"doc:pubmed:{passage.split(':')[2]}",
        passage_id=passage,
        relation_type="Association",
        novelty="No",
        entity1=ReferenceEntity(ids=[e1[0]], type="Chemical", mentions=e1[1]),
        entity2=ReferenceEntity(ids=[e2[0]], type="Disease", mentions=e2[1]),
    )


ASPIRIN = ("C1", ["Aspirin", "ASA"])
HEADACHE = ("D1", ["headache", "headaches"])
FEVER = ("D2", ["fever"])


# --------------------------------------------------------------------------- #
# Normalisation
# --------------------------------------------------------------------------- #
def test_exact_normalisation() -> None:
    assert normalize_exact('  "Aspirin".  ') == "aspirin"
    assert normalize_exact("Type  II\n diabetes") == "type ii diabetes"
    assert normalize_exact("\u201cHNF-6\u201d") == "hnf-6"
    assert normalize_relaxed("HNF\u20106") == normalize_relaxed("HNF-6")
    assert normalize_exact("...") == ""


def test_relaxed_normalisation() -> None:
    assert normalize_relaxed("HNF-6") == normalize_relaxed("HNF 6") == normalize_relaxed("hnf6")
    assert normalize_relaxed("Tumors") == normalize_relaxed("tumor")
    assert normalize_relaxed("illness") == "illness"
    assert normalize_relaxed("cas") == "cas"  # too short to de-pluralise
    assert normalize_exact("tumors") != normalize_exact("tumor")


def test_relaxed_matches_plural_that_exact_misses() -> None:
    rels = [rel(("C1", ["aspirin"]), ("D1", ["migraine"]))]
    cands = [("Aspirin", "migraines")]
    assert score_passage(cands, rels, normalize_exact).n_candidates_matched == 0
    assert score_passage(cands, rels, normalize_relaxed).n_candidates_matched == 1


def test_contains_matches_a_mention_wrapped_in_a_longer_phrase() -> None:
    rels = [rel(ASPIRIN, HEADACHE)]
    cands = [("low-dose aspirin", "tension headache")]
    assert score_passage(cands, rels, normalize_exact).n_candidates_matched == 0
    assert score_passage(cands, rels, normalize_exact, contains=True).n_candidates_matched == 1


def test_contains_needs_whole_words_and_skips_very_short_mentions() -> None:
    rels = [rel(("C9", ["NO", "nitric oxide"]), HEADACHE), rel(("C1", ["ASA"]), FEVER)]

    def matched(subject: str, obj: str) -> int:
        return score_passage([(subject, obj)], rels, normalize_exact, contains=True).n_candidates_matched

    assert matched("vasa recta", "fever") == 0  # "asa" inside "vasa" is not a whole word
    assert matched("NO synthase", "headache") == 0  # "no" is too short to look for inside a phrase
    assert matched("inhaled nitric oxide", "headache") == 1  # the full name still hits
    assert matched("NO", "headache") == 1  # an exact short symbol still matches by equality


# --------------------------------------------------------------------------- #
# Per-passage scoring
# --------------------------------------------------------------------------- #
def test_match_in_either_order() -> None:
    rels = [rel(ASPIRIN, HEADACHE)]
    forward = score_passage([("aspirin", "headache")], rels, normalize_exact)
    backward = score_passage([("Headaches", "ASA")], rels, normalize_exact)
    assert forward.n_candidates_matched == backward.n_candidates_matched == 1
    assert forward.n_relations_matched == backward.n_relations_matched == 1


def test_same_entity_is_not_a_pair_match() -> None:
    rels = [rel(ASPIRIN, HEADACHE)]
    score = score_passage([("Aspirin", "ASA"), ("aspirin", "aspirin")], rels, normalize_exact)
    assert score.n_candidates_matched == 0
    assert score.n_same_entity == 2
    assert score.n_relations_matched == 0


def test_self_relation_excluded_from_recall() -> None:
    rels = [rel(ASPIRIN, ("C1", ["Aspirin"])), rel(ASPIRIN, HEADACHE)]
    score = score_passage([], rels, normalize_exact)
    assert score.n_relations == 1
    assert score.n_self_relations_excluded == 1


def test_duplicates_do_not_inflate_pair_precision() -> None:
    rels = [rel(ASPIRIN, HEADACHE)]
    cands = [
        ("aspirin", "headache"),
        ("Aspirin", "headache."),
        ("headache", "aspirin"),
        ("aspirin", "cancer"),
    ]
    score = score_passage(cands, rels, normalize_exact)
    assert (score.n_candidates_matched, score.n_candidates) == (3, 4)
    assert (score.n_pairs_matched, score.n_pairs) == (1, 2)


def test_unmatched_relation_and_wrong_pair() -> None:
    rels = [rel(ASPIRIN, HEADACHE), rel(ASPIRIN, FEVER)]
    score = score_passage([("aspirin", "fever")], rels, normalize_exact)
    assert (score.n_relations_matched, score.n_relations) == (1, 2)


def test_metrics_undefined_without_denominator() -> None:
    m = metrics([PassageScore(n_relations=2)])
    assert m["triple_precision"] is None and m["f1"] is None
    assert m["relation_recall"] == 0.0


# --------------------------------------------------------------------------- #
# Bootstrap
# --------------------------------------------------------------------------- #
SCORES = [
    PassageScore(n_candidates=4, n_candidates_matched=2, n_pairs=3, n_pairs_matched=2, n_relations=5,
                 n_relations_matched=2),
    PassageScore(n_candidates=0, n_relations=3),
    PassageScore(n_candidates=2, n_candidates_matched=1, n_pairs=2, n_pairs_matched=1, n_relations=2,
                 n_relations_matched=1),
    PassageScore(n_candidates=3, n_candidates_matched=3, n_pairs=2, n_pairs_matched=2, n_relations=4,
                 n_relations_matched=3),
]  # fmt: skip


def test_bootstrap_is_deterministic_and_contains_point() -> None:
    first = bootstrap_cis(SCORES, bootstrap_indices(len(SCORES), 500, seed=11))
    second = bootstrap_cis(SCORES, bootstrap_indices(len(SCORES), 500, seed=11))
    assert first == second
    assert bootstrap_indices(len(SCORES), 50, seed=11) != bootstrap_indices(len(SCORES), 50, seed=12)
    point = metrics(SCORES)
    for name, (low, high, valid) in first.items():
        value = point[name]
        assert low is not None and high is not None and value is not None
        assert low <= value <= high
        assert 0 < valid <= 500  # no-candidate resamples are skipped


# --------------------------------------------------------------------------- #
# Properties
# --------------------------------------------------------------------------- #
@st.composite
def passage_scores(draw: st.DrawFn) -> PassageScore:
    n_cand = draw(st.integers(0, 6))
    n_pairs = draw(st.integers(0 if n_cand == 0 else 1, n_cand))
    n_rel = draw(st.integers(0, 6))
    return PassageScore(
        n_candidates=n_cand,
        n_candidates_matched=draw(st.integers(0, n_cand)),
        n_pairs=n_pairs,
        n_pairs_matched=draw(st.integers(0, n_pairs)),
        n_relations=n_rel,
        n_relations_matched=draw(st.integers(0, n_rel)),
    )


@settings(max_examples=60, deadline=None)
@given(st.lists(passage_scores(), min_size=1, max_size=12), st.integers(0, 2**32))
def test_rates_bounded_and_ci_brackets_point(scores: list[PassageScore], seed: int) -> None:
    point = metrics(scores)
    cis = bootstrap_cis(scores, bootstrap_indices(len(scores), 200, seed))
    for name, value in point.items():
        low, high, _ = cis[name]
        if value is None:
            continue
        assert 0.0 <= value <= 1.0
        assert low is not None and high is not None
        assert 0.0 <= low <= value <= high <= 1.0


SURFACES = st.sampled_from(
    [
        "aspirin",
        "ASA",
        "headache",
        "Headaches",
        "fever",
        "HNF-6",
        "hnf 6",
        "x",
        "low-dose aspirin",
        "tension headache",
    ]
)


@settings(max_examples=100, deadline=None)
@given(st.lists(st.tuples(SURFACES, SURFACES), max_size=8))
def test_score_passage_counts_stay_consistent(cands: list[tuple[str, str]]) -> None:
    rels = [rel(ASPIRIN, HEADACHE), rel(("G1", ["HNF-6"]), FEVER)]
    for normalize, contains in (
        (normalize_exact, False),
        (normalize_relaxed, False),
        (normalize_exact, True),
    ):
        s = score_passage(cands, rels, normalize, contains=contains)
        assert 0 <= s.n_candidates_matched + s.n_same_entity <= s.n_candidates
        assert 0 <= s.n_pairs_matched <= s.n_pairs <= s.n_candidates
        assert 0 <= s.n_relations_matched <= s.n_relations
        assert (s.n_pairs_matched == 0) == (s.n_candidates_matched == 0)


# --------------------------------------------------------------------------- #
# score_run end to end
# --------------------------------------------------------------------------- #
def _hex(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def make_candidate(passage: str, subject: str, obj: str, index: int) -> Candidate:
    return Candidate(
        cand_id=f"cand:{_hex(f'{passage}{index}')}",
        passage_id=passage,
        run_id=RUN_ID,
        config_hash="cfg:abcdef123456",
        attempt_index=0,
        subject=Term(surface=subject),
        predicate=Term(surface="treats"),
        object=Term(surface=obj),
        span_start=0,
        span_end=10,
        span_text="some span",
        span_match_score=1.0,
        model_id="stub-model",
        prompt_id=f"extract.v1#sha256:{_hex('prompt')}",
        raw_response_ref=f"cache:sha256:{_hex(str(index))}",
        created_at=datetime(2026, 9, 14, tzinfo=UTC),
    )


@pytest.fixture
def run_env(tmp_path: Path) -> tuple[Path, Path]:
    data = tmp_path / "data"
    data.mkdir()
    (data / "splits.json").write_bytes(orjson.dumps({"smoke": [PSG_A, PSG_B], "dev": []}))
    refs = [rel(ASPIRIN, HEADACHE, PSG_A), rel(ASPIRIN, FEVER, PSG_B)]
    (data / "reference_relations.jsonl").write_text(
        "".join(orjson.dumps(r.model_dump(mode="json")).decode() + "\n" for r in refs), encoding="utf-8"
    )
    run = tmp_path / RUN_ID
    run.mkdir()
    config = {
        "run_id": RUN_ID,
        "config_hash": "cfg:abcdef123456",
        "config": {"run": {"seed": 7, "split": "smoke"}, "eval": {"bootstrap_resamples": 200}},
    }
    (run / "config.json").write_bytes(orjson.dumps(config))
    cands = [
        make_candidate(PSG_A, "Aspirin", "headaches", 0),
        make_candidate(PSG_A, "aspirin", "headache", 1),
        make_candidate(PSG_A, "aspirin", "nausea", 2),
    ]
    write_rows(run / "candidates.jsonl", cands, table="candidates")
    return run, data


def test_score_run_end_to_end(run_env: tuple[Path, Path]) -> None:
    run, data = run_env
    report = score_run(run, data)
    assert report["n_passages"] == 2
    assert report["n_passages_with_no_candidates"] == 1  # PSG_B still counts toward recall
    assert report["n_candidates"] == 3
    assert report["n_reference_relations"] == 2
    exact = report["matchers"]["exact"]
    assert (exact["triple_precision"]["matched"], exact["triple_precision"]["total"]) == (2, 3)
    assert (exact["pair_precision"]["matched"], exact["pair_precision"]["total"]) == (2, 3)
    assert (exact["relation_recall"]["matched"], exact["relation_recall"]["total"]) == (1, 2)
    assert exact["relation_recall"]["value"] == 0.5
    assert set(report["matchers"]) == {"exact", "relaxed", "contains"}
    assert "embedding" in report["matchers_not_implemented"]
    assert report["bootstrap"] == {
        "unit": "passage", "method": "percentile", "confidence": 0.95, "resamples": 200, "seed": 7,
    }  # fmt: skip
    assert len(report["notes"]) >= 4
    assert score_run(run, data) == report  # deterministic


def test_score_run_rejects_unknown_split(run_env: tuple[Path, Path]) -> None:
    run, data = run_env
    config = orjson.loads((run / "config.json").read_bytes())
    config["config"]["run"]["split"] = "test-general"
    (run / "config.json").write_bytes(orjson.dumps(config))
    with pytest.raises(ValueError, match="test-general"):
        score_run(run, data)


def test_write_report_refuses_overwrite(run_env: tuple[Path, Path]) -> None:
    run, data = run_env
    report = score_run(run, data)
    path = write_report(run, report)
    assert orjson.loads(path.read_bytes()) == report
    with pytest.raises(FileExistsError):
        write_report(run, report)
    write_report(run, report, force=True)


def test_cli_eval_writes_and_refuses_overwrite(run_env: tuple[Path, Path]) -> None:
    run, data = run_env
    runner = CliRunner()
    first = runner.invoke(app, ["eval", str(run), "--data", str(data)])
    assert first.exit_code == 0, first.output
    assert "exact" in first.output and "relaxed" in first.output
    assert (run / OUTPUT_FILENAME).is_file()
    second = runner.invoke(app, ["eval", str(run), "--data", str(data)])
    assert second.exit_code == 2
    forced = runner.invoke(app, ["eval", str(run), "--data", str(data), "--force"])
    assert forced.exit_code == 0, forced.output
