"""Append-only JSONL readers and writers for the six tables (Master Guide §3.5).

Every row that enters or leaves a table is validated against the model in
``TABLES``. That validation is the whole point: ``Base`` is ``extra="forbid"``,
so a stray key fails here rather than becoming a silently-ignored column that
nobody notices until the results table is already in a draft.

Nothing in this module ever rewrites or truncates a file. The tables *are* the
reproducibility record — a corrected value is a new row with a later
``created_at``, never an edit (schemas.py module docstring).
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path

import orjson
from pydantic import ValidationError

from verikg.common.schemas import TABLES, Base

__all__ = ["ValidationIssue", "append_row", "read_rows", "validate_file", "write_rows"]


@dataclass(frozen=True)
class ValidationIssue:
    """One bad line. The line number is the point — see ``validate_file``."""

    line: int
    table: str
    message: str

    def __str__(self) -> str:
        return f"line {self.line}: [{self.table}] {self.message}"


def _model_for(table: str) -> type[Base]:
    """Resolve a table name to its model, naming the alternatives when it fails."""
    model = TABLES.get(table)
    if model is None:
        raise ValueError(f"unknown table {table!r}; known tables: {', '.join(sorted(TABLES))}")
    return model


def _validated(row: Base, model: type[Base]) -> Base:
    """Guarantee ``row`` really is a ``model`` row.

    A row of exactly the right type was already validated at construction and is
    frozen, so it cannot have drifted since. Anything else is re-validated, which
    is what catches a ``Verdict`` being appended to ``candidates.jsonl``:
    ``extra="forbid"`` turns that into a loud error instead of a mixed table.
    """
    if type(row) is model:
        return row
    return model.model_validate(row.model_dump())


def _encode(row: Base) -> str:
    """One row -> one line of JSON. ``mode="json"`` is what round-trips datetimes."""
    return orjson.dumps(row.model_dump(mode="json")).decode("utf-8")


def _describe(exc: ValidationError) -> str:
    """Flatten a pydantic error to one line, keeping the field path and the reason."""
    parts = [f"{'.'.join(str(p) for p in err['loc']) or '<row>'}: {err['msg']}" for err in exc.errors()]
    return "; ".join(parts)


def _describe_json(exc: orjson.JSONDecodeError) -> str:
    """Report the column, dropping orjson's own line number.

    Each row is parsed on its own, so orjson always reports "line 1". Printed
    next to the real file line number, that reads as two conflicting line
    numbers for one error.
    """
    return f"not valid JSON at column {exc.colno}: {exc.msg}"


def write_rows(path: Path, rows: Iterable[Base], *, table: str) -> int:
    """Write ``rows`` to a NEW file and return how many were written.

    Refuses to touch an existing path. Overwriting a table would destroy the
    record a run is reproducible from, so a clobber is always a bug in the
    caller, never something to do quietly.
    """
    model = _model_for(table)
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"{path} exists; tables are append-only — use append_row or a new path")
    path.parent.mkdir(parents=True, exist_ok=True)

    written = 0
    # newline="\n" on purpose: this repo is developed on Windows, and a CRLF in a
    # JSONL record changes the bytes that everyone else's content hashes cover.
    with path.open("x", encoding="utf-8", newline="\n") as fh:
        for row in rows:
            fh.write(_encode(_validated(row, model)))
            fh.write("\n")
            written += 1
    return written


def append_row(path: Path, row: Base, *, table: str) -> None:
    """Append one row, creating the file if needed. Never truncates."""
    model = _model_for(table)
    path = Path(path)
    # Encode BEFORE opening: an invalid row must not be able to leave a partial
    # line behind in a table that only ever grows.
    line = _encode(_validated(row, model))
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("a", encoding="utf-8", newline="\n") as fh:
        fh.write(line)
        fh.write("\n")


def read_rows(path: Path, *, table: str) -> Iterator[Base]:
    """Lazily yield validated rows.

    Deliberately a generator: a ``dev``-split ``candidates.jsonl`` does not fit
    comfortably in memory and nothing downstream needs it to. The first bad row
    stops iteration — use ``validate_file`` when you want the full list instead.
    """
    model = _model_for(table)
    with Path(path).open("r", encoding="utf-8", newline="\n") as fh:
        for lineno, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                row = model.model_validate(orjson.loads(line))
            except orjson.JSONDecodeError as exc:
                raise ValueError(f"{path}:{lineno}: [{table}] {_describe_json(exc)}") from exc
            except ValidationError as exc:
                raise ValueError(f"{path}:{lineno}: [{table}] {_describe(exc)}") from exc
            yield row


def validate_file(path: Path, *, table: str) -> list[ValidationIssue]:
    """Collect EVERY issue in the file, with line numbers.

    Does not stop at the first bad row: on a 40,000-line table, "validation
    failed" tells you nothing you can act on, whereas a list of line numbers and
    field paths tells you whether one writer is broken or one row is.
    """
    model = _model_for(table)
    issues: list[ValidationIssue] = []
    with Path(path).open("r", encoding="utf-8", newline="\n") as fh:
        for lineno, raw in enumerate(fh, start=1):
            line = raw.strip()
            if not line:
                continue
            try:
                model.model_validate(orjson.loads(line))
            except orjson.JSONDecodeError as exc:
                issues.append(ValidationIssue(lineno, table, _describe_json(exc)))
            except ValidationError as exc:
                issues.append(ValidationIssue(lineno, table, _describe(exc)))
    return issues
