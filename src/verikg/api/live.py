"""Check one triple against one premise with the real judges (the dashboard playground).

Local compute only: the fine-tuned detector runs on this machine and the
verifier is a YAML rule set. No model API is called and nothing is written.
"""

from __future__ import annotations

import hashlib
import threading
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from verikg.common.schemas import Candidate, Passage, Term

CONSTRAINTS = Path("configs/constraints/biored.v1.yaml")
CHECKPOINT = Path("data/detector_out/models/pubmedbert")


class LiveChecker:
    def __init__(self, *, checkpoint: Path, threshold: float | None, constraints: Path = CONSTRAINTS) -> None:
        self.checkpoint = checkpoint
        self.threshold = threshold
        self.constraints = constraints
        self._detector: Any = None
        self._verifier: Any = None
        self._lock = threading.Lock()

    def schema(self) -> dict[str, Any]:
        """The verifier's vocabulary: each relation's allowed subject and object types."""
        import yaml  # type: ignore[import-untyped]

        data = yaml.safe_load(self.constraints.read_text(encoding="utf-8")) or {}
        relations: dict[str, dict[str, set[str]]] = {}
        for shape in data.get("shapes", []):
            domain = shape.get("targetClass") or []
            domain = [domain] if isinstance(domain, str) else domain
            for prop in shape.get("property", []):
                rng = prop.get("class") or []
                rng = [rng] if isinstance(rng, str) else rng
                slot = relations.setdefault(prop["path"], {"domain": set(), "range": set()})
                slot["domain"].update(domain)
                slot["range"].update(rng)
        types = sorted({t for r in relations.values() for side in r.values() for t in side})
        return {
            "constraints": self.constraints.as_posix(),
            "types": types,
            "relations": [
                {"predicate": p, "domain": sorted(r["domain"]), "range": sorted(r["range"])}
                for p, r in relations.items()
            ],
        }

    def detector_status(self) -> tuple[bool, str | None]:
        if not (self.checkpoint / "model.safetensors").is_file():
            return False, "fine-tuned checkpoint not downloaded: run `make detector-model`"
        if self.threshold is None:
            return False, "no detector threshold: run `make detector-eval`"
        try:
            import torch  # noqa: F401
            import transformers  # noqa: F401
        except ImportError:
            return False, "torch/transformers not installed: run `uv sync --extra detect`"
        return True, None

    def _judges(self) -> tuple[Any, Any]:
        with self._lock:
            if self._verifier is None:
                from verikg.verify.shacl import ShaclVerifier

                self._verifier = ShaclVerifier(constraints_path=self.constraints)
            ok, _ = self.detector_status()
            if ok and self._detector is None:
                from verikg.detect.nli import NLIDetector
                from verikg.pipeline import finetuned_verifier_id

                assert self.threshold is not None
                self._detector = NLIDetector(
                    threshold=self.threshold,
                    model_id=str(self.checkpoint),
                    device="auto",
                    verifier_id=finetuned_verifier_id(self.checkpoint),
                )
                self._detector.warmup()
            return self._detector, self._verifier

    def check(
        self,
        *,
        premise: str,
        subject: str,
        subject_type: str | None,
        predicate: str,
        obj: str,
        object_type: str | None,
    ) -> dict[str, Any]:
        digest = hashlib.sha256(f"{premise}\x00{subject}\x00{predicate}\x00{obj}".encode()).hexdigest()
        now = datetime.now(UTC)
        passage = Passage.model_construct(
            passage_id="psg:playground:0:0",
            doc_id="doc:playground:0",
            start=0,
            end=len(premise),
            text=premise,
            segmenter_id="playground",
        )
        # The playground fills the provenance fields with fixed placeholders:
        # no run, model or prompt produced this triple; the user typed it.
        candidate = Candidate.model_construct(
            cand_id=f"cand:{digest}",
            passage_id=passage.passage_id,
            run_id="run_0000_00_00_000000",
            config_hash="cfg:000000",
            model_id="playground",
            prompt_id=f"playground#sha256:{'0' * 64}",
            raw_response_ref=f"cache:sha256:{'0' * 64}",
            created_at=now,
            attempt_index=0,
            subject=Term(surface=subject, type=subject_type or None),
            predicate=Term(surface=predicate),
            object=Term(surface=obj, type=object_type or None),
            span_start=0,
            span_end=len(premise),
            span_text=premise,
            span_match_score=1.0,
        )
        detector, verifier = self._judges()
        ok, why = self.detector_status()

        from verikg.detect.nli import verbalize

        verdicts = []
        if detector is not None:
            verdicts += [
                v.model_dump(mode="json") | {"stage": "detect"}
                for v in detector.judge(candidate, passage, now=now)
            ]
        verdicts += [
            v.model_dump(mode="json") | {"stage": "verify"}
            for v in verifier.judge(candidate, passage, now=now)
        ]
        decisive = [v for v in verdicts if v["decision"] == "fail"]
        return {
            "hypothesis": verbalize(candidate),
            "threshold": self.threshold,
            "detector_available": ok,
            "detector_unavailable_reason": why,
            "verdicts": verdicts,
            "decision": "fail" if decisive else "pass",
            "first_failure": decisive[0] if decisive else None,
        }
