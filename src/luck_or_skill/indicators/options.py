"""Options maths: put/call ratios, implied volatility, skew, max pain and unusual contracts.

Yahoo's own implied volatility is meaningless outside US market hours, so it is never used.
We work it out from option prices with the Black-76 formula. Only out-of-the-money options are
used, where the right to exercise early is worth little.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from itertools import pairwise
from zoneinfo import ZoneInfo

from luck_or_skill.models import Contract, OptionChain

NEW_YORK = ZoneInfo("America/New_York")
RECENT_TRADE = timedelta(minutes=60)
MAX_SPREAD = 0.5  # bid-ask gap as a share of the midpoint
MIN_PRICE = 0.05
VOL_RANGE = (0.01, 5.0)
TARGET_DAYS = 30
MIN_DAYS = 7  # shorter expiries swing too wildly for a 30-day estimate


@dataclass(frozen=True)
class Unusual:
    contract: Contract
    premium: float


@dataclass(frozen=True)
class SmilePoint:
    strike: float
    vol: float
    delta: float


@dataclass(frozen=True)
class Smile:
    """Implied volatility by strike for one expiry: puts below the forward price, calls above."""

    expiry: date
    years: float
    forward: float
    puts: list[SmilePoint]  # nearest the forward first
    calls: list[SmilePoint]

    def at_the_money(self) -> float | None:
        if not (self.puts and self.calls):
            return None
        put, call = self.puts[0], self.calls[0]
        if min(put.strike / self.forward, self.forward / call.strike) < 0.9:
            return None  # the nearest strikes are too far away to describe the middle
        return _between(self.forward, (put.strike, put.vol), (call.strike, call.vol))

    def at_delta(self, side: str, delta: float) -> float | None:
        points = self.puts if side == "put" else self.calls
        for near, far in pairwise(points):
            a, b = abs(near.delta), abs(far.delta)
            if min(a, b) <= delta <= max(a, b):
                return _between(delta, (a, near.vol), (b, far.vol))
        return None


@dataclass(frozen=True)
class OptionMetrics:
    session: date
    traded: float  # contracts traded in the latest session
    put_call_volume: float | None
    put_call_interest: float | None
    iv_30: float | None
    skew: float | None
    skew_expiry: date | None
    max_pain: float | None
    max_pain_expiry: date | None
    unusual: list[Unusual] = field(default_factory=list)
    unusual_balance: float | None = None  # -1 all puts, +1 all calls, by premium


def option_metrics(
    chain: OptionChain, spot: float, rate: float, min_volume: int, min_premium: float
) -> OptionMetrics:
    session = chain.as_of.astimezone(NEW_YORK).date()
    # Yahoo keeps showing a contract's last volume for days, so count only this session's trades.
    traded = [c for c in chain.contracts if c.volume and _traded_on(c, session)]
    smiles = [s for s in _smiles(chain, spot, rate) if s.years * 365 >= MIN_DAYS]
    skew, skew_expiry = _skew(smiles)
    pain, pain_expiry = _max_pain(chain, session)
    unusual = _unusual(chain, traded, min_volume, min_premium)
    calls = sum(u.premium for u in unusual if u.contract.side == "call")
    total = sum(u.premium for u in unusual)
    return OptionMetrics(
        session=session,
        traded=sum(c.volume for c in traded),
        put_call_volume=_put_call(traded, "volume"),
        put_call_interest=_put_call(chain.contracts, "open_interest"),
        iv_30=_iv_30(smiles),
        skew=skew,
        skew_expiry=skew_expiry,
        max_pain=pain,
        max_pain_expiry=pain_expiry,
        unusual=unusual,
        unusual_balance=(2 * calls - total) / total if total else 0.0,
    )


# Black-76 ---------------------------------------------------------------------


def option_price(
    side: str, forward: float, strike: float, years: float, rate: float, vol: float
) -> float:
    spread = vol * math.sqrt(years)
    d1 = math.log(forward / strike) / spread + spread / 2
    d2 = d1 - spread
    sign = 1 if side == "call" else -1
    value = sign * (forward * _normal(sign * d1) - strike * _normal(sign * d2))
    return math.exp(-rate * years) * value


def implied_vol(
    side: str, price: float, forward: float, strike: float, years: float, rate: float
) -> float | None:
    """The volatility that explains the price, or None when no sensible one does."""
    low, high = VOL_RANGE
    if years <= 0 or not (
        option_price(side, forward, strike, years, rate, low)
        < price
        < option_price(side, forward, strike, years, rate, high)
    ):
        return None
    for _ in range(50):
        middle = (low + high) / 2
        if option_price(side, forward, strike, years, rate, middle) < price:
            low = middle
        else:
            high = middle
    return (low + high) / 2


def delta(side: str, forward: float, strike: float, years: float, vol: float) -> float:
    spread = vol * math.sqrt(years)
    d1 = math.log(forward / strike) / spread + spread / 2
    return _normal(d1) if side == "call" else _normal(d1) - 1


# Pieces -----------------------------------------------------------------------


def usable_price(contract: Contract, chain: OptionChain) -> float | None:
    """The bid-ask midpoint in market hours, else a trade from the session's last hour."""
    if chain.quotes_live:
        bid, ask = contract.bid or 0, contract.ask or 0
        middle = (bid + ask) / 2
        fair = bid > 0 and ask >= bid and (ask - bid) / middle <= MAX_SPREAD
        return middle if fair and middle >= MIN_PRICE else None
    recent = contract.last_trade and contract.last_trade >= chain.as_of - RECENT_TRADE
    price = contract.last_price or 0
    return price if recent and price >= MIN_PRICE else None


