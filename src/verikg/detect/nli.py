"""detect.nli — zero-shot NLI groundedness detector (FR-4, ADR-004).

ADR-004 makes this the fallback detector for the weeks before gold labels exist
to fine-tune an encoder, and rules out LLM-as-judge as the production detector:
a judge that shares an extractor's failure modes agrees with its hallucinations.
A separately-trained NLI model does not.

The question this component answers is narrow, and it is *not* "is the triple
true". It is **"does the cited span entail the triple"** — groundedness, §7.2.
A triple can be true of the world and ungrounded in its span, and that is a
hallucination for our purposes. Truth is the gold set's business, and the gold
set is on the other side of a line this module may not cross (component
contract, ``detect/__init__``).

Two reason codes are ours (``REASON_EMITTER``):

* ``SPAN_UNRESOLVABLE`` — the offsets do not select ``span_text`` in the
  passage. Checked first and without the model: if the span is wrong, entailment
  over it means nothing.
* ``NO_SPAN_SUPPORT`` — the span does not entail the triple.

``torch`` and ``transformers`` are an optional extra (``uv sync --extra
detect``). They are imported inside the loader so that installing VeriKG for
extraction or evaluation alone does not pull a deep-learning stack.
"""

from __future__ import annotations

import threading
from datetime import datetime
from typing import Any, Final, Literal

from verikg.common.reasons import REASON_EMITTER, ReasonCode
from verikg.common.schemas import Candidate, Passage, Verdict
from verikg.retry.judges import make_verdict_id

__all__ = ["DEFAULT_MODEL_ID", "NLIDetector", "verbalize"]

#: Trained on MNLI + FEVER + ANLI. FEVER is evidence-vs-claim, which is the
#: shape of our question, so it transfers better here than plain MNLI.
DEFAULT_MODEL_ID: Final[str] = "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli"

#: id2label for this checkpoint is {0: entailment, 1: neutral, 2: contradiction}.
#: Read from the loaded config at runtime rather than trusted — a checkpoint swap
#: that reorders labels would otherwise silently invert every verdict.
_ENTAILMENT_LABEL: Final[str] = "entailment"

_MAX_TOKENS: Final[int] = 512

#: One model per (model_id, device) per process. Loading DeBERTa-v3-base costs
#: seconds and ~750 MB; judge() is called once per candidate.
_MODEL_CACHE: dict[tuple[str, str], tuple[Any, Any, int]] = {}
_CACHE_LOCK = threading.Lock()


def verbalize(candidate: Candidate) -> str:
    """The triple as one NLI hypothesis sentence.

    BioRED predicates arrive as readable snake_case verbs (``associated_with``,
    ``causes``), so a template is enough and no lexicon is needed. Keep this
    stable: changing it changes every score, and scores are compared across runs.
    """
    predicate = candidate.predicate.surface.replace("_", " ").strip()
    return f"{candidate.subject.surface.strip()} {predicate} {candidate.object.surface.strip()}."


def _load(model_id: str, device: str) -> tuple[Any, Any, int]:
    """Tokenizer, model and entailment index, loaded once per process."""
    key = (model_id, device)
    with _CACHE_LOCK:
        cached = _MODEL_CACHE.get(key)
        if cached is not None:
            return cached

        import torch
        from transformers import AutoModelForSequenceClassification, AutoTokenizer

        resolved = device
        if resolved == "auto":
            resolved = "cuda" if torch.cuda.is_available() else "cpu"

        tokenizer = AutoTokenizer.from_pretrained(model_id)
        model = AutoModelForSequenceClassification.from_pretrained(model_id)
        model.to(resolved)
        model.eval()

        labels: dict[int, str] = model.config.id2label
        entailment = next(
            (i for i, name in labels.items() if str(name).lower() == _ENTAILMENT_LABEL),
            None,
        )
        if entailment is None:
            raise ValueError(f"{model_id} has no '{_ENTAILMENT_LABEL}' label; id2label={labels}")

        loaded = (tokenizer, model, int(entailment))
        _MODEL_CACHE[key] = loaded
        return loaded


