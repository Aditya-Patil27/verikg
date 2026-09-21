from datetime import datetime
from pathlib import Path

import yaml  # type: ignore

from verikg.common.reasons import ReasonCode
from verikg.common.schemas import Candidate, Passage, Verdict
from verikg.retry.judges import make_verdict_id


class ShaclVerifier:
    """Schema-aware verifier implementing a subset of SHACL semantics via YAML."""

    verifier_id: str

    def __init__(self, constraints_path: str | Path, verifier_id: str = "verify.shacl.v1"):
        self.verifier_id = verifier_id

        with open(constraints_path, encoding="utf-8") as f:
            data = yaml.safe_load(f)

        self.shapes = data.get("shapes", [])

        self.known_types = set()
        self.known_paths = set()

        self.domain_map: dict[str, set[str]] = {}
        self.range_map: dict[str, set[str]] = {}

        for shape in self.shapes:
            target_class = shape.get("targetClass")
            if target_class:
                if isinstance(target_class, str):
                    self.known_types.add(target_class)
                elif isinstance(target_class, list):
                    self.known_types.update(target_class)

                # domain_map maps path -> allowed subjects
                # range_map maps (subject, path) -> allowed objects
                for prop in shape.get("property", []):
                    path = prop.get("path")
                    if not path:
                        continue
                    self.known_paths.add(path)

                    if path not in self.domain_map:
                        self.domain_map[path] = set()
                    if isinstance(target_class, str):
                        self.domain_map[path].add(target_class)
                    else:
                        self.domain_map[path].update(target_class)

                    cls = prop.get("class")
                    if cls:
                        cls_set = {cls} if isinstance(cls, str) else set(cls)
                        self.known_types.update(cls_set)

                        target_class_list = [target_class] if isinstance(target_class, str) else target_class
                        for tc in target_class_list:
                            key = f"{tc}:{path}"
                            if key not in self.range_map:
                                self.range_map[key] = set()
                            self.range_map[key].update(cls_set)

    def _allowed_objects(self, subj_type: str | None, pred: str) -> set[str]:
        """Object types ``pred`` allows after ``subj_type``; for an unknown subject, after any subject."""
        subjects = [subj_type] if subj_type else sorted(self.domain_map.get(pred, set()))
        return set().union(*(self.range_map.get(f"{s}:{pred}", set()) for s in subjects))

    def judge(self, candidate: Candidate, passage: Passage, *, now: datetime) -> list[Verdict]:
        subj_type = candidate.subject.type
        obj_type = candidate.object.type
        pred = candidate.predicate.surface

        failed = False
        reason = None
        detail = None

        # A null type is unknown, not wrong: the prompts allow "type": null. It skips
        # the checks for its own side only, so the retry prompt is never asked to fix
        # an answer the extraction prompt permitted.

        # 1. ENTITY_TYPE_INVALID
        if subj_type and subj_type not in self.known_types:
            failed = True
            reason = ReasonCode.ENTITY_TYPE_INVALID
            detail = f"Subject type '{subj_type}' is not recognized in the ontology."
        elif obj_type and obj_type not in self.known_types:
            failed = True
            reason = ReasonCode.ENTITY_TYPE_INVALID
            detail = f"Object type '{obj_type}' is not recognized in the ontology."

        # 2. RELATION_UNKNOWN
        elif pred not in self.known_paths:
            failed = True
            reason = ReasonCode.RELATION_UNKNOWN
            detail = f"Relation '{pred}' is not defined in the schema constraints."

        # 3. DOMAIN_VIOLATION
        elif subj_type and subj_type not in self.domain_map.get(pred, set()):
            failed = True
            reason = ReasonCode.DOMAIN_VIOLATION
            detail = f"Relation '{pred}' does not allow subject type '{subj_type}'."

        # 4. RANGE_VIOLATION
        elif obj_type and obj_type not in self._allowed_objects(subj_type, pred):
            failed = True
            reason = ReasonCode.RANGE_VIOLATION
            after = f" with subject '{subj_type}'" if subj_type else ""
            detail = f"Relation '{pred}'{after} does not allow object type '{obj_type}'."

        return [
            Verdict(
                verdict_id=make_verdict_id(candidate.cand_id, self.verifier_id),
                cand_id=candidate.cand_id,
                verifier_id=self.verifier_id,
                decision="fail" if failed else "pass",
                score=1.0 if not failed else 0.0,
                reason_code=reason,
                detail=detail,
                ts=now,
            )
        ]
