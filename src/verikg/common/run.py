"""Run identity and the on-disk run directory (ADR-014, ADR-015, D-04).

One run = one composed config = one ``config_hash`` = one ``runs/<run_id>/``.
Everything a run produces lands in that directory, so a result can always be
traced back to the exact configuration that produced it.

The other half of this module is resume. D-04 measured a full ``test`` run at
two to four days, which makes interruption the normal case, not the exception:
a laptop sleeps, a daily cap resets, wifi drops. NFR-3 is therefore load-bearing
and a run directory must be reopenable without re-reading or rewriting anything.
Append-only tables give that almost for free — the rows already on disk are the
checkpoint. (How *often* progress is checkpointed beyond that is D-13, still
open; nothing here presumes an answer.)
"""

from __future__ import annotations

import hashlib
import os
import time
from collections.abc import Mapping
from datetime import datetime
from pathlib import Path
from typing import Any

import orjson
from pydantic import TypeAdapter

from verikg.common.jsonl import append_row
from verikg.common.schemas import Base, ConfigHash, RunId

__all__ = ["CONFIG_FILENAME", "COST_KEY", "RESULTS_FILENAME", "RunDir", "config_hash", "new_run_id"]

#: Resolved config, written at create time so any run can be audited or resumed.
CONFIG_FILENAME = "config.json"
#: The run's summary. Its existence is what ``is_complete`` reads.
RESULTS_FILENAME = "results.json"
#: Where the cost meter's snapshot belongs in results.json. See ``write_results``.
COST_KEY = "cost"

#: Validate IDs through the schema types rather than re-typing their regexes —
#: schemas.py is the single source of truth and a second copy would drift.
_RUN_ID: TypeAdapter[str] = TypeAdapter(RunId)
_CONFIG_HASH: TypeAdapter[str] = TypeAdapter(ConfigHash)


def config_hash(cfg: Mapping[str, object]) -> str:
    """Canonical, order-independent hash of a resolved config.

    Two configs that are equal *as data* must hash identically however their keys
    happen to be ordered — a run's identity is its configuration, not the YAML
    merge order that produced it (ADR-014). ``OPT_SORT_KEYS`` sorts nested dicts
    too; list order is preserved, because in a config the order of a list is
    itself meaningful.

    A value orjson cannot serialize raises. That is deliberate: stringifying an
    arbitrary object would fold its ``repr`` (and possibly its memory address)
    into the hash, so the same config would stop hashing the same way.
    """
    payload = orjson.dumps(dict(cfg), option=orjson.OPT_SORT_KEYS)
    return f"cfg:{hashlib.sha256(payload).hexdigest()[:12]}"


def new_run_id(cfg_hash: str, *, now: datetime) -> str:
    """Derive a run id from the config hash and an INJECTED timestamp.

    ``now`` is a parameter, never ``datetime.now()`` read inside: a run id that
    depends on hidden global state cannot be reproduced or asserted on in a test.
    The suffix is derived rather than random for the same reason — the same
    config at the same instant is the same run.
    """
    _CONFIG_HASH.validate_python(cfg_hash)
    seed = f"{cfg_hash}|{now.isoformat(timespec='microseconds')}".encode()
    suffix = hashlib.sha256(seed).hexdigest()[:6]
    return _RUN_ID.validate_python(f"run_{now:%Y_%m_%d}_{suffix}")


#: Attempts at the final rename, and the base of its linear backoff. On Windows a
#: virus scanner or search indexer can hold a just-written temp file open for a few
#: hundred milliseconds, and ``os.replace`` then fails with WinError 5. That killed
#: run_2026_09_23_3ba913 after all 100 passages had been judged: every table was on
#: disk and the run was still lost, because the last syscall had no second chance.
_REPLACE_ATTEMPTS = 5
_REPLACE_BACKOFF_S = 0.2


