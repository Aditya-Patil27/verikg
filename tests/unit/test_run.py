"""Run identity and run-directory contract tests.

Everything here guards a reproducibility claim: that a config hashes to one
value regardless of how it was assembled, that a run id is a function of its
inputs and not of the clock, and that an interrupted run resumes instead of
restarting (D-04 / NFR-3).

Every test writes into ``tmp_path``. Nothing touches the repo's real ``runs/``.
"""

from __future__ import annotations

import re
from datetime import UTC, datetime
from pathlib import Path

import pytest

from verikg.common import run as run_module
from verikg.common.run import COST_KEY, RunDir, config_hash, new_run_id
from verikg.common.schemas import Passage

NOW = datetime(2026, 8, 20, 12, 30, 45, 123456, tzinfo=UTC)
LATER = datetime(2026, 8, 21, 9, 0, 0, tzinfo=UTC)

#: The pattern from schemas.RunId, restated here on purpose — a test that reads
#: the same constant as the code under test asserts nothing.
RUN_ID_RE = re.compile(r"^run_\d{4}_\d{2}_\d{2}_[a-f0-9]{6}$")
CONFIG_HASH_RE = re.compile(r"^cfg:[a-f0-9]{6,}$")

BASE_CFG: dict[str, object] = {
    "run": {"seed": 20260901, "split": "smoke"},
    "llm": {"provider": "anthropic", "model_id": "claude-stub-2026-01-01", "temperature": 0.0},
    "eval": {"matchers": ["exact", "alias", "embedding"]},
}


def make_passage(index: int) -> Passage:
    text = "Aspirin relieves headache."
    return Passage(
        passage_id=f"psg:{index:04d}",
        doc_id="doc:pubmed:12345678",
        start=0,
        end=len(text),
        text=text,
        segmenter_id="sent.stub.v1",
    )


# --------------------------------------------------------------------------- #
# config_hash
# --------------------------------------------------------------------------- #
def test_config_hash_matches_the_schema_pattern() -> None:
    assert CONFIG_HASH_RE.match(config_hash(BASE_CFG))


def test_config_hash_is_key_order_independent() -> None:
    """ADR-014: a run's identity is its configuration, not its YAML merge order."""
    reordered = {
        "eval": {"matchers": ["exact", "alias", "embedding"]},
        "llm": {"temperature": 0.0, "model_id": "claude-stub-2026-01-01", "provider": "anthropic"},
        "run": {"split": "smoke", "seed": 20260901},
    }
    assert config_hash(reordered) == config_hash(BASE_CFG)


def test_config_hash_changes_when_any_value_changes() -> None:
    changed = {**BASE_CFG, "run": {"seed": 20260901, "split": "dev"}}
    assert config_hash(changed) != config_hash(BASE_CFG)


def test_config_hash_changes_when_a_nested_value_changes() -> None:
    changed = {**BASE_CFG, "llm": {**BASE_CFG["llm"], "temperature": 0.7}}  # type: ignore[dict-item]
    assert config_hash(changed) != config_hash(BASE_CFG)


def test_config_hash_is_sensitive_to_list_order() -> None:
    """In a config a list order is meaningful — matchers are reported in order (ADR-008)."""
    changed = {**BASE_CFG, "eval": {"matchers": ["embedding", "alias", "exact"]}}
    assert config_hash(changed) != config_hash(BASE_CFG)


def test_config_hash_refuses_a_value_it_cannot_serialize() -> None:
    """Folding a repr into the hash would make the same config stop hashing the same."""
    with pytest.raises(TypeError):
        config_hash({"llm": {"client": object()}})


# --------------------------------------------------------------------------- #
# new_run_id
# --------------------------------------------------------------------------- #
def test_new_run_id_matches_the_schema_pattern() -> None:
    run_id = new_run_id(config_hash(BASE_CFG), now=NOW)
    assert RUN_ID_RE.match(run_id), run_id
    assert run_id.startswith("run_2026_08_20_")


def test_new_run_id_is_a_function_of_its_inputs() -> None:
    """No hidden clock: the same config at the same instant is the same run."""
    cfg_hash = config_hash(BASE_CFG)
    assert new_run_id(cfg_hash, now=NOW) == new_run_id(cfg_hash, now=NOW)
    assert new_run_id(cfg_hash, now=NOW) != new_run_id(cfg_hash, now=LATER)
    assert new_run_id(cfg_hash, now=NOW) != new_run_id(config_hash({"a": 1}), now=NOW)


def test_new_run_id_rejects_a_malformed_config_hash() -> None:
    with pytest.raises(ValueError, match="validation error"):
        new_run_id("0123456789ab", now=NOW)


# --------------------------------------------------------------------------- #
# RunDir
# --------------------------------------------------------------------------- #
def test_create_records_the_config_it_was_defined_by(tmp_path: Path) -> None:
    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)

    assert run.path == tmp_path / run.run_id
    assert run.config_path.is_file()
    record = run.read_config()
    assert record["config"] == BASE_CFG
    assert record["run_id"] == run.run_id
    assert record["config_hash"] == config_hash(BASE_CFG)
    assert run.config_hash == config_hash(BASE_CFG)