class NLIDetector:
    """Text-side judge: does the cited span entail the triple?

    Args:
        threshold: entailment probability at or above which the triple passes.
            Tune on ``dev`` only (§7.5).
        model_id: any sequence-classification NLI checkpoint with an
            ``entailment`` label.
        device: ``auto`` picks CUDA when present, else CPU.
    """

    _OWNED: Final[tuple[ReasonCode, ...]] = (
        ReasonCode.NO_SPAN_SUPPORT,
        ReasonCode.SPAN_UNRESOLVABLE,
    )

    def __init__(
        self,
        *,
        threshold: float = 0.5,
        model_id: str = DEFAULT_MODEL_ID,
        device: str = "auto",
        verifier_id: str | None = None,
    ) -> None:
        if not 0.0 <= threshold <= 1.0:
            raise ValueError(f"threshold must be in [0, 1], got {threshold}")
        foreign = [c for c in self._OWNED if REASON_EMITTER[c] != "detect"]
        if foreign:  # pragma: no cover - guards a taxonomy edit, not a code path
            raise ValueError(f"NLIDetector may not emit {foreign} (REASON_EMITTER, ADR-007)")

        self.threshold = threshold
        self.model_id = model_id
        self.device = device
        self.verifier_id = verifier_id or f"detect.nli_zeroshot.v1:{model_id}"

    def warmup(self) -> None:
        """Load the model now rather than inside the first judged candidate."""
        _load(self.model_id, self.device)

    def entailment_score(self, premise: str, hypothesis: str) -> float:
        """P(premise entails hypothesis). Deterministic: eval mode, no grad."""
        import torch

        tokenizer, model, entailment_index = _load(self.model_id, self.device)
        encoded = tokenizer(
            premise,
            hypothesis,
            truncation=True,
            max_length=_MAX_TOKENS,
            return_tensors="pt",
        ).to(model.device)
        with torch.no_grad():
            logits = model(**encoded).logits[0]
        return float(torch.softmax(logits, dim=-1)[entailment_index].item())

    def judge(self, candidate: Candidate, passage: Passage, *, now: datetime) -> list[Verdict]:
        """One verdict per candidate. Never sees gold, the KG or other passages."""

        def verdict(
            *,
            decision: Literal["pass", "fail", "abstain"],
            score: float | None,
            reason_code: ReasonCode | None,
            detail: str | None,
        ) -> Verdict:
            return Verdict(
                verdict_id=make_verdict_id(candidate.cand_id, self.verifier_id),
                cand_id=candidate.cand_id,
                verifier_id=self.verifier_id,
                decision=decision,
                score=score,
                reason_code=reason_code,
                detail=detail,
                ts=now,
            )

        # The span must select the text it claims to, or entailment over it is
        # measuring the wrong string. Offsets are passage-relative.
        selected = passage.text[candidate.span_start : candidate.span_end]
        if selected != candidate.span_text:
            return [
                verdict(
                    decision="fail",
                    score=candidate.span_match_score,
                    reason_code=ReasonCode.SPAN_UNRESOLVABLE,
                    detail=(
                        f"offsets [{candidate.span_start}:{candidate.span_end}] select "
                        f"{selected[:60]!r}, not the recorded span {candidate.span_text[:60]!r}"
                    ),
                )
            ]

        hypothesis = verbalize(candidate)
        if not candidate.subject.surface.strip() or not candidate.object.surface.strip():
            return [
                verdict(
                    decision="abstain",
                    score=None,
                    reason_code=None,
                    detail="empty subject or object: no hypothesis to test",
                )
            ]

        score = self.entailment_score(candidate.span_text, hypothesis)
        if score >= self.threshold:
            return [verdict(decision="pass", score=score, reason_code=None, detail=None)]
        return [
            verdict(
                decision="fail",
                score=score,
                reason_code=ReasonCode.NO_SPAN_SUPPORT,
                detail=f"P(entailment)={score:.4f} < {self.threshold} for {hypothesis!r}",
            )
        ]
