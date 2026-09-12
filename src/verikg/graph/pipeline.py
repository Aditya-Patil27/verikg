"""graph pipeline — verdicts.jsonl → graph_edges.jsonl.

Thin orchestrator: reads only 'pass' verdicts, joins back to the candidate for
provenance, canonicalizes entity terms, commits to the store, then exports.

MUST NOT make quality decisions — all quality gates are upstream. This module
filters on verdict.decision == 'pass' only, which is a structural gate (reading
the output of the verify step), not a content-quality judgement.
"""

from __future__ import annotations

import sys
from pathlib import Path

import orjson

from verikg.common.schemas import Candidate, Verdict
from verikg.graph.canonicalize import TermLinker
from verikg.graph.networkx_store import NetworkXStore
from verikg.graph.store import UnlinkedTermError


def _load_candidate_index(candidates_path: Path) -> dict[str, Candidate]:
    """Build a cand_id → Candidate lookup from a candidates JSONL file."""
    index: dict[str, Candidate] = {}
    for line in candidates_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        cand = Candidate.model_validate(orjson.loads(line))
        index[cand.cand_id] = cand
    return index


def run_graph_pipeline(
    candidates_path: Path,
    verdicts_path: Path,
    out_jsonl: Path,
    out_ntriples: Path | None = None,
    linker: TermLinker | None = None,
) -> dict[str, int]:
    """Commit all passing candidates to a graph store and export.

    Args:
        candidates_path: Input candidates JSONL (for provenance lookup).
        verdicts_path:   Input verdicts JSONL (only 'pass' rows are processed).
        out_jsonl:       Destination graph_edges.jsonl.
        out_ntriples:    Optional N-Triples export path (FR-7.4).
        linker:          TermLinker for entity URI resolution (FR-7.3).
                         Defaults to ``TermLinker.from_seed()``.

    Returns:
        Counts: ``{"committed": N, "skipped_non_pass": N, "skipped_unlinked": N}``.
    """
    if linker is None:
        linker = TermLinker.from_seed()

    candidate_index = _load_candidate_index(candidates_path)
    store = NetworkXStore()

    counts: dict[str, int] = {
        "committed": 0,
        "skipped_non_pass": 0,
        "skipped_unlinked": 0,
    }

    for line in verdicts_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line:
            continue
        verdict = Verdict.model_validate(orjson.loads(line))

        if verdict.decision != "pass":
            counts["skipped_non_pass"] += 1
            continue

        candidate = candidate_index.get(verdict.cand_id)
        if candidate is None:
            # Verdict references a candidate not in the provided file — skip.
            counts["skipped_non_pass"] += 1
            continue

        # FR-7.3: canonicalize terms before commit (may produce unlinked sentinels).
        linked_subject = linker.canonicalize(candidate.subject)
        linked_predicate = linker.canonicalize(candidate.predicate)
        linked_object = linker.canonicalize(candidate.object)

        # Build a linked candidate by reconstructing with canonical terms.
        # Candidate is frozen, so we create a new one (a correction row in spirit,
        # but we never write it back to candidates.jsonl — it's an in-memory view).
        linked_candidate = Candidate(
            cand_id=candidate.cand_id,
            passage_id=candidate.passage_id,
            run_id=candidate.run_id,
            config_hash=candidate.config_hash,
            attempt_index=candidate.attempt_index,
            subject=linked_subject,
            predicate=linked_predicate,
            object=linked_object,
            span_start=candidate.span_start,
            span_end=candidate.span_end,
            span_text=candidate.span_text,
            span_match_score=candidate.span_match_score,
            model_id=candidate.model_id,
            prompt_id=candidate.prompt_id,
            raw_response_ref=candidate.raw_response_ref,
            retry_of=candidate.retry_of,
            triggering_reason=candidate.triggering_reason,
            created_at=candidate.created_at,
        )

        try:
            store.commit(linked_candidate, verdict)
            counts["committed"] += 1
        except UnlinkedTermError:
            # Should not happen since TermLinker always returns a non-None URI,
            # but guard defensively — the store contract must be upheld.
            counts["skipped_unlinked"] += 1

    store.export_jsonl(out_jsonl)
    if out_ntriples is not None:
        store.export_ntriples(out_ntriples)

    return counts


def _cli() -> None:
    from typing import Annotated

    import typer

    app = typer.Typer(name="graph-pipeline", add_completion=False)

    @app.command()
    def main(
        candidates: Annotated[Path, typer.Option(help="Path to candidates.jsonl")],
        verdicts: Annotated[Path, typer.Option(help="Path to verdicts.jsonl")],
        out_jsonl: Annotated[Path, typer.Option(help="Path to output graph_edges.jsonl")],
        out_ntriples: Annotated[Path | None, typer.Option(help="Path to output N-Triples")] = None,
    ) -> None:
        counts = run_graph_pipeline(candidates, verdicts, out_jsonl, out_ntriples)
        typer.echo(f"graph: {counts}")

    app()


if __name__ == "__main__":
    _cli()
    sys.exit(0)