def _smiles(chain: OptionChain, spot: float, rate: float) -> list[Smile]:
    prices: dict[date, dict[tuple[str, float], float]] = defaultdict(dict)
    for c in chain.contracts:
        if price := usable_price(c, chain):
            prices[c.expiry][c.side, c.strike] = price

    smiles = []
    for expiry, quotes in sorted(prices.items()):
        years = _years(chain.as_of, expiry)
        if years <= 0:
            continue
        forward = _forward(quotes, spot, years, rate)
        sides: dict[str, list[SmilePoint]] = {"put": [], "call": []}
        for (side, strike), price in quotes.items():
            if (strike <= forward) != (side == "put"):
                continue
            vol = implied_vol(side, price, forward, strike, years, rate)
            if vol:
                point = SmilePoint(strike, vol, delta(side, forward, strike, years, vol))
                sides[side].append(point)
        for points in sides.values():
            points.sort(key=lambda p: abs(p.strike - forward))
        smiles.append(Smile(expiry, years, forward, sides["put"], sides["call"]))
    return smiles


def _forward(quotes: dict, spot: float, years: float, rate: float) -> float:
    """The price the options market expects at expiry, from matching calls and puts.

    This takes care of dividends without needing a forecast of them.
    """
    grow = math.exp(rate * years)
    strikes = [k for side, k in quotes if side == "call" and ("put", k) in quotes]
    nearest = sorted(strikes, key=lambda k: abs(k - spot))[:5]
    implied = sorted(k + (quotes["call", k] - quotes["put", k]) * grow for k in nearest)
    if implied and abs((middle := implied[len(implied) // 2]) / spot - 1) < 0.03:
        return middle
    return spot * grow


def _iv_30(smiles: list[Smile]) -> float | None:
    """At-the-money volatility at exactly 30 days, so readings on different days compare fairly."""
    known = [(s.years, vol) for s in smiles if (vol := s.at_the_money())]
    target = TARGET_DAYS / 365
    before = [p for p in known if p[0] <= target]
    after = [p for p in known if p[0] > target]
    if before and after:
        (t1, v1), (t2, v2) = before[-1], after[0]
        return math.sqrt(_between(target, (t1, v1**2 * t1), (t2, v2**2 * t2)) / target)
    return min(known, key=lambda p: abs(p[0] - target))[1] if known else None


def _skew(smiles: list[Smile]) -> tuple[float | None, date | None]:
    for smile in sorted(smiles, key=lambda s: abs(s.years * 365 - TARGET_DAYS)):
        middle = smile.at_the_money()
        put, call = smile.at_delta("put", 0.25), smile.at_delta("call", 0.25)
        if middle and put and call:
            return (put - call) / middle, smile.expiry
    return None, None


def _max_pain(chain: OptionChain, session: date) -> tuple[float | None, date | None]:
    """The price at which the nearest expiry's options would pay out least."""
    for expiry in chain.expiries:
        if expiry <= session:
            continue
        held = [c for c in chain.contracts if c.expiry == expiry and c.open_interest]
        if not held:
            continue

        def payout(price: float, held: list[Contract] = held) -> float:
            return sum(
                c.open_interest * max(price - c.strike if c.side == "call" else c.strike - price, 0)
                for c in held
            )

        return min(sorted({c.strike for c in held}), key=payout), expiry
    return None, None


def _unusual(
    chain: OptionChain, traded: list[Contract], min_volume: int, min_premium: float
) -> list[Unusual]:
    found = []
    for c in traded:
        if c.open_interest is None or c.volume <= c.open_interest or c.volume < min_volume:
            continue
        live = chain.quotes_live and c.bid and c.ask
        price = (c.bid + c.ask) / 2 if live else c.last_price
        premium = (price or 0) * c.volume * 100
        if premium >= min_premium:
            found.append(Unusual(c, premium))
    return sorted(found, key=lambda u: u.premium, reverse=True)


def _put_call(contracts: list[Contract], attribute: str) -> float | None:
    puts, calls = (
        sum(getattr(c, attribute) or 0 for c in contracts if c.side == side)
        for side in ("put", "call")
    )
    return puts / calls if calls else None


def _traded_on(contract: Contract, session: date) -> bool:
    trade = contract.last_trade
    return trade is not None and trade.astimezone(NEW_YORK).date() == session


def _years(moment: datetime, expiry: date) -> float:
    end = datetime.combine(expiry, time(16), NEW_YORK)
    return (end - moment).total_seconds() / (365 * 86400)


def _between(x: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    """Straight-line reading between two points."""
    return a[1] if a[0] == b[0] else a[1] + (b[1] - a[1]) * (x - a[0]) / (b[0] - a[0])


def _normal(x: float) -> float:
    return (1 + math.erf(x / math.sqrt(2))) / 2
