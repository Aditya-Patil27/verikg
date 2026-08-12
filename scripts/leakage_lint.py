"""Leakage lint — enforce the T-Box/A-Box separation of ADR-007.

The single most dangerous failure mode in this project is a pipeline component
seeing ground truth. It does not raise an error; it raises your numbers. By the
time it surfaces (a reviewer asking "how does your verifier know that?") the
result is already in a submitted paper.

This checks the static import graph. It is a floor, not a ceiling — reading
gold.jsonl by path is caught by the path rule below, but a determined caller can
still evade both. Code review is the real control.

    make leakage-lint
"""

from __future__ import annotations

import ast
import sys
from pathlib import Path

SRC = Path(__file__).resolve().parents[1] / "src" / "verikg"

#: Components that must never see ground truth. `eval` is deliberately absent —
#: scoring against gold is its entire job.
PIPELINE = {"ingest", "extract", "detect", "verify", "retry", "graph", "api"}

#: Import targets that mean "you are looking at ground truth".
FORBIDDEN_IMPORTS = ("verikg.eval", "verikg.common.gold")

#: String literals that mean the same thing by another route.
FORBIDDEN_PATHS = ("gold.jsonl", "data/gold", "data\\gold")


def violations_in(path: Path, component: str) -> list[str]:
    out: list[str] = []
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))

    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            target = node.module
        elif isinstance(node, ast.Import):
            target = node.names[0].name
        elif isinstance(node, ast.Constant) and isinstance(node.value, str):
            if any(p in node.value for p in FORBIDDEN_PATHS):
                out.append(f"{path}:{node.lineno}: '{node.value}' — {component} must not read the gold set")
            continue
        else:
            continue

        if any(target == f or target.startswith(f + ".") for f in FORBIDDEN_IMPORTS):
            out.append(f"{path}:{node.lineno}: imports '{target}' — {component} must not see ground truth")

    return out


def main() -> int:
    found: list[str] = []
    for component in sorted(PIPELINE):
        for path in (SRC / component).rglob("*.py"):
            found.extend(violations_in(path, component))

    if found:
        print("ADR-007 LEAKAGE VIOLATIONS:\n", file=sys.stderr)
        for v in found:
            print(f"  {v}", file=sys.stderr)
        print(
            "\nIf you genuinely need this, the answer is a new field on a schema,"
            "\nnot an import. If you disagree with ADR-007, supersede it.",
            file=sys.stderr,
        )
        return 1

    print(f"leakage lint clean ({len(PIPELINE)} components checked)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
