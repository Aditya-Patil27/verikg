"""JSONL I/O contract tests.

The failure this file guards is silent corruption: a row that round-trips
*almost* correctly, a table that gets clobbered by a rerun, a CRLF that changes
the bytes a content hash covers. None of those raise on their own.
"""

from __future__ import annotations

from datetime import UTC, datetime
from pathlib import Path

import orjson
import pytest

from verikg.common.jsonl import ValidationIssue, append_row, read_rows, validate_file, write_rows
from verikg.common.reasons import ReasonCode
from verikg.common.schemas import Candidate, Term, Verdict

HEX64 = "0123456789abcdef" * 4
RUN_ID = "run_2026_08_20_a1b2c3"
CONFIG_HASH = "cfg:0123456789ab"
PASSAGE_ID = "psg:0001"
NOW = datetime(2026, 8, 20, 12, 30, 45, 123456, tzinfo=UTC)


def make_candidate(index: int = 0) -> Candidate:
    """A minimal but fully valid candidate. ``cand_id`` is 'cand:' + 64 hex."""
    return Candidate(
        cand_id=f"cand:{index:064x}",
        passage_id=PASSAGE_ID,
        run_id=RUN_ID,
        config_hash=CONFIG_HASH,
        attempt_index=0,
        subject=Term(surface="Aspirin", uri="UMLS:C0004057", type="Drug"),
        predicate=Term(surface="relieves"),
        object=Term(surface="headache", uri="UMLS:C0018681", type="Disease"),
        span_start=0,
        span_end=25,
        span_text="Aspirin relieves headache",
        span_match_score=1.0,
        model_id="claude-stub-2026-01-01",
        prompt_id=f"extract.v1#sha256:{HEX64}",
        raw_response_ref=f"cache:sha256:{HEX64}",
        created_at=NOW,
    )


def make_verdict(index: int = 0) -> Verdict:
    return Verdict(
        verdict_id=f"vdt:{index:04d}",
        cand_id=f"cand:{index:064x}",
        verifier_id="detect.stub.v1",
        decision="fail",
        score=0.12,
        reason_code=ReasonCode.NO_SPAN_SUPPORT,
        detail="The span does not state that aspirin relieves headache.",
        ts=NOW,
    )


# --------------------------------------------------------------------------- #
# round-tripping
# --------------------------------------------------------------------------- #
def test_candidates_round_trip(tmp_path: Path) -> None:
    path = tmp_path / "candidates.jsonl"
    rows = [make_candidate(i) for i in range(3)]

    assert write_rows(path, rows, table="candidates") == 3
    assert list(read_rows(path, table="candidates")) == rows


def test_verdicts_round_trip_including_datetimes_and_enums(tmp_path: Path) -> None:
    path = tmp_path / "verdicts.jsonl"
    rows = [make_verdict(i) for i in range(2)]
    write_rows(path, rows, table="verdicts")

    read_back = list(read_rows(path, table="verdicts"))
    assert read_back == rows
    assert read_back[0].ts == NOW, "datetime must survive the JSON round trip exactly"
    assert read_back[0].reason_code is ReasonCode.NO_SPAN_SUPPORT


def test_appends_accumulate(tmp_path: Path) -> None:
    path = tmp_path / "candidates.jsonl"
    for i in range(3):
        append_row(path, make_candidate(i), table="candidates")

    assert [row.cand_id for row in read_rows(path, table="candidates")] == [
        f"cand:{i:064x}" for i in range(3)
    ]


def test_lines_are_lf_terminated_even_on_windows(tmp_path: Path) -> None:
    """A CRLF changes the bytes other people's content hashes are taken over."""
    path = tmp_path / "candidates.jsonl"
    write_rows(path, [make_candidate()], table="candidates")
    append_row(path, make_candidate(1), table="candidates")

    raw = path.read_bytes()
    assert b"\r\n" not in raw
    assert raw.endswith(b"\n")


# --------------------------------------------------------------------------- #
# strictness
# --------------------------------------------------------------------------- #
def test_extra_key_is_rejected_on_read(tmp_path: Path) -> None:
    """extra='forbid': an unexpected key is a bug, not a passthrough."""
    path = tmp_path / "candidates.jsonl"
    write_rows(path, [make_candidate()], table="candidates")

    payload = orjson.loads(path.read_bytes().splitlines()[0])
    payload["confidence"] = 0.9
    append_row_raw(path, payload)

    with pytest.raises(ValueError, match="confidence"):
        list(read_rows(path, table="candidates"))


