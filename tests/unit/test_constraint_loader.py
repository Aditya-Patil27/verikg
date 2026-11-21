"""Unit tests for verify/constraint_loader.py.

Tests: structural parsing, semantic validation (reason-code partition),
error cases. No I/O with real YAML files — all fixtures are in-memory strings.
"""

from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from verikg.verify.constraint_loader import (
    ConstraintLoadError,
    ConstraintSet,
    load_constraint_set,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

_VALID_YAML = textwrap.dedent("""\
    meta:
      schema_version: "test.v1"
      tbox_source: "Test T-Box"
      issued: "2026-09-11"
    classes:
      - name: Drug
        uri_prefix: "UMLS:T121"
      - name: Disease
        uri_prefix: "UMLS:T047"
    shapes:
      - id: "test:treats-domain"
        targetRelation: "treats"
        constraint: "domain"
        allowedTypes:
          - Drug
        maxCount: null
        reason_code: "DOMAIN_VIOLATION"
      - id: "test:treats-range"
        targetRelation: "treats"
        constraint: "range"
        allowedTypes:
          - Disease
        maxCount: null
        reason_code: "RANGE_VIOLATION"
      - id: "test:diagnoses-card"
        targetRelation: "diagnoses"
        constraint: "cardinality"
        allowedTypes: []
        maxCount: 1
        reason_code: "CARDINALITY_VIOLATION"
""")


def _write_tmp(tmp_path: Path, content: str) -> Path:
    p = tmp_path / "constraints.yaml"
    p.write_text(content, encoding="utf-8")
    return p


# ---------------------------------------------------------------------------
# Happy-path tests
# ---------------------------------------------------------------------------


def test_valid_yaml_parses(tmp_path: Path) -> None:
    path = _write_tmp(tmp_path, _VALID_YAML)
    cs = load_constraint_set(path)
    assert isinstance(cs, ConstraintSet)
    assert cs.meta.schema_version == "test.v1"
    assert cs.meta.tbox_source == "Test T-Box"


def test_classes_are_parsed(tmp_path: Path) -> None:
    path = _write_tmp(tmp_path, _VALID_YAML)
    cs = load_constraint_set(path)
    assert cs.class_names == {"Drug", "Disease"}
    assert cs.classes[0].uri_prefix == "UMLS:T121"


def test_shapes_are_parsed(tmp_path: Path) -> None:
    path = _write_tmp(tmp_path, _VALID_YAML)
    cs = load_constraint_set(path)
    assert len(cs.shapes) == 3
    assert cs.known_relations == {"treats", "diagnoses"}


def test_domain_shape_fields(tmp_path: Path) -> None:
    from verikg.common.reasons import ReasonCode

    path = _write_tmp(tmp_path, _VALID_YAML)
    cs = load_constraint_set(path)
    domain_shape = next(s for s in cs.shapes if s.constraint == "domain")
    assert domain_shape.target_relation == "treats"
    assert "Drug" in domain_shape.allowed_types
    assert domain_shape.reason_code == ReasonCode.DOMAIN_VIOLATION
    assert domain_shape.max_count is None


def test_cardinality_shape_max_count(tmp_path: Path) -> None:
    path = _write_tmp(tmp_path, _VALID_YAML)
    cs = load_constraint_set(path)
    card_shape = next(s for s in cs.shapes if s.constraint == "cardinality")
    assert card_shape.max_count == 1


def test_constraint_set_is_frozen(tmp_path: Path) -> None:
    """ConstraintSet is a frozen dataclass — should not be mutable."""
    path = _write_tmp(tmp_path, _VALID_YAML)
    cs = load_constraint_set(path)
    with pytest.raises((AttributeError, TypeError)):
        cs.meta = cs.meta  # type: ignore[misc]


# ---------------------------------------------------------------------------
# Real YAML file smoke test
# ---------------------------------------------------------------------------


def test_load_real_umls_constraint_file() -> None:
    """The committed UMLS Semantic Network set must parse without errors."""
    real_path = Path("configs/constraints/umls_semnet.v1.yaml")
    if not real_path.exists():
        pytest.skip("umls_semnet.v1.yaml not found — run from repo root")
    cs = load_constraint_set(real_path)
    assert len(cs.classes) > 0
    assert len(cs.shapes) > 0
    assert cs.meta.schema_version.startswith("umls.")


def test_load_real_wikidata_constraint_file() -> None:
    """The committed wikidata.v1.yaml must parse without errors."""
    real_path = Path("configs/constraints/wikidata.v1.yaml")
    if not real_path.exists():
        pytest.skip("wikidata.v1.yaml not found — run from repo root")
    cs = load_constraint_set(real_path)
    assert len(cs.classes) > 0
    assert len(cs.shapes) > 0
    assert cs.meta.schema_version.startswith("wikidata.")


# ---------------------------------------------------------------------------
# Error cases
# ---------------------------------------------------------------------------


def test_detect_owned_reason_code_is_rejected(tmp_path: Path) -> None:
    """A shape referencing NO_SPAN_SUPPORT (a detect code) must fail."""
    bad_yaml = textwrap.dedent("""\
        meta:
          schema_version: "bad.v1"
          tbox_source: "Bad"
          issued: "2026-01-01"
        classes:
          - name: Foo
            uri_prefix: "X:001"
        shapes:
          - id: "bad:shape"
            targetRelation: "treats"
            constraint: "domain"
            allowedTypes: [Foo]
            maxCount: null
            reason_code: "NO_SPAN_SUPPORT"
    """)
    path = _write_tmp(tmp_path, bad_yaml)
    with pytest.raises(ConstraintLoadError, match="not owned by 'verify'"):
        load_constraint_set(path)


def test_extract_owned_reason_code_is_rejected(tmp_path: Path) -> None:
    """MALFORMED (owned by extract) must also be rejected."""
    bad_yaml = textwrap.dedent("""\
        meta:
          schema_version: "bad.v1"
          tbox_source: "Bad"
          issued: "2026-01-01"
        classes: []
        shapes:
          - id: "bad:shape"
            targetRelation: "treats"
            constraint: "range"
            allowedTypes: []
            maxCount: null
            reason_code: "MALFORMED"
    """)
    path = _write_tmp(tmp_path, bad_yaml)
    with pytest.raises(ConstraintLoadError, match="not owned by 'verify'"):
        load_constraint_set(path)


def test_unknown_constraint_type_raises(tmp_path: Path) -> None:
    bad_yaml = textwrap.dedent("""\
        meta:
          schema_version: "bad.v1"
          tbox_source: "Bad"
          issued: "2026-01-01"
        classes: []
        shapes:
          - id: "bad:shape"
            targetRelation: "treats"
            constraint: "inverse_domain"
            allowedTypes: []
            maxCount: null
            reason_code: "DOMAIN_VIOLATION"
    """)
    path = _write_tmp(tmp_path, bad_yaml)
    with pytest.raises(ConstraintLoadError, match="inverse_domain"):
        load_constraint_set(path)


def test_unknown_reason_code_raises(tmp_path: Path) -> None:
    bad_yaml = textwrap.dedent("""\
        meta:
          schema_version: "bad.v1"
          tbox_source: "Bad"
          issued: "2026-01-01"
        classes: []
        shapes:
          - id: "bad:shape"
            targetRelation: "treats"
            constraint: "domain"
            allowedTypes: []
            maxCount: null
            reason_code: "NONEXISTENT_CODE"
    """)
    path = _write_tmp(tmp_path, bad_yaml)
    with pytest.raises(ConstraintLoadError, match="not a valid ReasonCode"):
        load_constraint_set(path)


def test_missing_meta_key_raises(tmp_path: Path) -> None:
    bad_yaml = textwrap.dedent("""\
        meta:
          schema_version: "bad.v1"
          tbox_source: "Bad"
        classes: []
        shapes: []
    """)
    path = _write_tmp(tmp_path, bad_yaml)
    with pytest.raises(ConstraintLoadError, match="issued"):
        load_constraint_set(path)


def test_invalid_max_count_raises(tmp_path: Path) -> None:
    bad_yaml = textwrap.dedent("""\
        meta:
          schema_version: "bad.v1"
          tbox_source: "Bad"
          issued: "2026-01-01"
        classes: []
        shapes:
          - id: "bad:shape"
            targetRelation: "treats"
            constraint: "cardinality"
            allowedTypes: []
            maxCount: -1
            reason_code: "CARDINALITY_VIOLATION"
    """)
    path = _write_tmp(tmp_path, bad_yaml)
    with pytest.raises(ConstraintLoadError, match="positive integer"):
        load_constraint_set(path)


def test_invalid_yaml_raises(tmp_path: Path) -> None:
    path = _write_tmp(tmp_path, "{ bad: [yaml: }")
    with pytest.raises(ConstraintLoadError, match="Failed to parse YAML"):
        load_constraint_set(path)
