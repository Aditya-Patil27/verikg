"""The only path to a model in this codebase (ADR-009, ADR-010, D-04).

Nothing calls a provider directly. Everything goes through :class:`CachedLLMClient`,
which layers, in this order:

    cache  ->  rate limit  ->  provider

The order is the whole design. A cache hit must never touch the rate limiter,
because free-tier quota is the scarcest resource in the project (D-04: 500-1,000
calls/day against 10,000-12,000 total calls). Spending a day's quota re-serving
answers already on disk would turn a 12-day project into a 20-day one, and would
do it silently.

The second load-bearing rule lives in :meth:`CachedLLMClient._assert_same_model`.
D-01's one unbreakable rule is **one run = one model**. Providers alias floating
names (``-latest``, or a family name that silently rolls to a new snapshot), so
"the model I asked for" and "the model that answered" are different facts and are
compared here on every single call.
"""

from __future__ import annotations

import json
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from verikg.common.llm_types import LLMRequest, LLMResponse, Provider

if TYPE_CHECKING:  # pragma: no cover - import-only, keeps the runtime graph thin
    from verikg.common.cache import ResponseCache
    from verikg.common.cost import CostMeter
    from verikg.common.ratelimit import RateLimitBudget

__all__ = [
    "CachedLLMClient",
    "LLMProvider",
    "ModelMismatchError",
    "looks_like_json",
    "needs_repair",
]


class ModelMismatchError(RuntimeError):
    """The model that answered is not the model that was asked for (D-01).

    Deliberately fatal. The alternative — accepting the substitute and carrying
    on — produces a run whose numbers are a blend of two models, with nothing in
    the logs to say so. That failure is undetectable after the fact, which is
    exactly why it is raised rather than warned about.
    """


@runtime_checkable
class LLMProvider(Protocol):
    """One adapter to one hosted (or fake) model API.

    Providers are deliberately thin: build a request, send it, parse real token
    counts back out. Everything policy-shaped — caching, quota, budget, retries
    on *content* — belongs to the layers above, so that swapping Gemini for NVIDIA
    NIM (D-01's second choice) changes exactly one file.
    """

    name: Provider

    def complete(self, req: LLMRequest) -> LLMResponse:
        """Send ``req`` and return what came back, with real token counts (D-02)."""
        ...


class CachedLLMClient:
    """Cache -> rate limit -> provider. The only path to a model in this codebase.

    Every collaborator is optional so that a unit test, a ``--no-cache`` variance
    study (ADR-009) and an unmetered smoke run all use the same code path rather
    than a second, less-tested one.
    """

    def __init__(
        self,
        provider: LLMProvider,
        cache: ResponseCache | None = None,
        meter: CostMeter | None = None,
        limiter: RateLimitBudget | None = None,
    ) -> None:
        self._provider = provider
        self._cache = cache
        self._meter = meter
        self._limiter = limiter

    @property
    def provider(self) -> LLMProvider:
        return self._provider

    def complete(self, req: LLMRequest) -> LLMResponse:
        """Resolve ``req``, from disk if possible and from the API only if not."""
        if self._cache is not None:
            hit = self._cache.get(req)
            if hit is not None:
                # A cached entry recorded under a different model is a corrupted
                # cache, and corrupts the run just as thoroughly as a live
                # substitution would (D-01). Same check, same verdict.
                self._assert_same_model(req, hit)
                # Metered so the hit shows up in the run's cache-hit rate, which
                # is itself a reported number (ADR-009). ``CostMeter.record``
                # spends nothing for ``cached=True``.
                if self._meter is not None:
                    self._meter.record(hit)
                # NOTE the absence of a ``limiter.acquire()`` here. This is the
                # entire point of the cache under D-04.
                return hit

        # Quota is consumed by the *attempt*, so it is taken before the call and
        # is not refunded if the call fails. The provider's own transient-failure
        # retries happen inside ``complete`` and count as one acquisition — the
        # cost meter likewise sees one record per logical call, never one per
        # HTTP attempt.
        if self._limiter is not None:
            self._limiter.acquire()

        resp = self._provider.complete(req)
        # Checked before ``put``: a wrong-model response must not be written to
        # disk, or every later run replays the contamination from cache.
        self._assert_same_model(req, resp)

        if self._cache is not None:
            # ``put`` returns the response stamped with the authoritative
            # ``cache_ref``; the provider's own stamp is provisional.
            resp = self._cache.put(req, resp)
        if self._meter is not None:
            self._meter.record(resp)
        return resp

    @staticmethod
    def _assert_same_model(req: LLMRequest, resp: LLMResponse) -> None:
        """Enforce D-01's one unbreakable rule: one run = one model."""
        if resp.model_id != req.model_id:
            raise ModelMismatchError(
                f"asked for model_id={req.model_id!r} but the response reports "
                f"{resp.model_id!r} (provider={resp.provider!r}). One run = one model "
                f"(D-01): pin an exact version string, never a family alias."
            )
        if resp.provider != req.provider:
            raise ModelMismatchError(
                f"asked for provider={req.provider!r} but the response reports "
                f"{resp.provider!r}. The same model served by two providers can "
                f"answer differently (D-03)."
            )


def looks_like_json(text: str) -> bool:
    """True when ``text`` parses as a JSON object or array.

    Cheap gate for the D-06 repair seam, not a schema validator. A bare scalar
    (``"42"``, ``"null"``) is legal JSON but can never satisfy a forced-JSON
    extraction schema, so it is reported as *not* JSON here — the caller's real
    question is "did I get a document back", not "is this a JSON token".
    """
    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        return False
    return isinstance(parsed, dict | list)


def needs_repair(req: LLMRequest, resp: LLMResponse) -> bool:
    """The D-06 seam: did a forced-JSON request come back as something else?

    This predicate is the *whole* of the repair path that lives in this module.
    It answers the question; it does not act on the answer.

    Under D-06 the project runs schema-constrained decoding, so this should fire
    close to never — that is the reason for choosing Gemini in D-01. But
    ``FR-2.2`` requires a bounded repair to exist for whatever falls through, and
    ``ReasonCode.MALFORMED`` is the code that repair path emits.

    **The loop that consumes this belongs to the retry controller (Phase 3,
    ``verikg.retry``), not here.** Putting a repair loop inside the LLM client
    would make it invisible to the attempt chain: every attempt has to become a
    ``Candidate`` row with its own ``attempt_index`` and ``triggering_reason``
    (see ``schemas.Candidate``), because the retry-yield analysis in Phase P4 is
    computed from that chain. A silent repair inside this client would spend
    free-tier quota that no row accounts for and produce a yield curve missing
    its own retries.
    """
    return req.response_format is not None and not looks_like_json(resp.text)
