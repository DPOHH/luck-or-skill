"""Loads and validates config.yaml and .env."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

Market = Literal["us", "sgx"]
Kind = Literal["history", "quote", "intraday", "options", "news", "earnings", "fundamentals"]
PAID_VENDORS = ("alphavantage", "unusual_whales")
KEY_NAMES = {
    "finnhub": "FINNHUB_API_KEY",
    "anthropic": "ANTHROPIC_API_KEY",
    "alphavantage": "ALPHAVANTAGE_API_KEY",
    "unusual_whales": "UNUSUAL_WHALES_API_KEY",
}


class ConfigError(Exception):
    """A problem the user can fix in config.yaml or on the command line."""


DEFAULT_AI_MODEL = "claude-opus-5-5"


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class VendorOrder(_Strict):
    us: list[str] = []
    sgx: list[str] = []


class Toggle(_Strict):
    enabled: bool = False


class PaidVendors(_Strict):
    alphavantage: Toggle = Toggle()
    unusual_whales: Toggle = Toggle()


class Providers(_Strict):
    history: VendorOrder
    quote: VendorOrder
    intraday: VendorOrder
    options: VendorOrder
    news: VendorOrder
    earnings: VendorOrder
    fundamentals: VendorOrder
    paid: PaidVendors = PaidVendors()


class PerKindSeconds(_Strict):
    quote: int = Field(ge=0)
    history: int = Field(ge=0)
    intraday: int = Field(ge=0)
    options: int = Field(ge=0)
    news: int = Field(ge=0)
    earnings: int = Field(ge=0)
    fundamentals: int = Field(ge=0)


class RateLimit(_Strict):
    per_second: int | None = Field(None, gt=0)
    per_minute: int | None = Field(None, gt=0)
    per_day: int | None = Field(None, gt=0)

    def windows(self) -> list[tuple[int, int]]:
        """(window in seconds, calls allowed) pairs."""
        pairs = ((1, self.per_second), (60, self.per_minute), (86400, self.per_day))
        return [(seconds, limit) for seconds, limit in pairs if limit]


class Backoff(_Strict):
    base_seconds: float = Field(2, gt=0)
    max_seconds: float = Field(120, gt=0)
    max_retries: int = Field(4, ge=0)
    cooldown_seconds: float = Field(120, ge=0)


class UnusualConfig(_Strict):
    min_volume: int = Field(500, ge=1)
    min_premium_usd: float = Field(250_000, ge=0)
    min_premium_usd_index: float = Field(1_000_000, ge=0)


class OptionsConfig(_Strict):
    max_days_to_expiry: int = Field(60, gt=0)
    iv_history_min_days: int = Field(30, ge=2)
    min_contract_volume: int = Field(1000, ge=0)
    interest_rate: float = Field(0.04, ge=0, le=0.25)
    index_etfs: list[str] = ["SPY"]
    unusual: UnusualConfig = UnusualConfig()


class Weights(_Strict):
    technical: float = Field(1, ge=0)
    volume_pressure: float = Field(1, ge=0)
    options: float = Field(1, ge=0)
    news: float = Field(1, ge=0)

    @model_validator(mode="after")
    def _something_counts(self) -> Weights:
        if not any(self.model_dump().values()):
            raise ValueError("at least one weight must be above 0")
        return self

    def of(self, factor: str) -> float:
        return getattr(self, factor)


class Buckets(_Strict):
    strong_min: float = Field(8.0, ge=1, le=10)
    weak_max: float = Field(3.0, ge=1, le=10)


class RiskConfig(_Strict):
    mode: Literal["confidence_only", "weighted"] = "confidence_only"
    weight_if_weighted: float = Field(1, ge=0)


class ScoringConfig(_Strict):
    weights: Weights = Weights()
    missing_factor_score: float = Field(5, ge=1, le=10)
    buckets: Buckets = Buckets()
    risk: RiskConfig = RiskConfig()


class NewsConfig(_Strict):
    lookback_days: int = Field(7, gt=0)
    half_life_days: float = Field(3, gt=0)
    min_articles: int = Field(3, ge=1)
    aliases: dict[str, list[str]] = {}


class AiConfig(_Strict):
    enabled: Literal["auto", "off"] = "auto"  # auto = on only when a key is set
    max_news_adjustment: float = Field(1.0, ge=0, le=1)
    max_headlines: int = Field(25, ge=1)
    reuse_hours: float = Field(12, ge=0)

    @field_validator("enabled", mode="before")
    @classmethod
    def _yaml_off(cls, value: object) -> object:
        return "off" if value is False else value  # YAML reads a bare off as false


class ValuationConfig(_Strict):
    equity_premium: float = Field(0.05, gt=0, le=0.15)
    terminal_growth: float = Field(0.03, ge=0, le=0.035)
    max_growth: float = Field(0.25, ge=0, le=0.6)


class EconomyConfig(_Strict):
    refresh_hours: float = Field(3, ge=2)  # BLS allows 25 requests a day
    calendar_refresh_hours: float = Field(24, ge=1)
    news_refresh_minutes: float = Field(10, ge=5)
    stale_limit_days: float = Field(45, gt=0)


class ReportCardConfig(_Strict):
    backfill_years: int = Field(10, ge=1, le=30)


class Config(_Strict):
    watchlist: list[str] = Field(min_length=1)
    timezone: str = "Asia/Singapore"
    horizon_weeks: tuple[int, int] = (2, 8)
    database: Path = Path("data/luck-or-skill.db")
    providers: Providers
    cache_ttl_seconds: PerKindSeconds
    stale_limit_seconds: PerKindSeconds
    rate_limits: dict[str, RateLimit]
    backoff: Backoff = Backoff()
    scoring: ScoringConfig = ScoringConfig()
    options: OptionsConfig = OptionsConfig()
    news: NewsConfig = NewsConfig()
    ai: AiConfig = AiConfig()
    valuation: ValuationConfig = ValuationConfig()
    economy: EconomyConfig = EconomyConfig()
    report_card: ReportCardConfig = ReportCardConfig()

    @field_validator("watchlist")
    @classmethod
    def _symbols(cls, value: list[str]) -> list[str]:
        return list(dict.fromkeys(normalise_symbol(v) for v in value))

    @field_validator("timezone")
    @classmethod
    def _timezone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError, OSError):
            raise ValueError(f"unknown timezone {value!r}") from None
        return value


class Settings:
    """Config plus secrets. Secrets stay out of repr() so they can't be logged by accident."""

    def __init__(
        self,
        config: Config,
        root: Path,
        secrets: dict[str, str],
        ai_model: str = DEFAULT_AI_MODEL,
    ):
        self.config = config
        self.ai_model = ai_model
        self.root = root
        self._secrets = secrets

    def __repr__(self) -> str:
        return f"Settings(root={str(self.root)!r}, keys_set={self.keys_set()})"

    def key(self, vendor: str) -> str | None:
        return self._secrets.get(KEY_NAMES[vendor])

    def keys_set(self) -> list[str]:
        return sorted(self._secrets)

    @property
    def zone(self) -> ZoneInfo:
        return ZoneInfo(self.config.timezone)

    @property
    def database(self) -> Path:
        path = self.config.database
        return path if path.is_absolute() else self.root / path


