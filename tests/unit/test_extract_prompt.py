"""Versioned prompt loading (ADR-014, FR-2.4)."""

from __future__ import annotations

from pathlib import Path

import pytest

from verikg.extract.prompt import load_prompt

REPO = Path(__file__).resolve().parents[2]

DOC = """# Demo prompt

Some prose.

## Template

```
Extract from {{passage}} please.
```
"""


def write(tmp_path: Path, name: str, content: str) -> Path:
    path = tmp_path / name
    path.write_text(content, encoding="utf-8", newline="\n")
    return path


def test_shipped_extract_prompt_loads_with_one_variable() -> None:
    prompt = load_prompt(REPO / "prompts" / "extract.v1.md")
    assert prompt.name == "extract.v1"
    assert prompt.variables == frozenset({"passage"})


def test_render_fills_placeholders_and_rejects_mismatches(tmp_path: Path) -> None:
    prompt = load_prompt(write(tmp_path, "demo.v1.md", DOC))
    assert prompt.render(passage="X") == "Extract from X please."
    with pytest.raises(ValueError, match="missing"):
        prompt.render()
    with pytest.raises(ValueError, match="unexpected"):
        prompt.render(passage="X", extra="Y")


def test_hash_covers_prose_not_just_the_template(tmp_path: Path) -> None:
    first = load_prompt(write(tmp_path, "demo.v1.md", DOC))
    second = load_prompt(write(tmp_path / "..", "demo.v1.md", DOC.replace("Some prose.", "Other prose.")))
    assert first.body == second.body
    assert first.prompt_id != second.prompt_id


@pytest.mark.parametrize(
    ("name", "content", "message"),
    [
        ("demo.md", DOC, "named"),
        ("demo.v1.md", "# no template here\n", "Template"),
        ("demo.v1.md", DOC.replace("Extract from {{passage}} please.", "TODO"), "skeleton"),
    ],
)
def test_bad_prompt_files_are_refused(tmp_path: Path, name: str, content: str, message: str) -> None:
    with pytest.raises(ValueError, match=message):
        load_prompt(write(tmp_path, name, content))
