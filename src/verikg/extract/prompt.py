"""Versioned prompt files -> text plus a content-addressed ``prompt_id`` (ADR-014, FR-2.4).

A prompt file is Markdown for humans with exactly one fenced block under a
``## Template`` heading. Only that block is sent to the model. The hash, however,
covers the **whole file**: editing even the explanatory prose changes the
``prompt_id``, and so changes the config hash. That is stricter than necessary
and deliberately so — "I only changed a comment" is the sentence that precedes
two incomparable result tables.
"""

from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Final

__all__ = ["PromptTemplate", "load_prompt"]

_TEMPLATE_BLOCK: Final[re.Pattern[str]] = re.compile(
    r"^## Template\s*\n+```[^\n]*\n(?P<body>.*?)\n```", re.MULTILINE | re.DOTALL
)
_PLACEHOLDER: Final[re.Pattern[str]] = re.compile(r"\{\{(\w+)\}\}")
_NAME: Final[re.Pattern[str]] = re.compile(r"^(?P<name>.+?\.v\d+)\.md$")


@dataclass(frozen=True)
class PromptTemplate:
    """One loaded prompt. ``prompt_id`` is what every candidate row records."""

    name: str
    prompt_id: str
    body: str

    @property
    def variables(self) -> frozenset[str]:
        return frozenset(_PLACEHOLDER.findall(self.body))

    def render(self, **values: str) -> str:
        """Fill every ``{{name}}`` placeholder. Missing or extra values both raise.

        An unfilled placeholder would reach the model as literal braces; an extra
        value usually means the caller is rendering the wrong prompt. Neither
        should become a cached response.
        """
        missing = self.variables - values.keys()
        extra = values.keys() - self.variables
        if missing or extra:
            raise ValueError(f"prompt {self.name}: missing={sorted(missing)} unexpected={sorted(extra)}")
        return _PLACEHOLDER.sub(lambda m: values[m.group(1)], self.body)


def load_prompt(path: Path) -> PromptTemplate:
    """Load a versioned prompt file such as ``prompts/extract.v1.md``."""
    path = Path(path)
    named = _NAME.match(path.name)
    if named is None:
        raise ValueError(f"{path.name}: prompt files must be named <name>.v<N>.md")
    raw = path.read_bytes()
    match = _TEMPLATE_BLOCK.search(raw.decode("utf-8"))
    if match is None:
        raise ValueError(f"{path}: no fenced block under a '## Template' heading")
    body = match.group("body")
    if "TODO" in body:
        raise ValueError(f"{path}: template is still a skeleton (contains TODO)")
    name = named.group("name")
    digest = hashlib.sha256(raw).hexdigest()
    return PromptTemplate(name=name, prompt_id=f"{name}#sha256:{digest}", body=body)
