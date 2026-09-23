"""Live schema validator and constraint test playground (FR-5)."""

from __future__ import annotations

import hashlib
from datetime import UTC, datetime
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from verikg.common.schemas import Candidate, Term
from verikg.verify.constraint_loader import load_constraint_set
from verikg.verify.validator import SchemaVerifier

router = APIRouter(prefix="/api/verify", tags=["Constraint Validator"])

CONFIG_UMLS = Path("configs/constraints/umls.v1.yaml")
CONFIG_WIKIDATA = Path("configs/constraints/wikidata.v1.yaml")

_verifiers: dict[str, SchemaVerifier] = {}


def get_verifier(schema_name: str = "umls") -> SchemaVerifier:
    if schema_name not in _verifiers:
        target_path = CONFIG_UMLS if schema_name == "umls" else CONFIG_WIKIDATA
        if not target_path.exists():
            raise HTTPException(status_code=404, detail=f"Constraint config {target_path} not found")
        cs = load_constraint_set(target_path)
        _verifiers[schema_name] = SchemaVerifier(cs)
    return _verifiers[schema_name]


class TripleVerifyRequest(BaseModel):
    schema_name: Literal["umls", "wikidata"] = "umls"
    subject_surface: str
    subject_type: str | None = None
    subject_uri: str | None = None
    predicate_surface: str
    object_surface: str
    object_type: str | None = None
    object_uri: str | None = None


TYPE_ALIASES = {
    "drug": "Pharmacologic_Substance",
    "medicine": "Pharmacologic_Substance",
    "disease": "Disease_or_Syndrome",
    "symptom": "Sign_or_Symptom",
    "gene": "Gene_or_Genome",
    "protein": "Amino_Acid_Peptide_or_Protein",
    "organ": "Body_Part_or_Organ_or_Organ_Component",
}


def _normalize_type(t: str | None) -> str | None:
    if not t:
        return None
    cleaned = t.strip()
    return TYPE_ALIASES.get(cleaned.lower(), cleaned)


@router.post("/test")
def test_triple_constraint(req: TripleVerifyRequest) -> dict:
    """Tests a triple live against declarative schema constraints."""
    verifier = get_verifier(req.schema_name)

    subj_type = _normalize_type(req.subject_type)
    obj_type = _normalize_type(req.object_type)

    # Construct candidate object for the verifier
    payload = f"{req.subject_surface}:{req.predicate_surface}:{req.object_surface}:{datetime.now(tz=UTC).isoformat()}"
    cand_id = "cand:" + hashlib.sha256(payload.encode()).hexdigest()

    cand = Candidate(
        cand_id=cand_id,
        passage_id="psg:live:playground",
        run_id="run_2026_09_23_000000",
        config_hash="cfg:deadbeef",
        attempt_index=0,
        subject=Term(
            surface=req.subject_surface,
            uri=req.subject_uri or "UMLS:C0000000",
            type=subj_type,
        ),
        predicate=Term(surface=req.predicate_surface, uri=None, type=None),
        object=Term(
            surface=req.object_surface,
            uri=req.object_uri or "UMLS:C0000001",
            type=obj_type,
        ),
        span_start=0,
        span_end=len(f"{req.subject_surface} {req.predicate_surface} {req.object_surface}"),
        span_text=f"{req.subject_surface} {req.predicate_surface} {req.object_surface}",
        span_match_score=1.0,
        model_id="live-playground",
        prompt_id="live.v1#sha256:" + "0" * 64,
        raw_response_ref="cache:sha256:" + "0" * 64,
        retry_of=None,
        triggering_reason=None,
        created_at=datetime.now(tz=UTC),
    )

    verdict = verifier.verify(cand)

    return {
        "decision": verdict.decision,
        "score": verdict.score,
        "reason_code": verdict.reason_code,
        "detail": verdict.detail or ("All constraints satisfied" if verdict.decision == "pass" else "Constraint violation"),
        "verifier_id": verdict.verifier_id,
        "tested_candidate": {
            "subject": f"{req.subject_surface} [{req.subject_type or 'untyped'}]",
            "predicate": req.predicate_surface,
            "object": f"{req.object_surface} [{req.object_type or 'untyped'}]",
        },
    }


@router.get("/rules")
def get_available_rules(schema_name: str = "umls") -> dict:
    """Returns available shapes and rules from the active constraint set."""
    verifier = get_verifier(schema_name)
    shapes = []
    for s in verifier.constraint_set.shapes:
        shapes.append({
            "id": s.id,
            "targetRelation": s.targetRelation,
            "constraint": s.constraint,
            "allowedTypes": s.allowedTypes,
            "maxCount": s.maxCount,
            "reason_code": s.reason_code,
        })
    classes = [c.name for c in verifier.constraint_set.classes]
    return {
        "schema_name": schema_name,
        "classes": classes,
        "shapes": shapes,
        "total_rules": len(shapes),
    }
