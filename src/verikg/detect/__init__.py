"""detect — (triple, span) -> groundedness score + reason code.

Requirement: FR-4
MUST NOT: See the gold set or the KG.

This boundary is from the component contract in Master Guide §4.3. It is not
style advice — every leak across it has shown up as a contaminated result in
this class of system. If you need something from the other side of the line,
the answer is a new field on a schema, not an import.
"""

from verikg.detect.nli import DEFAULT_MODEL_ID, NLIDetector, verbalize

__all__ = ["DEFAULT_MODEL_ID", "NLIDetector", "verbalize"]
