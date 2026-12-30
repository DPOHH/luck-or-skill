from datetime import UTC, date, datetime, timedelta

import pytest

from luck_or_skill.indicators.options import (
    delta,
    implied_vol,
    option_metrics,
    option_price,
    usable_price,
)
from luck_or_skill.models import Contract, OptionChain

CLOSE = datetime(2026, 12, 17, 21, tzinfo=UTC)  # 16:00 in New York
RATE = 0.04


def contract(side="call", strike=100.0, expiry=date(2027, 1, 15), **changes):
    fields = {
        "last_price": 5.0,
        "last_trade": CLOSE,
        "bid": 0.0,
        "ask": 0.0,
        "volume": 100.0,
        "open_interest": 200.0,
    }
    return Contract(expiry=expiry, side=side, strike=strike, **(fields | changes))


def chain(contracts, live=False):
    return OptionChain(
        symbol="TEST",
        source="fake",
        as_of=CLOSE,
        fetched_at=CLOSE,
        delayed=True,
        underlying_price=100.0,
        expiries=sorted({c.expiry for c in contracts}),
        quotes_live=live,
        contracts=contracts,
    )


def metrics(contracts, live=False, spot=100.0, min_premium=0.0):
    return option_metrics(chain(contracts, live), spot, RATE, 500, min_premium)


def priced_chain(vol, days=(15, 29, 43), forward=100.0):
    """A full chain priced from a known volatility, which the code must then recover."""
    contracts = []
    for n in days:
        expiry = date(2026, 12, 17) + timedelta(days=n)
        years = n / 365
        for strike in range(70, 135):
            for side in ("call", "put"):
                price = option_price(side, forward, strike, years, RATE, vol(strike, n))
                contracts.append(contract(side, float(strike), expiry, last_price=price))
    return contracts


# The formula ----------------------------------------------------------------------


def test_matches_the_textbook_example():
    # Hull, Options, Futures and Other Derivatives: S=42, K=40, r=10%, T=0.5, vol=20%.
    forward = 42 * 1.0512710963760241
    assert option_price("call", forward, 40, 0.5, 0.10, 0.20) == pytest.approx(4.76, abs=0.005)
    assert option_price("put", forward, 40, 0.5, 0.10, 0.20) == pytest.approx(0.81, abs=0.005)


@pytest.mark.parametrize("side", ["call", "put"])
@pytest.mark.parametrize("vol", [0.08, 0.35, 1.8])
def test_implied_vol_undoes_the_price(side, vol):
    price = option_price(side, 100, 105, 0.1, RATE, vol)
    assert implied_vol(side, price, 100, 105, 0.1, RATE) == pytest.approx(vol, abs=1e-4)


def test_impossible_prices_have_no_implied_vol():
    assert implied_vol("call", 0.0, 100, 105, 0.1, RATE) is None
    assert implied_vol("call", 150.0, 100, 105, 0.1, RATE) is None
    assert implied_vol("call", 5.0, 100, 105, 0.0, RATE) is None


def test_delta_signs():
    assert delta("call", 100, 100, 0.1, 0.3) == pytest.approx(0.519, abs=0.001)
    assert delta("put", 100, 100, 0.1, 0.3) == pytest.approx(-0.481, abs=0.001)


# Whole chains ----------------------------------------------------------------------


def test_recovers_a_known_flat_volatility():
    result = metrics(priced_chain(lambda strike, days: 0.40))
    assert result.iv_30 == pytest.approx(0.40, abs=0.001)
    assert result.skew == pytest.approx(0, abs=0.005)
    assert result.put_call_volume == 1


def test_thirty_day_figure_blends_the_expiries_either_side():
    result = metrics(priced_chain(lambda strike, days: 0.30 if days < 30 else 0.50))
    assert 0.30 < result.iv_30 < 0.34  # 29 days is far nearer to 30 than 43 days is


def test_dearer_puts_give_positive_skew():
    result = metrics(priced_chain(lambda strike, days: 0.40 + (100 - strike) * 0.004))
    assert result.skew > 0.1
    assert result.skew_expiry == date(2027, 1, 15)


def test_dividends_do_not_distort_volatility():
    # The options expect 98 while the shares trade at 100, as before a large dividend.
    result = metrics(priced_chain(lambda strike, days: 0.40, forward=98.0))
    assert result.iv_30 == pytest.approx(0.40, abs=0.001)


def test_old_trades_are_ignored_when_the_market_is_closed():
    old = contract(last_trade=CLOSE - timedelta(hours=2))
    assert usable_price(old, chain([old])) is None
    assert usable_price(contract(), chain([contract()])) == 5


def test_live_market_uses_the_midpoint_and_rejects_wide_spreads():
    good, wide = contract(bid=4.0, ask=4.4), contract(bid=1.0, ask=3.0)
    assert usable_price(good, chain([good], live=True)) == pytest.approx(4.2)
    assert usable_price(wide, chain([wide], live=True)) is None


def test_volume_left_over_from_an_earlier_day_is_not_counted():
    fresh = [contract("call", volume=100), contract("put", volume=50)]
    old = contract("put", strike=90.0, volume=9999, last_trade=CLOSE - timedelta(days=1))
    result = metrics([*fresh, old])
    assert result.put_call_volume == 0.5
    assert result.traded == 150


def test_put_call_without_calls_is_missing_not_infinite():
    assert metrics([contract("put")]).put_call_volume is None


def test_max_pain_by_hand():
    # Paid out at 90: 100 puts are 10 in the money = 1000. At 100: 0 + 0. At 110: 50 calls = 500.
    held = [
        contract("put", 100.0, open_interest=100),
        contract("call", 100.0, open_interest=50),
        contract("put", 90.0, open_interest=1),
        contract("call", 110.0, open_interest=1),
    ]
    assert metrics(held).max_pain == 100


def test_unusual_contracts_need_all_three_conditions():
    unusual = contract("call", 101.0, volume=1000, open_interest=10, last_price=5.0)
    others = [
        contract("call", 102.0, volume=1000, open_interest=1000, last_price=5.0),  # not above OI
        contract("call", 103.0, volume=499, open_interest=1, last_price=50.0),  # too few
        contract("call", 104.0, volume=1000, open_interest=1, last_price=0.1),  # too small
        contract("call", 105.0, volume=1000, open_interest=None, last_price=5.0),  # OI unknown
    ]
    result = metrics([unusual, *others], min_premium=250_000)
    assert [u.contract.strike for u in result.unusual] == [101.0]
    assert result.unusual[0].premium == 500_000
    assert result.unusual_balance == 1


def test_no_unusual_contracts_is_balanced():
    assert metrics([contract()], min_premium=1e12).unusual_balance == 0


def test_thinly_traded_chain_gives_no_volatility_rather_than_a_guess():
    result = metrics([contract("call", 150.0), contract("put", 60.0)])
    assert result.iv_30 is None
    assert result.skew is None
