"""Cost meter tests (ADR-010, D-02).

Every assertion here guards a number that would otherwise be *plausibly wrong*
rather than obviously broken. A cache hit metered as a real call, or an unpriced
run reported as costing $0.00, produces a run that succeeds and a paper that
lies.
"""

from __future__ import annotations

import pytest

from verikg.common.cost import BudgetExceeded, CostMeter, TokenPrice
from verikg.common.llm_types import LLMResponse

# Any valid content address will do; these tests never look inside it.
CACHE_REF = "cache:sha256:" + "0" * 64

PRICE = TokenPrice(
    usd_per_mtok_in=1.0,
    usd_per_mtok_out=2.0,
    source="fixture price, not a real list price",
)


def response(*, input_tokens: int = 1000, output_tokens: int = 500, cached: bool = False) -> LLMResponse:
    return LLMResponse(
        text="{}",
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        model_id="stub-v1",
        provider="stub",
        finish_reason="stop",
        cache_ref=CACHE_REF,
        cached=cached,
    )


def test_uncached_response_adds_tokens_and_a_call() -> None:
    meter = CostMeter()
    meter.record(response(input_tokens=1000, output_tokens=500))

    snap = meter.snapshot()
    assert snap["input_tokens"] == 1000
    assert snap["output_tokens"] == 500
    assert snap["n_calls"] == 1
    assert snap["n_cache_hits"] == 0


def test_cached_response_spends_nothing() -> None:
    """The one that matters: a cache hit made no API call, so it cost no tokens.

    Getting this backwards inflates every cost number in the paper, silently.
    """
    meter = CostMeter(price=PRICE)
    meter.record(response(input_tokens=1000, output_tokens=500, cached=True))

    snap = meter.snapshot()
    assert snap["n_cache_hits"] == 1
    assert snap["n_calls"] == 0
    assert snap["input_tokens"] == 0
    assert snap["output_tokens"] == 0
    assert snap["shadow_usd"] == 0.0


def test_cache_hits_do_not_dilute_a_mixed_run() -> None:
    meter = CostMeter()
    meter.record(response(input_tokens=100, output_tokens=10))
    meter.record(response(input_tokens=999, output_tokens=999, cached=True))
    meter.record(response(input_tokens=200, output_tokens=20))

    snap = meter.snapshot()
    assert snap["input_tokens"] == 300
    assert snap["output_tokens"] == 30
    assert snap["n_calls"] == 2
    assert snap["n_cache_hits"] == 1


def test_shadow_usd_is_none_without_a_price_never_zero() -> None:
    """ "We did not price this" and "this was free" are different claims (D-02)."""
    meter = CostMeter()
    meter.record(response())
    assert meter.snapshot()["shadow_usd"] is None


def test_shadow_usd_is_computed_at_the_configured_price() -> None:
    meter = CostMeter(price=PRICE)
    meter.record(response(input_tokens=1_000_000, output_tokens=500_000))
    # 1M in @ $1/Mtok + 0.5M out @ $2/Mtok = $2.00
    assert meter.snapshot()["shadow_usd"] == pytest.approx(2.0)


def test_snapshot_carries_the_price_so_the_shadow_figure_can_be_recomputed() -> None:
    meter = CostMeter(price=PRICE)
    assert meter.snapshot()["price"] == {
        "usd_per_mtok_in": 1.0,
        "usd_per_mtok_out": 2.0,
        "source": "fixture price, not a real list price",
    }


def test_snapshot_price_is_none_when_unpriced() -> None:
    assert CostMeter().snapshot()["price"] is None


def test_meter_has_no_default_price() -> None:
    """A guessed list price is a fabricated number in the paper. D-01 pins it."""
    assert CostMeter().snapshot()["price"] is None
    assert CostMeter().snapshot()["shadow_usd"] is None


def test_budget_exceeded_fires_when_shadow_spend_reaches_the_cap() -> None:
    meter = CostMeter(max_cost_usd=2.0, price=PRICE)
    meter.record(response(input_tokens=500_000, output_tokens=0))  # $0.50

    with pytest.raises(BudgetExceeded):
        meter.record(response(input_tokens=1_500_000, output_tokens=0))  # -> $2.00


def test_snapshot_at_the_moment_of_abort_is_accurate() -> None:
    """``record`` counts first, then raises — so the abort snapshot is truthful."""
    meter = CostMeter(max_cost_usd=1.0, price=PRICE)
    with pytest.raises(BudgetExceeded):
        meter.record(response(input_tokens=1_000_000, output_tokens=0))

    snap = meter.snapshot()
    assert snap["input_tokens"] == 1_000_000
    assert snap["n_calls"] == 1
    assert snap["shadow_usd"] == pytest.approx(1.0)


def test_budget_does_not_fire_below_the_cap() -> None:
    meter = CostMeter(max_cost_usd=1.0, price=PRICE)
    meter.record(response(input_tokens=999_999, output_tokens=0))
    assert meter.snapshot()["n_calls"] == 1


def test_cache_hits_can_never_trip_the_budget() -> None:
    meter = CostMeter(max_cost_usd=0.000001, price=PRICE)
    for _ in range(1000):
        meter.record(response(input_tokens=1_000_000, output_tokens=1_000_000, cached=True))
    assert meter.snapshot()["n_cache_hits"] == 1000


def test_snapshot_keys_are_the_documented_contract() -> None:
    """These land verbatim in ``runs/<run_id>/results.json``. Renaming one is a schema change."""
    assert set(CostMeter().snapshot()) == {
        "input_tokens",
        "output_tokens",
        "n_calls",
        "n_cache_hits",
        "shadow_usd",
        "price",
        "budget_usd",
    }


def test_snapshot_reports_the_cap_so_an_unenforceable_budget_is_visible() -> None:
    """A cap set with no price can never bind; ``results.json`` must show that."""
    snap = CostMeter(max_cost_usd=5.0).snapshot()
    assert snap["budget_usd"] == 5.0
    assert snap["shadow_usd"] is None
