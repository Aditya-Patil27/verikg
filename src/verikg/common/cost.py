"""The cost meter (ADR-010, D-02).

**Tokens are the unit. Money is a shadow price.**

This project runs on free tiers with a ₹0 / $0 API budget (D-02), so a rupee
figure measured from invoices would always be zero and would tell a reader
nothing. What is really spent, and what anyone can re-check in 2028, is tokens.
So the meter counts ``input_tokens``, ``output_tokens`` and ``n_calls`` as the
primary result, and computes ``shadow_usd`` beside them as a clearly-labelled
*what this would have cost at list price* number — never a bill.

Because ``shadow_usd`` is derived, the price used to derive it travels with it in
:meth:`CostMeter.snapshot`. A reader of ``runs/<run_id>/results.json`` can then
recompute the figure themselves, or reprice it at 2028 rates. A shadow price
without its provenance is an unfalsifiable number.
"""

from __future__ import annotations

from verikg.common.llm_types import LLMResponse
from verikg.common.schemas import Base

#: Prices are quoted per million tokens, which is how every provider lists them.
_TOKENS_PER_MTOK = 1_000_000


class BudgetExceeded(RuntimeError):  # noqa: N818 — name pinned by the ADR-010 contract
    """The run's shadow spend reached ``max_cost_usd`` (ADR-010).

    The runner is expected to catch this, checkpoint, and abort cleanly — a
    budget cap that merely logs is not a cap.
    """


class TokenPrice(Base):
    """A model's public list price, plus where that number came from.

    ``source`` is not decoration. A shadow price whose origin is unrecorded
    cannot be audited or re-derived, which defeats the point of reporting one at
    all (D-02). Write where you read the price *and the date you read it*, e.g.
    ``"ai.google.dev/pricing, read 2026-09-01"``.
    """

    usd_per_mtok_in: float
    usd_per_mtok_out: float
    source: str


class CostMeter:
    """Accumulates token spend across a run and enforces the budget cap.

    Deliberately has no default price. Guessing a model's list price would put a
    fabricated number into the paper; the price arrives from config once D-01
    pins the exact model. With ``price=None`` the meter still reports the real
    unit — tokens — and reports ``shadow_usd`` as ``None`` rather than ``0.0``,
    because "we did not price this" and "this was free" are different claims.
    """

    def __init__(self, max_cost_usd: float | None = None, price: TokenPrice | None = None) -> None:
        self._max_cost_usd = max_cost_usd
        self._price = price
        self._input_tokens = 0
        self._output_tokens = 0
        self._n_calls = 0
        self._n_cache_hits = 0

    def record(self, resp: LLMResponse) -> None:
        """Meter one response. Raises :class:`BudgetExceeded` once the cap is reached.

        **A cached response spends nothing.** When ``resp.cached`` is True no API
        call was made and no tokens left the machine, so the hit counter moves
        and nothing else does. Counting a cache hit's tokens would inflate every
        cost number in the paper — and inflate it invisibly, because the run
        would still succeed. This is the single most important line in the file.

        The budget check happens *after* the counters move, so a snapshot taken
        while handling the exception describes the run as it actually stands at
        the moment of abort.
        """
        if resp.cached:
            self._n_cache_hits += 1
            return

        self._n_calls += 1
        self._input_tokens += resp.input_tokens
        self._output_tokens += resp.output_tokens

        spend = self._shadow_usd()
        if self._max_cost_usd is not None and spend is not None and spend >= self._max_cost_usd:
            # Reaching the cap is the abort point, not overshooting it: ADR-010
            # exists to prevent the next call, and the next call is what would
            # push past the line.
            raise BudgetExceeded(
                f"shadow spend ${spend:.6f} reached the cap ${self._max_cost_usd:.6f} "
                f"after {self._n_calls} call(s); run aborted (ADR-010)"
            )

    def snapshot(self) -> dict[str, object]:
        """The cost block of ``runs/<run_id>/results.json``. Keys are the file's contract.

        Exactly these keys, named exactly this way, because downstream tables and
        the paper's cost column read them verbatim:

        ``input_tokens``, ``output_tokens``, ``n_calls``, ``n_cache_hits``,
        ``shadow_usd``, ``price``, ``budget_usd``.

        ``price`` is dumped to a plain dict so the block stays JSON-serialisable
        and so the shadow figure can be recomputed by hand. ``budget_usd`` sits
        next to ``shadow_usd`` so a reader can always see whether a cap was in
        force — in particular, a run with ``budget_usd`` set and ``shadow_usd``
        of ``None`` had no price configured, so the cap could never bind.
        """
        return {
            "input_tokens": self._input_tokens,
            "output_tokens": self._output_tokens,
            "n_calls": self._n_calls,
            "n_cache_hits": self._n_cache_hits,
            "shadow_usd": self._shadow_usd(),
            "price": self._price.model_dump() if self._price is not None else None,
            "budget_usd": self._max_cost_usd,
        }

    def _shadow_usd(self) -> float | None:
        """List-price value of the tokens spent so far. ``None`` when unpriced (D-02)."""
        if self._price is None:
            return None
        return (
            self._input_tokens * self._price.usd_per_mtok_in
            + self._output_tokens * self._price.usd_per_mtok_out
        ) / _TOKENS_PER_MTOK
