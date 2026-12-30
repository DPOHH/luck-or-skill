import shutil

import pytest
from conftest import ROOT
from dotenv import dotenv_values

from luck_or_skill.config import ConfigError, Settings, load_settings, market_of, normalise_symbol


def test_shipped_config_is_valid(settings):
    config = settings.config
    assert config.watchlist == ["NVDA", "AAPL", "TSLA", "SPY", "D05.SI"]
    assert config.cache_ttl_seconds.quote == 60
    assert config.cache_ttl_seconds.history == 12 * 3600
    assert config.cache_ttl_seconds.options == 15 * 60
    assert config.cache_ttl_seconds.news == 5 * 60


def test_paid_sources_are_off_and_unused_by_default(settings):
    providers = settings.config.providers
    assert not providers.paid.alphavantage.enabled
    assert not providers.paid.unusual_whales.enabled
    for kind in ("history", "quote", "intraday", "options", "news", "earnings"):
        order = getattr(providers, kind)
        assert {*order.us, *order.sgx} <= {"yfinance", "finnhub"}


def test_rate_limits_stay_under_the_free_tiers(settings):
    limits = settings.config.rate_limits
    assert limits["finnhub"].per_minute <= 60
    assert limits["finnhub"].per_second <= 30
    assert limits["alphavantage"].per_day <= 25


def test_typo_in_config_is_reported_by_name(tmp_path):
    text = (ROOT / "config.yaml").read_text(encoding="utf-8")
    (tmp_path / "config.yaml").write_text(text + "\nwatchlst: [NVDA]\n", encoding="utf-8")
    with pytest.raises(ConfigError, match="watchlst"):
        load_settings(tmp_path)


@pytest.mark.parametrize(
    ("raw", "clean"), [(" nvda ", "NVDA"), ("d05.si", "D05.SI"), ("BRK.B", "BRK-B")]
)
def test_symbols_are_normalised(raw, clean):
    assert normalise_symbol(raw) == clean


@pytest.mark.parametrize("raw", ["", "VOD.L", "NVDA; DROP", "../etc", "7203.T"])
def test_unsupported_symbols_are_refused(raw):
    with pytest.raises(ValueError, match="not a supported ticker"):
        normalise_symbol(raw)


def test_market_of():
    assert market_of("D05.SI") == "sgx"
    assert market_of("BRK-B") == "us"


def test_keys_come_from_env_file_and_never_show_in_repr(tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path)
    (tmp_path / ".env").write_text("FINNHUB_API_KEY=made-up-value\n", encoding="utf-8")
    settings = load_settings(tmp_path)
    assert settings.key("finnhub") == "made-up-value"
    assert "made-up-value" not in repr(settings)


def test_keys_elsewhere_on_the_computer_are_ignored(tmp_path, monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "made-up-value")
    shutil.copy(ROOT / "config.yaml", tmp_path)
    assert load_settings(tmp_path).keys_set() == []


def test_ai_model_has_a_default_and_can_be_set(tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path)
    assert load_settings(tmp_path).ai_model == "claude-opus-5-5"
    (tmp_path / ".env").write_text("ANTHROPIC_MODEL=claude-haiku-5-5\n", encoding="utf-8")
    assert load_settings(tmp_path).ai_model == "claude-haiku-5-5"


def test_blank_key_counts_as_not_set(tmp_path):
    shutil.copy(ROOT / "config.yaml", tmp_path)
    (tmp_path / ".env").write_text("FINNHUB_API_KEY=\n", encoding="utf-8")
    assert load_settings(tmp_path).key("finnhub") is None


def test_env_example_has_only_blank_values():
    values = dotenv_values(ROOT / ".env.example")
    assert "FINNHUB_API_KEY" in values
    assert not any(values.values())


def test_settings_lists_key_names_only():
    settings = Settings(load_settings(ROOT).config, ROOT, {"FINNHUB_API_KEY": "made-up-value"})
    assert settings.keys_set() == ["FINNHUB_API_KEY"]
