"""Sentence embeddings for the semantic cache: MiniLM on CPU, or a hashed stand-in for tests."""

from __future__ import annotations

import hashlib
import math
import threading
from typing import Any, Protocol

MINILM = "sentence-transformers/all-MiniLM-L6-v2"


class Embedder(Protocol):
    name: str

    def embed(self, texts: list[str]) -> list[list[float]]:
        """Unit-length vectors, one per text."""
        ...


def cosine(a: list[float], b: list[float]) -> float:
    return sum(x * y for x, y in zip(a, b, strict=True))


class MiniLMEmbedder:
    """all-MiniLM-L6-v2 with mean pooling, the default encoder of common semantic caches."""

    def __init__(self, model_id: str = MINILM) -> None:
        self.name = model_id
        self._model: Any = None
        self._tok: Any = None
        self._lock = threading.Lock()

    def _load(self) -> None:
        with self._lock:
            if self._model is None:
                from transformers import AutoModel, AutoTokenizer

                self._tok = AutoTokenizer.from_pretrained(self.name)
                self._model = AutoModel.from_pretrained(self.name).eval()

    def embed(self, texts: list[str]) -> list[list[float]]:
        import torch

        self._load()
        batch = self._tok(texts, padding=True, truncation=True, max_length=128, return_tensors="pt")
        with torch.no_grad():
            out = self._model(**batch).last_hidden_state
        mask = batch["attention_mask"].unsqueeze(-1).float()
        pooled = (out * mask).sum(1) / mask.sum(1).clamp(min=1e-9)
        pooled = torch.nn.functional.normalize(pooled, dim=1)
        return [[float(x) for x in row] for row in pooled.tolist()]


class HashEmbedder:
    """Bag of hashed words. Deterministic and dependency-free; for tests only."""

    def __init__(self, dim: int = 256) -> None:
        self.name = f"hash{dim}"
        self.dim = dim

    def embed(self, texts: list[str]) -> list[list[float]]:
        out = []
        for text in texts:
            vec = [0.0] * self.dim
            for word in text.lower().replace("?", " ").split():
                vec[int(hashlib.md5(word.encode()).hexdigest(), 16) % self.dim] += 1.0
            norm = math.sqrt(sum(v * v for v in vec)) or 1.0
            out.append([v / norm for v in vec])
        return out
