"""retry — Orchestrate the loop; enforce budget and termination conditions.

Requirement: FR-6
MUST NOT: Contain extraction or verification logic.

This boundary is from the component contract in Master Guide §4.3. It is not
style advice — every leak across it has shown up as a contaminated result in
this class of system. If you need something from the other side of the line,
the answer is a new field on a schema, not an import.
"""
