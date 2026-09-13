"""Cache-key and cache-store contract tests (D-03, ADR-009).

D-03's failure mode is silent: a field missing from the key produces a hit for a
call that was never made, and the run finishes with plausible wrong numbers. So
the field-coverage test below is driven from ``LLMRequest.model_fields`` — adding
a field to the contract without deciding how it mutates breaks this file, which
is exactly the alarm we want.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest
from pydantic import TypeAdapter

from verikg.common.cache import DEFAULT_CACHE_ROOT, CacheKeyCollisionError, ResponseCache, cache_key
from verikg.common.llm_types import CACHE_VERSION, LLMRequest, LLMResponse
from verikg.common.schemas import CacheRef

_PLACEHOLDER_REF = "cache:sha256:" + "0" * 64

#: One alternative value per ``LLMRequest`` field, each differing from the base
#: request below. Kept in sync with the contract by
#: ``test_every_request_field_has_a_mutation``.
_MUTATIONS: dict[str, Any] = {
    "provider": "nvidia",
    "model_id": "gemini-2.0-flash-lite-001",
    "prompt_text": "Extract triples from: Ibuprofen relieves headache.",
    "system_prompt": "You are a careful biomedical annotator.",
    "temperature": 0.7,
    "max_tokens": 512,
    "top_p": 0.9,
    "response_format": {"type": "json_schema", "schema": {"type": "object"}},
    # Keyed on purpose: a different thinking budget is a different answer, and the
    # A4-random control relies on distinct seeds producing distinct cache entries.
    "thinking_level": "low",
    "seed": 7,
}


def _base_request() -> LLMRequest:
    return LLMRequest(
        provider="gemini",
        model_id="gemini-2.0-flash-001",
        prompt_text="Extract triples from: Aspirin relieves headache.",
    )


def _response(text: str = "subject=aspirin") -> LLMResponse:
    return LLMResponse(
        text=text,
        input_tokens=120,
        output_tokens=42,
        model_id="gemini-2.0-flash-001",
        provider="gemini",
        finish_reason="stop",
        cache_ref=_PLACEHOLDER_REF,
    )


# --------------------------------------------------------------------------- #
# The key
# --------------------------------------------------------------------------- #
def test_every_request_field_has_a_mutation() -> None:
    """A new ``LLMRequest`` field must be consciously added to this suite.

    If this fails, do not just add the name — confirm the field really is in the
    key. An unkeyed field is a silent wrong answer (D-03).
    """
    assert set(LLMRequest.model_fields) == set(_MUTATIONS)


@pytest.mark.parametrize("field", sorted(LLMRequest.model_fields))
def test_changing_any_single_field_changes_the_key(field: str) -> None:
    base = _base_request()
    mutated = base.model_copy(update={field: _MUTATIONS[field]})
    assert mutated != base, f"mutation for {field!r} is not actually a change"
    assert cache_key(mutated) != cache_key(base)


def test_changing_nothing_keeps_the_key_identical() -> None:
    """D-03 'Do this', item 2 — the other half of the invariant."""
    assert cache_key(_base_request()) == cache_key(_base_request())
    once = _base_request()
    assert cache_key(once) == cache_key(once)


def test_key_matches_the_cache_ref_pattern() -> None:
    TypeAdapter(CacheRef).validate_python(cache_key(_base_request()))


def test_bumping_cache_version_changes_the_key() -> None:
    req = _base_request()
    assert cache_key(req, cache_version=CACHE_VERSION) != cache_key(req, cache_version=CACHE_VERSION + 1)


def test_nested_response_format_serializes_deterministically() -> None:
    """Same schema, different insertion order, same key — sort_keys recurses."""
    base = _base_request()
    first = base.model_copy(
        update={"response_format": {"type": "json_schema", "schema": {"a": 1, "b": [1, 2]}}}
    )
    second = base.model_copy(
        update={"response_format": {"schema": {"b": [1, 2], "a": 1}, "type": "json_schema"}}
    )
    assert cache_key(first) == cache_key(second)


def test_non_ascii_prompts_are_keyed_stably() -> None:
    """Explicit UTF-8: an accented passage must not depend on the platform."""
    req = _base_request().model_copy(update={"prompt_text": "Café — naïve ünicode passage."})
    assert cache_key(req) == cache_key(req.model_copy())


# --------------------------------------------------------------------------- #
# The store
# --------------------------------------------------------------------------- #
def test_put_then_get_round_trips_with_cached_true(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    req, resp = _base_request(), _response()

    stored = cache.put(req, resp)
    assert stored.cache_ref == cache_key(req)
    assert stored.text == resp.text

    hit = cache.get(req)
    assert hit is not None
    assert hit.cached is True
    assert hit == stored.model_copy(update={"cached": True})
    assert (cache.hits, cache.misses) == (1, 0)


def test_miss_returns_none_and_counts(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    assert cache.get(_base_request()) is None
    assert (cache.hits, cache.misses) == (0, 1)


def test_a_different_request_does_not_hit(tmp_path: Path) -> None:
    """The whole point: no hit for a call that was never made."""
    cache = ResponseCache(tmp_path)
    req = _base_request()
    cache.put(req, _response())
    other = req.model_copy(update={"temperature": 0.7})
    assert cache.get(other) is None
    assert cache.get(req) is not None


def test_cache_version_isolates_entries(tmp_path: Path) -> None:
    req = _base_request()
    ResponseCache(tmp_path, cache_version=1).put(req, _response())
    assert ResponseCache(tmp_path, cache_version=2).get(req) is None
    assert ResponseCache(tmp_path, cache_version=1).get(req) is not None


def test_stored_request_round_trips_back_to_an_equal_request(tmp_path: Path) -> None:
    """D-03 'Do this', item 3 — every hit must be auditable after the fact."""
    cache = ResponseCache(tmp_path)
    req = _base_request().model_copy(
        update={
            "system_prompt": "Be exact.",
            "top_p": 0.95,
            "response_format": {"type": "json_schema", "schema": {"type": "object"}},
        }
    )
    cache.put(req, _response())

    payload = json.loads(cache.path_for(cache_key(req)).read_bytes())
    assert LLMRequest.model_validate(payload["request"]) == req
    assert payload["key"] == cache_key(req)
    assert payload["cache_version"] == CACHE_VERSION


def test_entries_are_sharded_two_levels_deep(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    req = _base_request()
    cache.put(req, _response())

    digest = cache_key(req).removeprefix("cache:sha256:")
    path = tmp_path / digest[:2] / digest[2:4] / f"{digest}.json"
    assert path.is_file()
    assert cache.path_for(cache_key(req)) == path


@pytest.mark.parametrize("corrupt", ["truncate", "garbage", "empty", "wrong_shape", "null"])
def test_a_corrupt_entry_is_a_miss_not_an_exception(tmp_path: Path, corrupt: str) -> None:
    """An interrupted write must cost one API call, never the run."""
    cache = ResponseCache(tmp_path)
    req = _base_request()
    cache.put(req, _response())
    path = cache.path_for(cache_key(req))

    if corrupt == "truncate":
        raw = path.read_bytes()
        path.write_bytes(raw[: len(raw) // 2])
    elif corrupt == "garbage":
        path.write_bytes(b"\x00\x01not json at all")
    elif corrupt == "empty":
        path.write_bytes(b"")
    elif corrupt == "wrong_shape":
        path.write_text(json.dumps({"response": {"text": "no token counts"}}), encoding="utf-8")
    else:
        path.write_text("null", encoding="utf-8")

    # Explicitly NOT a CacheKeyCollisionError — the file could not be read at all, so
    # there is nothing to compare the request against. Re-fetching is safe.
    assert cache.get(req) is None
    assert cache.misses == 1


# --------------------------------------------------------------------------- #
# Collision detection — the stored request is checked on every hit
# --------------------------------------------------------------------------- #
def _write_entry(path: Path, request: Any, response: Any, cache_version: int = CACHE_VERSION) -> None:
    """Hand-forge an entry at ``path``. Bypasses ``put`` on purpose."""
    path.parent.mkdir(parents=True, exist_ok=True)
    payload = {"cache_version": cache_version, "key": "forged", "request": request, "response": response}
    path.write_text(json.dumps(payload), encoding="utf-8")


def test_entry_stored_for_a_different_request_raises_and_names_the_field(tmp_path: Path) -> None:
    """D-03's central failure mode, made loud instead of silent."""
    cache = ResponseCache(tmp_path)
    looked_up = _base_request()
    impostor = looked_up.model_copy(update={"prompt_text": "A completely different passage."})
    _write_entry(
        cache.path_for(cache_key(looked_up)),
        impostor.model_dump(mode="json"),
        _response().model_dump(mode="json"),
    )

    with pytest.raises(CacheKeyCollisionError) as excinfo:
        cache.get(looked_up)

    assert excinfo.value.differing_fields == ("prompt_text",)
    assert "prompt_text" in str(excinfo.value)
    assert cache_key(looked_up) in str(excinfo.value)


