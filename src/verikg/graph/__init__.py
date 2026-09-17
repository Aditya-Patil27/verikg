"""graph — public API.

Requirement: FR-7 — Persist, dedupe, canonicalize.
MUST NOT: Make quality decisions.

This boundary is from the component contract in Master Guide §4.3. It is not
style advice — every leak across it has shown up as a contaminated result in
this class of system. If you need something from the other side of the line,
the answer is a new field on a schema, not an import.
"""

from verikg.graph.canonicalize import UNLINKED_PREFIX, TermLinker
from verikg.graph.networkx_store import NetworkXStore
from verikg.graph.store import GraphStore, UnlinkedTermError

__all__ = [
    "UNLINKED_PREFIX",
    "GraphStore",
    "NetworkXStore",
    "TermLinker",
    "UnlinkedTermError",
]
