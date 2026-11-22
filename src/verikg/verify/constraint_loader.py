"""Load and validate ADR-005 YAML constraint sets into typed dataclasses.

The constraint format (ADR-005) expresses constraints as declarative YAML with
SHACL-inspired semantics: targetRelation, constraint type, allowedTypes,
maxCount, and a machine-readable reason_code.

Using standard-library dataclasses (not Pydantic) intentionally: these are
config objects loaded once per run, not append-only data rows. Pydantic models
are for the six JSONL tables only.

FR-5.4: one constraint interface, two constraint sets. This loader is the
shared interface; umls_semnet.v1.yaml and wikidata.v1.yaml are the two sets.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal, cast

import yaml  # type: ignore[import-untyped]

from verikg.common.reasons import REASON_EMITTER, ReasonCode

# The four structural constraint types recognised by the validator.
ConstraintType = Literal["domain", "range", "cardinality", "entity_type"]

_VALID_CONSTRAINT_TYPES: frozenset[str] = frozenset({"domain", "range", "cardinality", "entity_type"})
_VERIFY_OWNED: frozenset[ReasonCode] = frozenset(
    code for code, owner in REASON_EMITTER.items() if owner == "verify"
)


class ConstraintLoadError(ValueError):
    """Raised when a constraint YAML file fails structural or semantic validation."""


# ---------------------------------------------------------------------------
# Typed dataclasses — the parsed representation of a constraint YAML file.
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class ConstraintSetMeta:
    """Top-level metadata block from the YAML file."""

    schema_version: str
    tbox_source: str
    issued: str


@dataclass(frozen=True)
class ClassDef:
    """One entry from the ``classes`` list."""

    name: str
    uri_prefix: str


@dataclass(frozen=True)
class Shape:
    """One entry from the ``shapes`` list.

    A shape binds a relation to a constraint type and declares what counts as a
    violation, identified by a single ``reason_code`` from the verify partition.
    """

    id: str
    target_relation: str
    constraint: ConstraintType
    allowed_types: tuple[str, ...]
    max_count: int | None  # None = unconstrained; 1 = functional relation
    reason_code: ReasonCode


@dataclass(frozen=True)
class ConstraintSet:
    """Parsed representation of one ADR-005 constraint file."""

    meta: ConstraintSetMeta
    classes: tuple[ClassDef, ...]
    shapes: tuple[Shape, ...]

    @property
    def class_names(self) -> frozenset[str]:
        """Set of all class names defined in this constraint set."""
        return frozenset(c.name for c in self.classes)

    @property
    def known_relations(self) -> frozenset[str]:
        """Set of all relation names that appear in at least one shape."""
        return frozenset(s.target_relation for s in self.shapes)


# ---------------------------------------------------------------------------
# Private parsing helpers — each raises ConstraintLoadError on bad input.
# ---------------------------------------------------------------------------


def _parse_meta(raw: Any) -> ConstraintSetMeta:
    if not isinstance(raw, dict):
        raise ConstraintLoadError("'meta' must be a YAML mapping")
    missing = [k for k in ("schema_version", "tbox_source", "issued") if k not in raw]
    if missing:
        raise ConstraintLoadError(f"'meta' is missing required keys: {missing}")
    return ConstraintSetMeta(
        schema_version=str(raw["schema_version"]),
        tbox_source=str(raw["tbox_source"]),
        issued=str(raw["issued"]),
    )


def _parse_classes(raw: Any) -> tuple[ClassDef, ...]:
    if not isinstance(raw, list):
        raise ConstraintLoadError("'classes' must be a YAML list")
    out: list[ClassDef] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ConstraintLoadError(f"classes[{i}] must be a mapping")
        missing = [k for k in ("name", "uri_prefix") if k not in item]
        if missing:
            raise ConstraintLoadError(f"classes[{i}] is missing keys: {missing}")
        out.append(ClassDef(name=str(item["name"]), uri_prefix=str(item["uri_prefix"])))
    return tuple(out)


def _parse_shapes(raw: Any) -> tuple[Shape, ...]:
    if not isinstance(raw, list):
        raise ConstraintLoadError("'shapes' must be a YAML list")
    out: list[Shape] = []
    for i, item in enumerate(raw):
        if not isinstance(item, dict):
            raise ConstraintLoadError(f"shapes[{i}] must be a mapping")
        required = ("id", "targetRelation", "constraint", "reason_code")
        missing = [k for k in required if k not in item]
        if missing:
            raise ConstraintLoadError(f"shapes[{i}] is missing keys: {missing}")

        constraint_str = str(item["constraint"])
        if constraint_str not in _VALID_CONSTRAINT_TYPES:
            raise ConstraintLoadError(
                f"shapes[{i}].constraint '{constraint_str}' is not one of {sorted(_VALID_CONSTRAINT_TYPES)}"
            )

        try:
            reason_code = ReasonCode(item["reason_code"])
        except ValueError:
            raise ConstraintLoadError(
                f"shapes[{i}].reason_code '{item['reason_code']}' is not a valid ReasonCode"
            ) from None

        if reason_code not in _VERIFY_OWNED:
            raise ConstraintLoadError(
                f"shapes[{i}].reason_code '{reason_code.value}' is not owned by 'verify'. "
                f"Verify-owned codes are: {sorted(c.value for c in _VERIFY_OWNED)}"
            )

        allowed_raw = item.get("allowedTypes") or []
        if not isinstance(allowed_raw, list):
            raise ConstraintLoadError(f"shapes[{i}].allowedTypes must be a list or null")
        allowed_types = tuple(str(t) for t in allowed_raw)

        max_count_raw = item.get("maxCount")
        max_count: int | None = None
        if max_count_raw is not None:
            if not isinstance(max_count_raw, int) or max_count_raw < 1:
                raise ConstraintLoadError(f"shapes[{i}].maxCount must be a positive integer or null")
            max_count = max_count_raw

        out.append(
            Shape(
                id=str(item["id"]),
                target_relation=str(item["targetRelation"]),
                constraint=cast(ConstraintType, constraint_str),
                allowed_types=allowed_types,
                max_count=max_count,
                reason_code=reason_code,
            )
        )
    return tuple(out)


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def load_constraint_set(path: Path) -> ConstraintSet:
    """Parse and validate an ADR-005 YAML constraint file.

    Raises ``ConstraintLoadError`` if the file is structurally invalid, uses an
    unknown constraint type, or references a reason code not owned by ``verify``.
    """
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
    except yaml.YAMLError as exc:
        raise ConstraintLoadError(f"Failed to parse YAML at {path}: {exc}") from exc

    if not isinstance(raw, dict):
        raise ConstraintLoadError(f"Constraint file {path} must be a YAML mapping at the top level")

    meta = _parse_meta(raw.get("meta", {}))
    classes = _parse_classes(raw.get("classes", []))
    shapes = _parse_shapes(raw.get("shapes", []))

    return ConstraintSet(meta=meta, classes=classes, shapes=shapes)