def _write_json_atomic(path: Path, payload: Mapping[str, object]) -> None:
    """Write JSON via a temp file plus ``os.replace``, retrying a transient lock.

    A reader that catches a half-written ``results.json`` reads *plausible wrong
    numbers*, which is the failure mode this repo exists to avoid. ``os.replace``
    is atomic within a directory on both POSIX and Windows.

    Only ``PermissionError`` is retried — that is the lock. Any other ``OSError``
    is a real bug (a bad path, a directory where a file belongs) and must surface
    immediately rather than be slept on. If every attempt fails the temp file is
    deliberately left behind: it holds the finished payload, so a run can still be
    recovered by hand instead of being re-spent.
    """
    tmp = path.with_name(path.name + ".tmp")
    blob = orjson.dumps(payload, option=orjson.OPT_INDENT_2)
    with tmp.open("wb") as fh:
        fh.write(blob)
        fh.flush()
        os.fsync(fh.fileno())
    for attempt in range(1, _REPLACE_ATTEMPTS + 1):
        try:
            os.replace(tmp, path)
            return
        except PermissionError:
            if attempt == _REPLACE_ATTEMPTS:
                raise
            time.sleep(_REPLACE_BACKOFF_S * attempt)


class RunDir:
    """``runs/<run_id>/`` — the tables, the resolved config, and results.json."""

    def __init__(self, root: Path, run_id: str) -> None:
        """Bind to a run directory. Use ``create`` or ``resume`` to obtain one."""
        _RUN_ID.validate_python(run_id)
        self.root = Path(root)
        self.run_id = run_id
        self.path = self.root / run_id

    def __repr__(self) -> str:
        return f"RunDir(root={str(self.root)!r}, run_id={self.run_id!r})"

    @property
    def config_path(self) -> Path:
        return self.path / CONFIG_FILENAME

    @property
    def results_path(self) -> Path:
        return self.path / RESULTS_FILENAME

    def table_path(self, table: str) -> Path:
        return self.path / f"{table}.jsonl"

    @classmethod
    def create(cls, cfg: Mapping[str, object], *, runs_root: Path, now: datetime) -> RunDir:
        """Create a new run directory and record the config that defines it.

        Refuses an existing run_id: reusing one would mix two runs' rows into one
        set of append-only tables, and no later analysis could separate them.
        """
        cfg_hash = config_hash(cfg)
        run_id = new_run_id(cfg_hash, now=now)
        run = cls(runs_root, run_id)
        if run.path.exists():
            raise FileExistsError(f"run {run_id} already exists at {run.path}; use RunDir.resume")
        run.path.mkdir(parents=True)
        _write_json_atomic(
            run.config_path,
            {
                "run_id": run_id,
                "config_hash": cfg_hash,
                "created_at": now.isoformat(),
                "config": dict(cfg),
            },
        )
        return run

    @classmethod
    def resume(cls, root: Path, run_id: str) -> RunDir:
        """Reopen an existing run so appends can continue where they stopped.

        Reads nothing but the directory itself: a multi-day run (D-04) must pick
        up without loading its tables into memory, and must not truncate them.
        """
        run = cls(root, run_id)
        if not run.config_path.is_file():
            raise FileNotFoundError(f"no run to resume at {run.path} (missing {CONFIG_FILENAME})")
        return run

    def read_config(self) -> dict[str, Any]:
        """The config record written at create time — what an audit or a resume reads."""
        loaded: dict[str, Any] = orjson.loads(self.config_path.read_bytes())
        return loaded

    @property
    def config_hash(self) -> str:
        value: str = self.read_config()["config_hash"]
        return value

    def append(self, table: str, row: Base) -> None:
        """Append one row to one of this run's tables. Validated, never truncating."""
        append_row(self.table_path(table), row, table=table)

    def write_results(self, results: Mapping[str, object]) -> None:
        """Write ``results.json``. Written once, at the end, atomically.

        SEAM: the cost meter's snapshot belongs under ``COST_KEY``. The meter is
        owned elsewhere and is deliberately not imported here — the caller that
        owns both passes ``{..., COST_KEY: meter.snapshot()}`` and it lands in
        the payload. The key is pre-declared as ``None`` so results.json has the
        same shape whether or not a meter was attached.
        """
        payload: dict[str, object] = {
            "run_id": self.run_id,
            "config_hash": self.config_hash,
            COST_KEY: None,
            **dict(results),
        }
        _write_json_atomic(self.results_path, payload)

    def is_complete(self) -> bool:
        """True once ``results.json`` exists.

        results.json is written last and atomically, so its presence is exactly
        the statement "this run finished" — which is what a resume needs to know
        before it starts appending again.
        """
        return self.results_path.is_file()