def normalise_symbol(raw: str) -> str:
    """Upper-case a ticker and turn share classes such as BRK.B into Yahoo's BRK-B."""
    symbol = str(raw).strip().upper()
    if re.fullmatch(r"[A-Z0-9]{1,5}\.SI", symbol):
        return symbol
    if re.fullmatch(r"[A-Z]{1,5}[.-][ABCK]", symbol):
        return symbol.replace(".", "-")
    if re.fullmatch(r"[A-Z]{1,5}", symbol):
        return symbol
    raise ValueError(
        f"{raw!r} is not a supported ticker. Use US tickers (NVDA) or SGX ones (D05.SI)."
    )


def market_of(symbol: str) -> Market:
    return "sgx" if symbol.endswith(".SI") else "us"


def find_root(start: Path | None = None) -> Path:
    """The nearest folder at or above `start` with a config.yaml, else this project's folder."""
    here = (start or Path.cwd()).resolve()
    for folder in (here, *here.parents):
        if (folder / "config.yaml").is_file() and (folder / "SCORING.md").is_file():
            return folder
    return Path(__file__).resolve().parents[2]


def load_settings(root: Path | None = None) -> Settings:
    root = root or find_root()
    path = root / "config.yaml"
    try:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        config = Config.model_validate(raw)
    except FileNotFoundError:
        raise ConfigError(f"config.yaml not found in {root}") from None
    except yaml.YAMLError as error:
        raise ConfigError(f"config.yaml is not valid YAML: {error}") from None
    except ValidationError as error:
        lines = [f"  {'.'.join(map(str, e['loc']))}: {e['msg']}" for e in error.errors()]
        raise ConfigError("config.yaml has problems:\n" + "\n".join(lines)) from None

    # Only .env is read. A key set elsewhere on this computer must never be used by surprise.
    values = dict(dotenv_values(root / ".env"))
    secrets = {}
    for name in KEY_NAMES.values():
        value = (values.get(name) or "").strip()
        if value:
            secrets[name] = value
    model = (values.get("ANTHROPIC_MODEL") or "").strip() or DEFAULT_AI_MODEL
    return Settings(config, root, secrets, model)
