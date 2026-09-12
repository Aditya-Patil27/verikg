"""B3 runner — passages.jsonl → candidates.jsonl (non-LLM path).

P1.6, Gate M1. Reads passage rows, runs the rule-based extractor, and writes
Candidate rows that the eval harness can score identically to the LLM path.

Non-LLM sentinel values (PENDING team confirmation from Aditya/Sanket):
  model_id         = "openie.rules.v1"
  prompt_id        = "openie.rules.v1#sha256:<sha256 of the version string>"
  raw_response_ref = "cache:sha256:<sha256 of the serialised RawTriple list>"

Usage::

    python -m verikg.baselines.b3.runner \\
        --passages runs/<run_id>/passages.jsonl \\
        --out      runs/<run_id>/candidates.jsonl \\
        --run-id   run_2026_09_11_ab1234 \\
        --doc-map  runs/<run_id>/doc_map.json
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Iterator
from datetime import UTC, datetime
from pathlib import Path

import orjson

from verikg.baselines.b3.extractor import RawTriple, extract
from verikg.common.schemas import Candidate, Passage, Term

# ---- Sentinel values for non-LLM fields ------------------------------------
# TODO: confirm naming convention with Aditya/Sanket before merging (PR note).

_VERSION_STRING = "openie.rules.v1"
_MODEL_ID = _VERSION_STRING
_PROMPT_ID = f"{_VERSION_STRING}#sha256:{hashlib.sha256(_VERSION_STRING.encode()).hexdigest()}"


def _raw_response_ref(raw_output: bytes) -> str:
    """Content-address the raw rule-engine output (analogous to an LLM cache entry)."""
    return "cache:sha256:" + hashlib.sha256(raw_output).hexdigest()


def _cand_id(passage_id: str, subject: str, relation: str, obj: str, run_id: str) -> str:
    """Deterministic candidate ID: sha256 over the 5-tuple."""
    payload = f"{passage_id}\x00{subject}\x00{relation}\x00{obj}\x00{run_id}\x000"
    return "cand:" + hashlib.sha256(payload.encode()).hexdigest()


def _config_hash() -> str:
    """Stable config hash for B3 (the config IS the version string)."""
    return "cfg:" + hashlib.sha256(b"B3:" + _VERSION_STRING.encode()).hexdigest()[:8]


# ---------------------------------------------------------------------------
# Core conversion
# ---------------------------------------------------------------------------


def _triple_to_candidate(
    triple: RawTriple,
    passage: Passage,
    doc_id: str,
    run_id: str,
    raw_bytes: bytes,
) -> Candidate:
    """Convert one RawTriple + Passage into a valid Candidate row."""
    subj = Term(surface=triple.subject, uri=None, type=None)
    pred = Term(surface=triple.relation, uri=None, type=None)
    obj = Term(surface=triple.object, uri=None, type=None)

    cand_id = _cand_id(passage.passage_id, triple.subject, triple.relation, triple.object, run_id)

    return Candidate(
        cand_id=cand_id,
        passage_id=passage.passage_id,
        run_id=run_id,
        config_hash=_config_hash(),
        attempt_index=0,
        subject=subj,
        predicate=pred,
        object=obj,
        span_start=triple.span_start,
        span_end=triple.span_end,
        span_text=triple.span_text,
        span_match_score=triple.span_match_score,
        model_id=_MODEL_ID,
        prompt_id=_PROMPT_ID,
        raw_response_ref=_raw_response_ref(raw_bytes),
        retry_of=None,
        triggering_reason=None,
        created_at=datetime.now(tz=UTC),
    )


def _read_passages(path: Path) -> Iterator[Passage]:
    """Yield Passage objects from a JSONL file."""
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        yield Passage.model_validate(orjson.loads(line))


def run(
    passages_path: Path,
    out_path: Path,
    run_id: str,
    doc_map_path: Path | None = None,
) -> int:
    """Extract triples from all passages and write candidates.jsonl.

    Args:
        passages_path: JSONL file of Passage rows.
        out_path:       Destination candidates.jsonl (appended if exists).
        run_id:         The run identifier (pattern: ``run_YYYY_MM_DD_XXXXXX``).
        doc_map_path:   Optional JSON ``{passage_id: doc_id}`` mapping. When
                        None, doc_id defaults to ``doc:unknown``.

    Returns:
        Number of Candidate rows written.
    """
    doc_map: dict[str, str] = {}
    if doc_map_path is not None:
        doc_map = json.loads(doc_map_path.read_text(encoding="utf-8"))

    written = 0
    out_path.parent.mkdir(parents=True, exist_ok=True)

    with out_path.open("ab") as fh:
        for passage in _read_passages(passages_path):
            triples = extract(passage.text)
            # Serialise the raw rule output for content-addressing.
            raw_bytes = orjson.dumps([{"s": t.subject, "r": t.relation, "o": t.object} for t in triples])
            doc_id = doc_map.get(passage.passage_id, "doc:unknown")
            for triple in triples:
                cand = _triple_to_candidate(triple, passage, doc_id, run_id, raw_bytes)
                fh.write(orjson.dumps(cand.model_dump(mode="json")) + b"\n")
                written += 1

    return written


# ---------------------------------------------------------------------------
# CLI entry point
# ---------------------------------------------------------------------------


def _cli() -> None:
    from typing import Annotated

    import typer

    app = typer.Typer(name="b3-runner", add_completion=False)

    @app.command()
    def main(
        passages: Annotated[Path, typer.Option(help="Path to passages.jsonl")],
        out: Annotated[Path, typer.Option(help="Output candidates.jsonl path")],
        run_id: Annotated[str, typer.Option(help="Run ID (run_YYYY_MM_DD_XXXXXX)")],
        doc_map: Annotated[Path | None, typer.Option(help="JSON {passage_id: doc_id} map")] = None,
    ) -> None:
        n = run(passages, out, run_id, doc_map)
        typer.echo(f"B3: wrote {n} candidates to {out}")

    app()


if __name__ == "__main__":
    _cli()
