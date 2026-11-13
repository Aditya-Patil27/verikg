"""The entity list of a passage, rendered for an entities-given prompt (ADR-027).

``entities.jsonl`` (written by ``verikg.ingest.biored``) holds every annotated
entity of each passage, whether or not a relation uses it. A prompt with an
``{{entities}}`` placeholder gets that list as text; the model then only has to
find the relations, not the entities. That is an easier task than end-to-end
extraction and every result from it is labelled "entities given".

The file is read as plain JSON on purpose: this module needs three keys, and the
extractor should not depend on the ingest module's models.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping, Sequence
from pathlib import Path
from typing import Any

import orjson

__all__ = ["load_entity_blocks", "render_entities"]


def render_entities(entities: Sequence[Mapping[str, Any]]) -> str:
    """One line per entity: ``- <type>: <name> | <other name> | ...``, in file order.

    The names are the entity's surface forms in the passage, first mention first.
    An entity with no surface form is skipped: the model would have nothing to copy.
    """
    lines: list[str] = []
    for entity in entities:
        names = [str(name) for name in entity.get("mentions", ()) if str(name).strip()]
        if names:
            lines.append(f"- {entity.get('type') or 'Entity'}: {' | '.join(names)}")
    return "\n".join(lines) if lines else "(none)"


def load_entity_blocks(path: Path, passage_ids: Collection[str]) -> dict[str, str]:
    """``passage_id -> rendered entity list`` for exactly ``passage_ids``.

    A passage missing from the file raises before any call is spent: rendering it
    with an empty list would silently turn the run into a different experiment.
    """
    wanted = set(passage_ids)
    blocks: dict[str, str] = {}
    with Path(path).open("rb") as fh:
        for line in fh:
            if not line.strip():
                continue
            row = orjson.loads(line)
            passage_id = row.get("passage_id")
            if passage_id in wanted:
                blocks[passage_id] = render_entities(row.get("entities") or [])
    missing = sorted(wanted - blocks.keys())
    if missing:
        raise ValueError(f"{len(missing)} passage(s) have no row in {path}: {missing[:3]}")
    return blocks
