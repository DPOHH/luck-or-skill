"""Building blocks of a score. The rules themselves are explained in SCORING.md."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field

NEUTRAL_SCORE = 5.0


def to_score(x: float) -> float:
    """Turn a signal from -1 to +1 into a score from 1 to 10, with 0 landing on 5."""
    x = min(max(x, -1.0), 1.0)
    return 5 + 5 * x if x >= 0 else 5 + 4 * x


@dataclass(frozen=True)
class Flip:
    """The nearest change in a reading that would move the score."""

    distance: float  # comparable between checks: 1 is roughly one typical step
    text: str


@dataclass(frozen=True)
class Signal:
    name: str
    value: float | None  # -1 to +1; None when it couldn't be worked out
    reading: str
    weight: float = 1.0
    flip: Flip | None = None
    notable: bool = True  # False keeps a reading in the score but out of the explanations


@dataclass(frozen=True)
class Factor:
    key: str
    title: str
    score: float
    signals: list[Signal] = field(default_factory=list)
    missing: str | None = None  # why there is no score; None when there is one
    adjustment: float = 0.0  # added by the AI layer, News only; already part of `score`

    @property
    def contributions(self) -> list[tuple[float, Signal]]:
        """Each signal's share of the factor's average, biggest first."""
        known = [s for s in self.signals if s.value is not None]
        total = sum(s.weight for s in known)
        shares = [(s.value * s.weight / total, s) for s in known] if total else []
        return sorted(shares, key=lambda pair: abs(pair[0]), reverse=True)

    @property
    def drivers(self) -> list[str]:
        """The two or three readings that moved the score most."""
        return [s.reading for share, s in self.contributions if share and s.notable][:3]


def build_factor(
    key: str, title: str, signals: list[Signal], minimum: int, missing_score: float
) -> Factor:
    known = [s for s in signals if s.value is not None]
    if len(known) < minimum:
        reason = f"only {len(known)} of the {minimum} checks it needs are available"
        return Factor(key, title, missing_score, signals, missing=reason)
    x = sum(s.value * s.weight for s in known) / sum(s.weight for s in known)
    return Factor(key, title, to_score(x), signals)


@dataclass(frozen=True)
class Edge:
    at: float
    equal_goes_up: bool  # which side a value exactly on the edge belongs to


@dataclass(frozen=True)
class Bands:
    """Ranges of a reading and the signal each one gives, lowest range first."""

    signals: tuple[float, ...]
    edges: tuple[Edge, ...]
    step: float  # a typical move in this reading, to compare distances between checks

    def index(self, value: float) -> int:
        return sum(value > e.at or (e.equal_goes_up and value == e.at) for e in self.edges)

    def signal(self, value: float) -> float:
        return self.signals[self.index(value)]

    def flip(self, name: str, value: float, show: Callable[[float], str]) -> Flip | None:
        here = self.index(value)
        options = []
        for i, word in ((here - 1, "below"), (here + 1, "above")):
            if 0 <= i < len(self.signals) and self.signals[i] != self.signals[here]:
                edge = self.edges[min(i, here)].at
                effect = "lift" if self.signals[i] > self.signals[here] else "lower"
                text = f"{name} is {show(value)}; {word} {show(edge)} would {effect} the score"
                options.append(Flip(abs(value - edge) / self.step, text))
        return min(options, key=lambda f: f.distance, default=None)


def banded(
    name: str,
    value: float | None,
    bands: Bands,
    show: Callable[[float], str],
    meaning: tuple[str, str],
) -> Signal:
    """A signal read straight from bands. `meaning` explains a (positive, negative) one."""
    if value is None:
        return Signal(name, None, f"{name}: not available")
    signal = bands.signal(value)
    reading = f"{name} {show(value)}"
    if signal:
        reading += f": {meaning[0] if signal > 0 else meaning[1]}"
    return Signal(name, signal, reading, flip=bands.flip(name, value, show))