def test_create_refuses_an_existing_run_id(tmp_path: Path) -> None:
    """Two runs sharing a directory would mix their rows beyond separating."""
    RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)
    with pytest.raises(FileExistsError):
        RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)


def test_run_dir_rejects_a_malformed_run_id(tmp_path: Path) -> None:
    with pytest.raises(ValueError, match="validation error"):
        RunDir(tmp_path, "run_2026_08_20_XYZ")


def test_resume_continues_appending_without_losing_rows(tmp_path: Path) -> None:
    """D-04: a multi-day run WILL be interrupted. It must continue, not restart."""
    from verikg.common.jsonl import read_rows

    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)
    run.append("passages", make_passage(0))
    run.append("passages", make_passage(1))

    resumed = RunDir.resume(tmp_path, run.run_id)
    assert resumed.path == run.path
    resumed.append("passages", make_passage(2))

    rows = list(read_rows(resumed.table_path("passages"), table="passages"))
    assert [row.passage_id for row in rows] == ["psg:0000", "psg:0001", "psg:0002"]


def test_resume_refuses_a_directory_that_is_not_a_run(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        RunDir.resume(tmp_path, "run_2026_08_20_abcdef")


def test_is_complete_flips_only_once_results_are_written(tmp_path: Path) -> None:
    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)
    assert run.is_complete() is False

    run.write_results({"precision": 0.81, "recall": 0.64})
    assert run.is_complete() is True
    assert RunDir.resume(tmp_path, run.run_id).is_complete() is True


def test_results_round_trip_and_carry_run_identity(tmp_path: Path) -> None:
    import orjson

    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)
    run.write_results({"precision": 0.81, "per_reason": {"NO_SPAN_SUPPORT": 12}})

    payload = orjson.loads(run.results_path.read_bytes())
    assert payload["run_id"] == run.run_id
    assert payload["config_hash"] == config_hash(BASE_CFG)
    assert payload["precision"] == 0.81
    assert payload["per_reason"] == {"NO_SPAN_SUPPORT": 12}
    assert payload[COST_KEY] is None, "the cost seam is present but unfilled by default"


def test_results_leave_a_seam_for_the_cost_meter(tmp_path: Path) -> None:
    """The meter is owned elsewhere; results.json just has to have a place for it."""
    import orjson

    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)
    run.write_results({"precision": 0.81, COST_KEY: {"usd": 1.23, "calls": 400}})

    payload = orjson.loads(run.results_path.read_bytes())
    assert payload[COST_KEY] == {"usd": 1.23, "calls": 400}


def test_write_results_leaves_no_temp_file_behind(tmp_path: Path) -> None:
    """A half-written results.json read as final is plausible wrong numbers."""
    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)
    run.write_results({"precision": 0.81})
    assert list(run.path.glob("*.tmp")) == []


# --------------------------------------------------------------------------- #
# results.json survives a transient lock on the final rename
#
# Observed 2026-09-23: run_2026_09_23_3ba913 finished all 100 passages, then died
# on os.replace with WinError 5. Every table was on disk and the run was lost
# anyway, because the one unretried syscall is the last one.
#
# Each test creates the run BEFORE patching: create() writes config.json through
# the same helper, so patching first would count its rename too.
# --------------------------------------------------------------------------- #


def test_write_results_retries_a_replace_that_is_briefly_locked(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A scanner holding the temp file for a moment must not lose a finished run."""
    import orjson

    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)

    real_replace = run_module.os.replace
    attempts = 0

    def flaky(src: object, dst: object) -> None:
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise PermissionError(5, "Access is denied")
        real_replace(src, dst)  # type: ignore[arg-type]

    monkeypatch.setattr(run_module.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_module.os, "replace", flaky)

    run.write_results({"precision": 0.81})

    assert attempts == 3, "should have retried the locked rename, not given up"
    assert orjson.loads(run.results_path.read_bytes())["precision"] == 0.81
    assert list(run.path.glob("*.tmp")) == []


def test_write_results_gives_up_and_keeps_the_temp_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A lock that never clears still raises — but leaves the payload recoverable."""
    import orjson

    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)

    def always_locked(*_a: object) -> None:
        raise PermissionError(5, "Access is denied")

    monkeypatch.setattr(run_module.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_module.os, "replace", always_locked)

    with pytest.raises(PermissionError):
        run.write_results({"precision": 0.81})

    leftover = list(run.path.glob("results.json.tmp"))
    assert leftover, "the finished payload must survive for manual recovery"
    assert orjson.loads(leftover[0].read_bytes())["precision"] == 0.81


def test_write_results_does_not_retry_an_unrelated_oserror(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Only a lock is transient. A broken path is a bug and must surface at once."""
    run = RunDir.create(BASE_CFG, runs_root=tmp_path, now=NOW)
    attempts = 0

    def always_fails(*_a: object) -> None:
        nonlocal attempts
        attempts += 1
        raise IsADirectoryError(21, "Is a directory")

    monkeypatch.setattr(run_module.time, "sleep", lambda _s: None)
    monkeypatch.setattr(run_module.os, "replace", always_fails)

    with pytest.raises(IsADirectoryError):
        run.write_results({"precision": 0.81})
    assert attempts == 1, "a non-lock error must not be retried"
