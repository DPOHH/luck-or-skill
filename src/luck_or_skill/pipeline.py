"""Fetch, calculate and score one ticker. The CLI and the dashboard both use this."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from datetime import date, datetime
from zoneinfo import ZoneInfo

import pandas as pd

from luck_or_skill.ai.debate import AiUnavailable, Debate, Debater
from luck_or_skill.ai.facts import fact_sheet, headline_lines
from luck_or_skill.config import Settings
from luck_or_skill.data.cache import Database
from luck_or_skill.data.market import MarketData
from luck_or_skill.indicators import risk as risk_maths
from luck_or_skill.indicators.options import OptionMetrics, option_metrics
from luck_or_skill.indicators.price import PricePosition, price_position
from luck_or_skill.indicators.trend import Trend, trend
from luck_or_skill.indicators.volume import VolumeMetrics, volume_metrics, vwap
from luck_or_skill.models import (
    Bars,
    Earnings,
    Missing,
    NewsFeed,
    OptionChain,
    Quote,
    utcnow,
)
from luck_or_skill.news.score import Article, names_for, news_factor, rate_articles, whats_happening
from luck_or_skill.news.sentiment import FinBert, SentimentUnavailable
from luck_or_skill.outlook import Outlook, build_outlook
from luck_or_skill.scoring import factors as rules
from luck_or_skill.scoring.model import Factor
from luck_or_skill.scoring.overall import Overall, cases, combine, what_would_change
from luck_or_skill.scoring.risk import Risk, assess_risk
from luck_or_skill.storage.iv_history import IvHistory, IvRank
from luck_or_skill.storage.scores import DailyScore, ScoreHistory

BENCHMARK = "SPY"
# Longer than any normal market holiday. After this, old prices no longer describe a setup.
HALTED_AFTER_DAYS = 5


@dataclass
class RawData:
    symbol: str
    quote: Quote | Missing
    history: Bars | Missing
    intraday: Bars | Missing
    options: OptionChain | Missing
    news: NewsFeed | Missing
    earnings: Earnings | Missing


@dataclass
class Analysis:
    raw: RawData
    price: float | None
    position: PricePosition | None
    trend: Trend | None
    volume: VolumeMetrics | None
    vwap: float | None
    options: OptionMetrics | None
    iv_rank: IvRank | None
    risk: Risk
    beta: float | None  # against SPY, over two years
    earnings_days: int | None
    halted_days: int | None  # set only when trading seems to have stopped
    scored_on: datetime | None  # the last completed daily bar
    factors: list[Factor]
    overall: Overall
    rules_overall: Overall  # before any AI adjustment
    previous: tuple[date, float] | None  # the last saved score from an earlier session
    articles: list[Article]
    news_summary: list[str]
    debate: Debate | None
    ai_note: str | None  # why there is no AI text
    bull: list[str]
    bear: list[str]
    would_change: list[str]
    outlook: Outlook | None  # None without prices, or when trading has stopped

    @property
    def symbol(self) -> str:
        return self.raw.symbol


class Analyst:
    def __init__(
        self,
        settings: Settings,
        market: MarketData | None = None,
        database: Database | None = None,
        now: Callable[[], datetime] = utcnow,
        sentiment: Callable[[list[str]], list[float]] | None = None,
        debater: Debater | None = None,
    ):
        self._settings = settings
        self._config = settings.config
        database = database or Database(settings.database)
        self._market = market or MarketData(settings, database)
        self._iv = IvHistory(database)
        self._scores = ScoreHistory(database, self._config)
        self._sentiment = sentiment or FinBert(database, settings.database.parent / "models")
        self._debater = debater or Debater(settings, database, now=now)
        self._now = now

    def analyse(self, symbol: str) -> Analysis:
        kinds = ("quote", "history", "intraday", "options", "news", "earnings")
        raw = RawData(symbol, **{kind: self._market.get(kind, symbol) for kind in kinds})
        missing_score = self._config.scoring.missing_factor_score
        history = raw.history if isinstance(raw.history, Bars) else None
        frame = history.df(completed_only=True) if history else pd.DataFrame()
        has_bars = len(frame) > 0

        halted = (self._now() - history.as_of).days if history else 0
        halted_days = halted if halted > HALTED_AFTER_DAYS else None
        stopped = f"no trading for {halted_days} days" if halted_days else None

        technicals = trend(frame) if has_bars else None
        volumes = volume_metrics(frame) if has_bars else None
        option_stats, option_reason = self._options(raw, stopped)
        news, articles = self._news(raw, history)
        factors = [
            rules.technical(technicals, missing_score),
            rules.volume_pressure(volumes, missing_score),
            rules.options(
                option_stats,
                symbol in self._config.options.index_etfs,
                self._config.options.min_contract_volume,
                missing_score,
                option_reason,
            ),
            news,
        ]
        if not history:
            no_bars = f"no price history ({raw.history.reason})"
            factors[:2] = [_blank(f, missing_score, no_bars) for f in factors[:2]]
        elif stopped:
            factors[:2] = [_blank(f, missing_score, stopped) for f in factors[:2]]

        earnings_days = self._earnings_days(raw.earnings, history)
        beta = self._beta(symbol, frame) if has_bars else None
        risk = assess_risk(
            risk_maths.atr_pct(frame) if has_bars else None,
            beta,
            risk_maths.max_drawdown_pct(frame) if has_bars else None,
            earnings_days,
            no_earnings=isinstance(raw.earnings, Earnings) and raw.earnings.not_applicable,
        )
        bull, bear = cases(factors, self._config.scoring)
        would_change = what_would_change(factors)
        position = price_position(history) if history else None
        rules_overall = combine(factors, risk, earnings_days, self._config.scoring)

        debate, ai_note = None, None
        try:
            debate = self._debate(
                raw,
                history,
                rules_overall,
                factors,
                risk,
                position,
                technicals,
                option_stats,
                earnings_days,
                would_change,
                articles,
                frame,
            )
        except AiUnavailable as error:
            ai_note = str(error)
        if debate:
            factors = [_adjusted(f, debate.adjustment) for f in factors]
        price = raw.quote.price if isinstance(raw.quote, Quote) else None
        if price is None and history:
            price = history.bars[-1].close
        outlook = None
        if has_bars and not stopped:
            outlook = build_outlook(
                symbol,
                price,
                frame,
                option_stats.iv_30 if option_stats else None,
                beta,
                self._now().date(),
                self._market,
                self._settings,
            )
        overall = combine(factors, risk, earnings_days, self._config.scoring)
        previous = None
        if has_bars:
            session = frame.index[-1].date()
            previous = self._scores.before(symbol, session)
            if not stopped:
                self._save(symbol, session, overall, rules_overall, factors, risk)
        return Analysis(
            raw=raw,
            price=price,
            position=position,
            trend=technicals,
            volume=volumes,
            vwap=vwap(raw.intraday.df()) if isinstance(raw.intraday, Bars) else None,
            options=option_stats,
            iv_rank=self._iv_rank(raw.options, option_stats),
            risk=risk,
            beta=beta,
            earnings_days=earnings_days,
            halted_days=halted_days,
            scored_on=frame.index[-1].to_pydatetime() if has_bars else None,
            factors=factors,
            overall=overall,
            rules_overall=rules_overall,
            previous=previous,
            articles=articles,
            news_summary=whats_happening(articles),
            debate=debate,
            ai_note=ai_note,
            bull=bull,
            bear=bear,
            would_change=would_change,
            outlook=outlook,
        )

    def _save(
        self,
        symbol: str,
        session: date,
        overall: Overall,
        rules_overall: Overall,
        factors: list[Factor],
        risk: Risk,
    ) -> None:
        self._scores.save(
            DailyScore(
                symbol=symbol,
                session=session,
                as_of=self._now(),
                overall=overall.score,
                rules_overall=rules_overall.score,
                risk=risk.score,
                confidence=overall.confidence,
                missing=",".join(f.key for f in factors if f.missing),
                **{f.key: f.score for f in factors},
            )
        )

    def _news(self, raw: RawData, history: Bars | None) -> tuple[Factor, list[Article]]:
        missing_score = self._config.scoring.missing_factor_score
        if isinstance(raw.news, Missing):
            return Factor("news", "News", missing_score, missing=raw.news.reason), []
        aliases = self._config.news.aliases.get(raw.symbol, [])
        names = names_for(raw.symbol, history.name if history else None, aliases)
        try:
            articles = rate_articles(
                raw.news, names, self._sentiment, self._now(), self._config.news
            )
        except SentimentUnavailable as error:
            return Factor("news", "News", missing_score, missing=str(error)), []
        return news_factor(articles, self._config.news, missing_score), articles

    def _debate(
        self,
        raw,
        history,
        overall,
        factors,
        risk,
        position,
        technicals,
        option_stats,
        earnings_days,
        would_change,
        articles,
        frame,
    ) -> Debate:
        if frame.empty:
            raise AiUnavailable("no price history to discuss")
        facts = fact_sheet(
            (history.name if history else None) or raw.symbol,
            overall,
            factors,
            risk,
            float(frame["close"].iloc[-1]),
            position,
            technicals,
            option_stats,
            earnings_days,
            would_change,
        )
        headlines = headline_lines(articles[: self._config.ai.max_headlines])
        return self._debater.run(raw.symbol, frame.index[-1].date(), facts, headlines)

    def _options(self, raw: RawData, stopped: str | None) -> tuple[OptionMetrics | None, str]:
        chain, config = raw.options, self._config.options
        if isinstance(chain, Missing):
            return None, chain.reason
        if stopped:
            return None, stopped
        spot = chain.underlying_price
        if not spot:
            return None, "the options data came without a share price"
        is_index = raw.symbol in config.index_etfs
        premium = (
            config.unusual.min_premium_usd_index if is_index else config.unusual.min_premium_usd
        )
        return (
            option_metrics(chain, spot, config.interest_rate, config.unusual.min_volume, premium),
            "",
        )

    def _iv_rank(self, chain: OptionChain | Missing, stats: OptionMetrics | None) -> IvRank | None:
        if stats is None or stats.iv_30 is None or isinstance(chain, Missing):
            return None
        self._iv.save(chain.symbol, stats.session, stats.iv_30, chain.as_of)
        needed = self._config.options.iv_history_min_days
        return self._iv.rank(chain.symbol, stats.session, stats.iv_30, needed)

    def _beta(self, symbol: str, frame: pd.DataFrame) -> float | None:
        benchmark = self._market.history(BENCHMARK)
        if isinstance(benchmark, Missing):
            return None
        return risk_maths.beta(frame, benchmark.df(completed_only=True))

    def _earnings_days(self, earnings: Earnings | Missing, history: Bars | None) -> int | None:
        if isinstance(earnings, Missing) or earnings.next_date is None:
            return None
        zone = ZoneInfo(history.timezone) if history else None
        days = risk_maths.days_until(earnings.next_date, self._now().astimezone(zone).date())
        return days if days >= 0 else None  # a saved date that has since passed


def _adjusted(factor: Factor, change: float) -> Factor:
    """The AI may move the News score only, and never when there is no news."""
    if factor.key != "news" or factor.missing or not change:
        return factor
    score = min(max(factor.score + change, 1.0), 10.0)
    return replace(factor, score=score, adjustment=score - factor.score)


def _blank(factor: Factor, missing_score: float, reason: str) -> Factor:
    return Factor(factor.key, factor.title, missing_score, missing=reason)
