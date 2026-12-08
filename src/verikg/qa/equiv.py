"""A learned check that two questions ask the same thing: NLI entailment in both directions.

Two questions are treated as equivalent when each entails the other. An NLI model
is trained to notice what an embedding blurs: a negation, a reversed direction, a
different entity. Questions are scored as written; no rule rewrites them first.
"""

from __future__ import annotations

import threading
from typing import Any

NLI_MODEL = "MoritzLaurer/DeBERTa-v3-base-mnli-fever-anli"


class NLIEquivalence:
    def __init__(self, model_id: str = NLI_MODEL, batch_size: int = 32) -> None:
        self.model_id = model_id
        self.batch_size = batch_size
        self._tok: Any = None
        self._model: Any = None
        self._entail = 0
        self._lock = threading.Lock()

    def _load(self) -> None:
        with self._lock:
            if self._model is None:
                from transformers import AutoModelForSequenceClassification, AutoTokenizer

                self._tok = AutoTokenizer.from_pretrained(self.model_id)
                self._model = AutoModelForSequenceClassification.from_pretrained(self.model_id).eval()
                labels: dict[int, str] = self._model.config.id2label
                self._entail = next(i for i, name in labels.items() if name.lower() == "entailment")

    def entail(self, pairs: list[tuple[str, str]]) -> list[float]:
        """P(first entails second) for each pair."""
        import torch

        self._load()
        out: list[float] = []
        for start in range(0, len(pairs), self.batch_size):
            chunk = pairs[start : start + self.batch_size]
            enc = self._tok(
                [a for a, _ in chunk], [b for _, b in chunk],
                padding=True, truncation=True, max_length=128, return_tensors="pt",
            )  # fmt: skip
            with torch.no_grad():
                probs = self._model(**enc).logits.softmax(-1)[:, self._entail]
            out += [float(p) for p in probs]
        return out

    def mutual(self, a: str, others: list[str]) -> list[float]:
        """min(P(a => b), P(b => a)) for each b: both directions must hold."""
        if not others:
            return []
        fwd = self.entail([(a, b) for b in others])
        back = self.entail([(b, a) for b in others])
        return [min(x, y) for x, y in zip(fwd, back, strict=True)]