def test_collision_names_every_differing_field(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    looked_up = _base_request()
    impostor = looked_up.model_copy(update={"temperature": 0.7, "max_tokens": 512})
    _write_entry(
        cache.path_for(cache_key(looked_up)),
        impostor.model_dump(mode="json"),
        _response().model_dump(mode="json"),
    )

    with pytest.raises(CacheKeyCollisionError) as excinfo:
        cache.get(looked_up)
    assert excinfo.value.differing_fields == ("max_tokens", "temperature")


def test_a_mismatched_stored_cache_version_raises(tmp_path: Path) -> None:
    """``cache_version`` is in the key, so a mismatch at this path is impossible
    through ``put`` — if it happens, the entry was not written by this cache."""
    cache = ResponseCache(tmp_path, cache_version=1)
    req = _base_request()
    _write_entry(
        cache.path_for(cache_key(req, 1)),
        req.model_dump(mode="json"),
        _response().model_dump(mode="json"),
        cache_version=7,
    )

    with pytest.raises(CacheKeyCollisionError) as excinfo:
        cache.get(req)
    assert excinfo.value.differing_fields == ("cache_version",)


def test_a_collision_counts_as_neither_hit_nor_miss(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    req = _base_request()
    _write_entry(
        cache.path_for(cache_key(req)),
        req.model_copy(update={"model_id": "other"}).model_dump(mode="json"),
        _response().model_dump(mode="json"),
    )

    with pytest.raises(CacheKeyCollisionError):
        cache.get(req)
    assert (cache.hits, cache.misses) == (0, 0)


def test_verification_does_not_fire_on_the_happy_path(tmp_path: Path) -> None:
    """No false positives on a fully-populated request, read back repeatedly."""
    cache = ResponseCache(tmp_path)
    req = _base_request().model_copy(
        update={
            "system_prompt": "Be exact.",
            "temperature": 0.3,
            "top_p": 0.95,
            "max_tokens": 256,
            "response_format": {"type": "json_schema", "schema": {"required": ["s", "p", "o"]}},
        }
    )
    cache.put(req, _response())

    for _ in range(3):
        hit = cache.get(req)
        assert hit is not None
        assert hit.cached is True
    assert (cache.hits, cache.misses) == (3, 0)


def test_json_normalisation_is_not_mistaken_for_a_collision(tmp_path: Path) -> None:
    """A tuple inside ``response_format`` round-trips as a list.

    Comparing models would raise here; comparing the canonical payloads — the
    exact bytes the digest was taken over — correctly sees no difference.
    """
    cache = ResponseCache(tmp_path)
    req = _base_request().model_copy(update={"response_format": {"enum": ("yes", "no")}})
    cache.put(req, _response())
    assert cache.get(req) is not None


def test_an_unparseable_stored_request_is_a_miss_not_a_collision(tmp_path: Path) -> None:
    """The sharp edge: "cannot read it" is a miss, "read it and it differs" raises."""
    cache = ResponseCache(tmp_path)
    req = _base_request()
    _write_entry(
        cache.path_for(cache_key(req)),
        {"provider": "not-a-real-provider"},
        _response().model_dump(mode="json"),
    )

    assert cache.get(req) is None
    assert (cache.hits, cache.misses) == (0, 1)


def test_put_leaves_no_temp_files_behind(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    cache.put(_base_request(), _response())
    assert [p.name for p in tmp_path.rglob(".tmp*")] == []


def test_put_overwrites_an_existing_entry_in_place(tmp_path: Path) -> None:
    cache = ResponseCache(tmp_path)
    req = _base_request()
    cache.put(req, _response("first"))
    cache.put(req, _response("second"))

    hit = cache.get(req)
    assert hit is not None
    assert hit.text == "second"
    assert len(list(tmp_path.rglob("*.json"))) == 1


def test_default_root_is_declared_but_never_used_by_tests() -> None:
    """Guard against a test accidentally writing into the real repo ``runs/``."""
    assert DEFAULT_CACHE_ROOT.as_posix() == "runs/.cache"
    assert ResponseCache(Path("x")).root == Path("x")
