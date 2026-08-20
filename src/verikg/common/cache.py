"""Content-addressed response cache (ADR-009, D-03).

Every LLM call goes through here. A hit costs nothing and, on a free tier, that
is the difference between a run finishing and a run dying at the daily quota.

The key is derived from the **whole** ``LLMRequest`` model, never from a
hand-written field list. This is the single most important property in this
file: D-03's trap is that a field left out of the key makes two different
requests collide, so you get a hit for a call you never made. Nothing crashes —
the results are just quietly wrong. Deriving from ``model_dump()`` means a field
added to ``LLMRequest`` tomorrow enters the key automatically, and the worst
case is an extra field (a slower run) rather than a missing one (a wrong
answer). Do not "optimise" this into an explicit field list.
"""

from __future__ import annotations

import hashlib
import json
import os
import tempfile
from collections.abc import Sequence
from pathlib import Path
from typing import Any, Final

from verikg.common.llm_types import CACHE_VERSION, LLMRequest, LLMResponse

#: Where cache entries live by default. The final location is blocked on B-07
#: (Sanket) — the run-directory layout decides whether this stays under ``runs/``.
DEFAULT_CACHE_ROOT: Final[Path] = Path("runs/.cache")

#: Matches ``CacheRef`` in ``schemas`` — ``^cache:sha256:[a-f0-9]{64}$``.
_KEY_PREFIX: Final[str] = "cache:sha256:"


class CacheKeyCollisionError(RuntimeError):
    """A stored entry does not match the request that addressed it.

    Two requests reached the same key. Either the key is missing a field —
    D-03's central failure mode — or this is a genuine SHA-256 collision. Either
    way the cached response does not answer this request, so it must not be
    returned and must not be quietly re-fetched.
    """

    def __init__(self, key: str, path: Path, differing_fields: Sequence[str]) -> None:
        self.key = key
        self.path = path
        self.differing_fields = tuple(differing_fields)
        super().__init__(
            f"Cache entry {path} was stored for a different request under key {key}. "
            f"Differing fields: {', '.join(self.differing_fields)}. "
            "Either a field is missing from the cache key (D-03) or this is a SHA-256 collision. "
            "Do not clear the cache until you know which."
        )


def _canonical_bytes(payload: object) -> bytes:
    """Serialize deterministically: sorted keys, no whitespace, explicit UTF-8.

    Used for both the hashed key material and the stored entry, so that what is
    on disk is byte-for-byte what was hashed. ``sort_keys`` recurses, which is
    what makes the nested ``response_format`` schema (D-06) stable regardless of
    the order the caller happened to build the dict in.
    """
    return json.dumps(payload, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def _request_payload(req: LLMRequest) -> dict[str, Any]:
    """The whole request as JSON-native data. See the module docstring."""
    return req.model_dump(mode="json")


def _differing_fields(left: dict[str, Any], right: dict[str, Any]) -> list[str]:
    """Field names where two request payloads disagree, for the collision message."""
    return sorted(name for name in left.keys() | right.keys() if left.get(name) != right.get(name))


def cache_key(req: LLMRequest, cache_version: int = CACHE_VERSION) -> str:
    """Content address of ``req`` under ``cache_version``.

    ``cache_version`` is the escape hatch from D-03: bump it by hand to
    invalidate every entry at once, without deleting a single file.
    """
    payload = {"cache_version": cache_version, "request": _request_payload(req)}
    return _KEY_PREFIX + hashlib.sha256(_canonical_bytes(payload)).hexdigest()


def _write_atomic(path: Path, data: bytes) -> None:
    """Write via a sibling temp file, then ``os.replace``.

    A free-tier run *will* be interrupted mid-write — a rate-limit backoff, a
    laptop suspending. A half-written entry that still parses as valid JSON is a
    corrupted result that no test would catch, so a reader must only ever see
    the complete file or no file at all.
    """
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=path.parent, prefix=".tmp")
    try:
        with os.fdopen(fd, "wb") as handle:
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp_name, path)
    except BaseException:
        Path(tmp_name).unlink(missing_ok=True)
        raise


class ResponseCache:
    """Disk-backed cache of ``LLMRequest`` -> ``LLMResponse`` pairs."""

    def __init__(self, root: Path = DEFAULT_CACHE_ROOT, cache_version: int = CACHE_VERSION) -> None:
        self._root = root
        self._cache_version = cache_version
        self._hits = 0
        self._misses = 0

    @property
    def root(self) -> Path:
        return self._root

    @property
    def cache_version(self) -> int:
        return self._cache_version

    @property
    def hits(self) -> int:
        return self._hits

    @property
    def misses(self) -> int:
        return self._misses

    def path_for(self, key: str) -> Path:
        """Shard on the first two byte-pairs of the digest.

        12k entries in one directory is slow to list and painful on Windows;
        two levels of 256 keeps every directory small while keeping the path
        short enough to stay well clear of the 260-char limit.
        """
        digest = key.removeprefix(_KEY_PREFIX)
        return self._root / digest[:2] / digest[2:4] / f"{digest}.json"

    def get(self, req: LLMRequest) -> LLMResponse | None:
        """Return the stored response with ``cached=True``, or ``None`` on a miss.

        Two different failures, two different answers:

        * **"I cannot read this file"** — corrupt, truncated, unparseable — is a
          miss. The cache is an optimisation; a bad file must cost one API call,
          not the whole run. ``ValidationError`` is a ``ValueError``, so the
          ``except`` below covers it.
        * **"I read it and it is for a different request"** raises
          ``CacheKeyCollisionError``. Swallowing that as a miss would paper over the
          exact bug D-03 is written to prevent — a field missing from the key —
          and returning a fresh API answer would hide it permanently.

        This check is what makes the stored request load-bearing rather than
        decorative: ``put`` writes the request for auditability (D-03 "Do this",
        item 3), and this is the audit, run on every single hit.
        """
        key = cache_key(req, self._cache_version)
        path = self.path_for(key)
        try:
            stored = json.loads(path.read_bytes())
            stored_version = stored["cache_version"]
            if not isinstance(stored_version, int):
                raise TypeError("cache_version is not an int")
            stored_request = LLMRequest.model_validate(stored["request"])
            response = LLMResponse.model_validate(stored["response"])
        except (OSError, ValueError, TypeError, KeyError, IndexError):
            self._misses += 1
            return None

        # Compare the *canonical payloads*, not the models. These are exactly the
        # bytes the digest was taken over, so a difference here is a real key bug
        # or a real SHA-256 collision — never an artefact of JSON normalising a
        # tuple into a list inside ``response_format``.
        differing = _differing_fields(_request_payload(req), _request_payload(stored_request))
        if stored_version != self._cache_version:
            differing.append("cache_version")
        if differing:
            raise CacheKeyCollisionError(key, path, differing)

        self._hits += 1
        return response.model_copy(update={"cached": True})

    def put(self, req: LLMRequest, resp: LLMResponse) -> LLMResponse:
        """Store the request *and* the response, and return the response with
        ``cache_ref`` pointing at the entry.

        The full request is written alongside the response so that any hit can
        be audited afterwards (D-03, "Do this", item 3) — that audit is the only
        way to catch a key that is missing a field.
        """
        key = cache_key(req, self._cache_version)
        stored = resp.model_copy(update={"cache_ref": key})
        payload = {
            "cache_version": self._cache_version,
            "key": key,
            "request": _request_payload(req),
            "response": stored.model_dump(mode="json"),
        }
        _write_atomic(self.path_for(key), _canonical_bytes(payload))
        return stored
