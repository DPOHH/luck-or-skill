"""Checks that real vendors still answer the way we expect. Run with: pytest -m live"""

import pytest

from luck_or_skill.data.market import MarketData
from luck_or_skill.economy.figures import RULES
from luck_or_skill.economy.store import EconomyData
from luck_or_skill.models import Missing

pytestmark = pytest.mark.live


@pytest.mark.parametrize("symbol", ["NVDA", "D05.SI"])
def test_yahoo_prices(settings, database, symbol):
    market = MarketData(settings, database)
    bars, quote = market.history(symbol), market.quote(symbol)
    assert len(bars.bars) > 5000
    assert quote.price == pytest.approx(bars.bars[-1].close, rel=0.2)


def test_yahoo_has_no_such_ticker(settings, database):
    assert isinstance(MarketData(settings, database).history("ZZZZQ"), Missing)


def test_official_figures(settings, database):
    data = EconomyData(settings, database)
    economy = data.economy()
    assert economy.missing == []
    assert len(economy.figures) == len(RULES)
    assert economy.calendar.notes == []
    assert economy.upcoming
    assert -5 < economy.get("cpi").value < 20
    assert data.announcements().notes == []
