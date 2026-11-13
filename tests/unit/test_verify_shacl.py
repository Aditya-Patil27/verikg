"""ShaclVerifier (FR-5): the four checks, null entity types, and the shipped constraint set."""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest
import yaml

from verikg.common.reasons import ReasonCode
from verikg.common.schemas import Candidate, Passage, Term, Verdict
from verikg.verify.shacl import ShaclVerifier

REPO_ROOT = Path(__file__).resolve().parents[2]
HEX64 = "a" * 64
NOW = datetime(2026, 9, 21, tzinfo=UTC)
TEXT = "Aspirin relieves headache in most adults."

#: treats: Drug -> Disease. causes: Gene -> Disease.
RULES = {
    "shapes": [
        {"targetClass": ["Drug"], "property": [{"path": "treats", "class": ["Disease"]}]},
        {"targetClass": ["Gene"], "property": [{"path": "causes", "class": ["Disease"]}]},
    ]
}


@pytest.fixture
def verifier(tmp_path: Path) -> ShaclVerifier:
    path = tmp_path / "rules.yaml"
    path.write_text(yaml.safe_dump(RULES), encoding="utf-8")
    return ShaclVerifier(path)


def make_passage() -> Passage:
    return Passage(
        passage_id="psg:pubmed:1:0",
        doc_id="doc:pubmed:1",
        start=0,
        end=len(TEXT),
        text=TEXT,
        segmenter_id="test.v1",
    )


def make_candidate(subject_type: str | None, predicate: str, object_type: str | None) -> Candidate:
    return Candidate(
        cand_id=f"cand:{0:064x}",
        passage_id="psg:pubmed:1:0",
        run_id="run_2026_09_21_abc123",
        config_hash="cfg:0123456789ab",
        attempt_index=0,
        subject=Term(surface="Aspirin", type=subject_type),
        predicate=Term(surface=predicate),
        object=Term(surface="headache", type=object_type),
        span_start=0,
        span_end=25,
        span_text="Aspirin relieves headache",
        span_match_score=1.0,
        model_id="test-model",
        prompt_id=f"extract.v2#sha256:{HEX64}",
        raw_response_ref=f"cache:sha256:{HEX64}",
        created_at=NOW,
    )


def judge(v: ShaclVerifier, subject_type: str | None, predicate: str, object_type: str | None) -> Verdict:
    [verdict] = v.judge(make_candidate(subject_type, predicate, object_type), make_passage(), now=NOW)
    return verdict


# --- the four checks --------------------------------------------------------


def test_a_triple_inside_the_rules_passes(verifier: ShaclVerifier) -> None:
    verdict = judge(verifier, "Drug", "treats", "Disease")
    assert verdict.decision == "pass"
    assert verdict.reason_code is None


def test_an_unknown_type_is_entity_type_invalid(verifier: ShaclVerifier) -> None:
    assert judge(verifier, "Vitamin", "treats", "Disease").reason_code == ReasonCode.ENTITY_TYPE_INVALID


def test_an_unknown_relation_is_relation_unknown(verifier: ShaclVerifier) -> None:
    assert judge(verifier, "Drug", "relieves", "Disease").reason_code == ReasonCode.RELATION_UNKNOWN


def test_a_subject_outside_the_domain_is_a_domain_violation(verifier: ShaclVerifier) -> None:
    assert judge(verifier, "Gene", "treats", "Disease").reason_code == ReasonCode.DOMAIN_VIOLATION


def test_an_object_outside_the_range_is_a_range_violation(verifier: ShaclVerifier) -> None:
    assert judge(verifier, "Drug", "treats", "Gene").reason_code == ReasonCode.RANGE_VIOLATION


# --- null types -------------------------------------------------------------
# The prompts allow "type": null ("use null if none fits"). A null type is
# unknown, not wrong: it skips the checks for that side only. Failing it would
# tell the model its allowed answer is invalid, and the retry would flip-flop.


def test_a_null_subject_type_skips_the_domain_check(verifier: ShaclVerifier) -> None:
    assert judge(verifier, None, "treats", "Disease").decision == "pass"


def test_a_null_object_type_skips_the_range_check(verifier: ShaclVerifier) -> None:
    assert judge(verifier, "Drug", "treats", None).decision == "pass"


def test_a_null_subject_still_range_checks_the_object(verifier: ShaclVerifier) -> None:
    """With the subject unknown, the object must fit what the relation allows for SOME subject."""
    verdict = judge(verifier, None, "treats", "Gene")
    assert verdict.reason_code == ReasonCode.RANGE_VIOLATION
    assert "None" not in (verdict.detail or "")


def test_null_on_both_sides_still_checks_the_relation(verifier: ShaclVerifier) -> None:
    assert judge(verifier, None, "treats", None).decision == "pass"
    assert judge(verifier, None, "relieves", None).reason_code == ReasonCode.RELATION_UNKNOWN


# --- the constraint set the pipeline uses by default -------------------------


def lists_after(prompt: Path, lead: str) -> list[set[str]]:
    """Each comma-separated list that follows ``lead`` in a prompt, up to its full stop."""
    found = re.findall(re.escape(lead) + r"\s*([^.]+)\.", prompt.read_text(encoding="utf-8"))
    assert found, f"{prompt.name}: no list after {lead!r}"
    return [{word.strip() for word in items.split(",")} for items in found]


def test_the_default_constraint_set_speaks_the_prompts_vocabulary() -> None:
    """Found 2026-09-21: the verifier knew 4 types and 5 relations the prompts never use.

    92% of triples failed, and no retry could recover one: the retry prompt told the
    model to use the very types the verifier had just rejected. The extraction
    prompts, the retry prompts and the verifier must share one vocabulary.
    """
    base = yaml.safe_load((REPO_ROOT / "configs" / "base.yaml").read_text(encoding="utf-8"))
    v = ShaclVerifier(REPO_ROOT / base["verify"]["constraints"])
    # extract.v3 (entities given, ADR-027) uses BioRED's own types and labels. It has
    # no constraint set yet and is never run with this one, so it is not checked here.
    extract_prompts = [
        path
        for path in sorted((REPO_ROOT / "prompts").glob("extract.v*.md"))
        if "{{entities}}" not in path.read_text(encoding="utf-8")
    ]
    assert extract_prompts
    for prompt in extract_prompts:
        types, relations = lists_after(prompt, "preferably one of:")
        assert v.known_types == types, prompt.name
        assert v.known_paths == relations, prompt.name
    retry = REPO_ROOT / "prompts" / "retry"
    assert [v.known_types] == lists_after(retry / "entity_type_invalid.v1.md", "Use one of:")
    assert [v.known_paths] == lists_after(retry / "relation_unknown.v1.md", "Use one of:")
