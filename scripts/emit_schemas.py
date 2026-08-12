"""Generate docs/schemas/*.schema.json from the Pydantic models.

The models in ``verikg.common.schemas`` are the source of truth; these JSON
Schema files exist so teammates (and the frontend, and any non-Python reviewer)
can read the contract without running Python.

    make schemas        regenerate and write
    make schemas-check  fail if the committed files are stale (used by CI)
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from verikg.common.schemas import TABLES

OUT_DIR = Path(__file__).resolve().parents[1] / "docs" / "schemas"


def render(name: str) -> str:
    model = TABLES[name]
    schema = model.model_json_schema()
    schema["$schema"] = "https://json-schema.org/draft/2020-12/schema"
    schema["$id"] = f"https://verikg.dev/schemas/{name}.schema.json"
    schema["title"] = f"{name}.jsonl"
    schema["description"] = (
        f"One row of {name}.jsonl. GENERATED from verikg.common.schemas.{model.__name__} "
        f"by scripts/emit_schemas.py — do not edit by hand."
    )
    return json.dumps(schema, indent=2, sort_keys=True) + "\n"


def main(check_only: bool = False) -> int:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stale: list[str] = []

    for name in TABLES:
        path = OUT_DIR / f"{name}.schema.json"
        rendered = render(name)
        if check_only:
            if not path.exists() or path.read_text(encoding="utf-8") != rendered:
                stale.append(path.name)
        else:
            path.write_text(rendered, encoding="utf-8")
            print(f"wrote {path.relative_to(OUT_DIR.parents[1])}")

    if stale:
        print(f"STALE: {', '.join(stale)} — run `make schemas` and commit.", file=sys.stderr)
        return 1
    if check_only:
        print(f"{len(TABLES)} schemas up to date.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(check_only="--check" in sys.argv))