def test_row_of_the_wrong_table_is_rejected_on_write(tmp_path: Path) -> None:
    """A Verdict in candidates.jsonl would be a silently mixed table."""
    path = tmp_path / "candidates.jsonl"
    with pytest.raises(ValueError):
        append_row(path, make_verdict(), table="candidates")
    assert not path.exists(), "an invalid row must not create or touch the file"


def test_unknown_table_names_its_alternatives(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="unknown table"):
        write_rows(tmp_path / "x.jsonl", [], table="candidate")


# --------------------------------------------------------------------------- #
# append-only
# --------------------------------------------------------------------------- #
def test_write_rows_refuses_to_clobber(tmp_path: Path) -> None:
    """The tables are the reproducibility record — overwriting one is never right."""
    path = tmp_path / "candidates.jsonl"
    write_rows(path, [make_candidate()], table="candidates")
    before = path.read_bytes()

    with pytest.raises(FileExistsError):
        write_rows(path, [make_candidate(9)], table="candidates")

    assert path.read_bytes() == before


# --------------------------------------------------------------------------- #
# validate_file
# --------------------------------------------------------------------------- #
def test_validate_file_is_silent_on_a_good_file(tmp_path: Path) -> None:
    path = tmp_path / "candidates.jsonl"
    write_rows(path, [make_candidate(i) for i in range(4)], table="candidates")
    assert validate_file(path, table="candidates") == []


def test_validate_file_reports_every_bad_line_with_its_number(tmp_path: Path) -> None:
    """A bare 'validation failed' on a 40,000-line file is useless."""
    path = tmp_path / "candidates.jsonl"
    good = orjson.loads(orjson.dumps(make_candidate().model_dump(mode="json")))

    lines = [
        orjson.dumps(good).decode(),  # 1: fine
        "{not json at all",  # 2: parse error
        orjson.dumps({**good, "attempt_index": 99}).decode(),  # 3: out of range (ADR-006 budget)
        orjson.dumps({**good, "confidence": 0.9}).decode(),  # 4: extra key
        orjson.dumps({k: v for k, v in good.items() if k != "span_text"}).decode(),  # 5: missing
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    issues = validate_file(path, table="candidates")
    assert [issue.line for issue in issues] == [2, 3, 4, 5]
    assert all(isinstance(issue, ValidationIssue) for issue in issues)
    assert all(issue.table == "candidates" for issue in issues)
    assert "attempt_index" in issues[1].message
    assert "confidence" in issues[2].message
    assert "span_text" in issues[3].message


def test_validate_file_skips_blank_lines(tmp_path: Path) -> None:
    path = tmp_path / "candidates.jsonl"
    line = orjson.dumps(make_candidate().model_dump(mode="json")).decode()
    path.write_text(f"{line}\n\n{line}\n", encoding="utf-8", newline="\n")
    assert validate_file(path, table="candidates") == []


# --------------------------------------------------------------------------- #
# laziness
# --------------------------------------------------------------------------- #
def test_read_rows_is_lazy(tmp_path: Path) -> None:
    """A dev-split candidates file does not fit comfortably in memory.

    Line 3 is unparseable. If the reader were eager, constructing the iterator or
    taking the first two rows would already have raised.
    """
    path = tmp_path / "candidates.jsonl"
    lines = [
        orjson.dumps(make_candidate(0).model_dump(mode="json")).decode(),
        orjson.dumps(make_candidate(1).model_dump(mode="json")).decode(),
        "{ broken",
    ]
    path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")

    rows = read_rows(path, table="candidates")
    assert next(rows).cand_id == f"cand:{0:064x}"
    assert next(rows).cand_id == f"cand:{1:064x}"
    with pytest.raises(ValueError, match=":3:"):
        next(rows)


def append_row_raw(path: Path, payload: dict[str, object]) -> None:
    """Append an unvalidated line — only a test may do this, to forge a bad file."""
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(orjson.dumps(payload).decode())
        fh.write("\n")
