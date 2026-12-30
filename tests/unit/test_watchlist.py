"""Adding, removing and searching for tickers."""

from types import SimpleNamespace

import pytest

from luck_or_skill.data.providers.yahoo import YahooProvider
from luck_or_skill.storage import watchlist as store
from luck_or_skill.storage.watchlist import Watchlist


def test_added_tickers_follow_the_starting_list(database):
    saved = Watchlist(database, ["NVDA", "SPY"])
    assert saved.symbols() == ["NVDA", "SPY"]
    saved.add("ko")
    saved.add("BRK.B")
    saved.add("KO")
    assert saved.symbols() == ["NVDA", "SPY", "KO", "BRK-B"]
    assert Watchlist(database, ["NVDA", "SPY"]).symbols() == saved.symbols()


def test_removing_lasts_and_can_be_undone(database):
    saved = Watchlist(database, ["NVDA", "SPY"])
    saved.remove("NVDA")
    assert saved.symbols() == ["SPY"]
    saved.add("NVDA")
    assert sorted(saved.symbols()) == ["NVDA", "SPY"]


def test_the_list_is_never_empty_or_too_long(database, monkeypatch):
    saved = Watchlist(database, ["NVDA"])
    with pytest.raises(ValueError, match="at least one"):
        saved.remove("NVDA")
    with pytest.raises(ValueError, match="isn't on"):
        saved.remove("KO")
    monkeypatch.setattr(store, "LIMIT", 2)
    saved.add("KO")
    with pytest.raises(ValueError, match="full"):
        saved.add("PEP")


@pytest.mark.parametrize("bad", ["../x", "<b>", "", "DROP TABLE"])
def test_bad_tickers_are_refused(database, bad):
    with pytest.raises(ValueError, match="not a supported ticker"):
        Watchlist(database, ["NVDA"]).add(bad)


def test_search_keeps_only_what_can_be_analysed():
    found = [
        {"symbol": "D05.SI", "longname": "DBS", "exchange": "SES", "quoteType": "EQUITY"},
        {"symbol": "SPY", "shortname": "SPDR", "exchange": "PCX", "quoteType": "ETF"},
        {"symbol": "DBSDY", "longname": "DBS ADR", "exchange": "PNK", "quoteType": "EQUITY"},
        {"symbol": "ES=F", "shortname": "Futures", "exchange": "CME", "quoteType": "FUTURE"},
        {"symbol": "X.L", "shortname": "London", "exchange": "LSE", "quoteType": "EQUITY"},
        {"symbol": "TOOLONGX", "shortname": "Odd", "exchange": "NMS", "quoteType": "EQUITY"},
        {"exchange": "NMS", "quoteType": "EQUITY"},
    ]
    yahoo = YahooProvider(
        lambda request: request(), 60, 7, finder=lambda *_, **__: SimpleNamespace(quotes=found)
    )
    matches = yahoo.search("anything")
    assert [(m.symbol, m.name, m.kind) for m in matches] == [
        ("D05.SI", "DBS", "Share"),
        ("SPY", "SPDR", "Fund (ETF)"),
    ]
