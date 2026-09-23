"""Review queue and annotation endpoints (FR-9, Task P2.2)."""

from __future__ import annotations

import json
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal
from uuid import uuid4

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from verikg.common.schemas import Gold, GoldTriple, Term

router = APIRouter(prefix="/api/review", tags=["Review Queue"])

DATA_DIR = Path("data")


def _read_jsonl(filename: str) -> list[dict]:
    path = DATA_DIR / filename
    if not path.exists():
        return []
    records = []
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line:
                try:
                    records.append(json.loads(line))
                except json.JSONDecodeError:
                    continue
    return records


class AdjudicationRequest(BaseModel):
    cand_id: str | None = None
    passage_id: str
    subject_surface: str
    subject_uri: str | None = None
    subject_type: str | None = None
    predicate_surface: str
    predicate_uri: str | None = None
    object_surface: str
    object_uri: str | None = None
    object_type: str | None = None
    grounded: Literal["yes", "no", "partial"]
    correct: Literal["yes", "no", "unknown"]
    reviewer_id: str = Field(min_length=1)
    review_duration_seconds: float = Field(ge=0.0)
    kappa_round: int = Field(default=1, ge=1)
    notes: str | None = None


@router.get("/queue")
def get_review_queue() -> list[dict]:
    """Returns candidate triples with their passages, verdicts, and retry history."""
    passages = {p["passage_id"]: p for p in _read_jsonl("passages.jsonl")}
    documents = {d["doc_id"]: d for d in _read_jsonl("documents.jsonl")}
    all_candidates = _read_jsonl("candidates.jsonl")
    cand_by_id = {c["cand_id"]: c for c in all_candidates}
    verdicts = _read_jsonl("verdicts.jsonl")

    # Group verdicts by cand_id
    verdicts_by_cand: dict[str, list[dict]] = {}
    for v in verdicts:
        verdicts_by_cand.setdefault(v["cand_id"], []).append(v)

    # Load existing annotations or passage:triple pairs to track reviewed status
    annotation_rows = _read_jsonl("annotations.jsonl")
    reviewed_keys = {
        (g["passage_id"], g["triple"]["subject"]["surface"], g["triple"]["predicate"]["surface"], g["triple"]["object"]["surface"])
        for g in annotation_rows
    }

    queue_items = []
    for cand in all_candidates:
        p_id = cand.get("passage_id")
        psg = passages.get(p_id, {})
        d_id = psg.get("doc_id", "")
        doc = documents.get(d_id, {})
        c_verdicts = verdicts_by_cand.get(cand["cand_id"], [])

        # Build retry trajectory (FR-9.1)
        trajectory = []
        curr = cand
        visited = set()
        while curr and curr["cand_id"] not in visited:
            visited.add(curr["cand_id"])
            trajectory.append({
                "cand_id": curr["cand_id"],
                "attempt_index": curr["attempt_index"],
                "subject": curr["subject"],
                "predicate": curr["predicate"],
                "object": curr["object"],
                "triggering_reason": curr.get("triggering_reason"),
                "verdicts": verdicts_by_cand.get(curr["cand_id"], []),
            })
            retry_id = curr.get("retry_of")
            curr = cand_by_id.get(retry_id) if retry_id else None

        trajectory.reverse()

        triple_key = (
            p_id,
            cand["subject"]["surface"],
            cand["predicate"]["surface"],
            cand["object"]["surface"],
        )
        is_adjudicated = triple_key in reviewed_keys

        queue_items.append({
            "cand_id": cand["cand_id"],
            "passage_id": p_id,
            "passage_text": psg.get("text", ""),
            "doc_id": d_id,
            "doc_external_id": doc.get("external_id", ""),
            "doc_meta": doc.get("meta", {}),
            "span_start": cand.get("span_start", 0),
            "span_end": cand.get("span_end", len(cand.get("span_text", ""))),
            "span_text": cand.get("span_text", ""),
            "span_match_score": cand.get("span_match_score", 1.0),
            "subject": cand["subject"],
            "predicate": cand["predicate"],
            "object": cand["object"],
            "attempt_index": cand["attempt_index"],
            "verdicts": c_verdicts,
            "trajectory": trajectory,
            "is_adjudicated": is_adjudicated,
        })

    return queue_items


@router.post("/submit")
def submit_adjudication(req: AdjudicationRequest) -> dict:
    """Submits a human adjudication conforming to schemas.Gold."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)

    gold_id = f"gold:rev:{uuid4().hex[:12]}"
    gold_record = Gold(
        gold_id=gold_id,
        passage_id=req.passage_id,
        triple=GoldTriple(
            subject=Term(
                surface=req.subject_surface,
                uri=req.subject_uri,
                type=req.subject_type,
            ),
            predicate=Term(
                surface=req.predicate_surface,
                uri=req.predicate_uri,
                type=None,
            ),
            object=Term(
                surface=req.object_surface,
                uri=req.object_uri,
                type=req.object_type,
            ),
        ),
        grounded=req.grounded,
        correct=req.correct,
        annotators=[req.reviewer_id, "consensus_pending"],
        kappa_round=req.kappa_round,
        adjudicated_by=req.reviewer_id,
    )

    # Append to annotations.jsonl
    with open(DATA_DIR / "annotations.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(gold_record.model_dump(mode="json")) + "\n")

    # Record review timing for workload reduction study (FR-9.3 / FR-8.3)
    timing_entry = {
        "gold_id": gold_id,
        "cand_id": req.cand_id,
        "reviewer_id": req.reviewer_id,
        "duration_seconds": req.review_duration_seconds,
        "grounded": req.grounded,
        "correct": req.correct,
        "notes": req.notes,
        "timestamp": datetime.now(tz=UTC).isoformat(),
    }
    with open(DATA_DIR / "review_timings.jsonl", "a", encoding="utf-8") as f:
        f.write(json.dumps(timing_entry) + "\n")

    return {
        "status": "success",
        "gold_id": gold_id,
        "message": "Adjudication saved successfully",
    }


@router.get("/stats")
def get_review_stats() -> dict:
    """Computes annotation metrics: review volume, speed, and axis distributions."""
    annot_rows = _read_jsonl("annotations.jsonl")
    candidates = _read_jsonl("candidates.jsonl")
    timings = _read_jsonl("review_timings.jsonl")

    total_candidates = len(candidates)
    total_reviewed = len(annot_rows)

    durations = [t["duration_seconds"] for t in timings if "duration_seconds" in t]
    avg_duration = sum(durations) / len(durations) if durations else 0.0

    grounded_dist = {"yes": 0, "no": 0, "partial": 0}
    correct_dist = {"yes": 0, "no": 0, "unknown": 0}

    for g in annot_rows:
        if g.get("grounded") in grounded_dist:
            grounded_dist[g["grounded"]] += 1
        if g.get("correct") in correct_dist:
            correct_dist[g["correct"]] += 1

    return {
        "total_candidates": total_candidates,
        "total_reviewed": total_reviewed,
        "remaining_candidates": max(0, total_candidates - total_reviewed),
        "average_duration_seconds": round(avg_duration, 1),
        "grounded_distribution": grounded_dist,
        "correct_distribution": correct_dist,
    }
