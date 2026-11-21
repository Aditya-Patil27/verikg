"""verify — public API.

Requirement: FR-5 — (triple, T-Box) → decision + reason code.
MUST NOT: See A-Box ground truth.

This boundary is from the component contract in Master Guide §4.3. It is not
style advice — every leak across it has shown up as a contaminated result in
this class of system. If you need something from the other side of the line,
the answer is a new field on a schema, not an import.
"""

from verikg.verify.constraint_loader import (
    ClassDef,
    ConstraintLoadError,
    ConstraintSet,
    ConstraintSetMeta,
    ConstraintType,
    Shape,
    load_constraint_set,
)
from verikg.verify.validator import VERIFIER_ID, SchemaVerifier

__all__ = [
    "VERIFIER_ID",
    "ClassDef",
    "ConstraintLoadError",
    "ConstraintSet",
    "ConstraintSetMeta",
    "ConstraintType",
    "SchemaVerifier",
    "Shape",
    "load_constraint_set",
]
