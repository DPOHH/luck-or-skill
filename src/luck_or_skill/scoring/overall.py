"""Combines the factors into one score, a confidence label and plain-language explanations."""

from __future__ import annotations

from dataclasses import dataclass

from luck_or_skill.config import Buckets, ScoringConfig
from luck_or_skill.scoring.model import Factor
from luck_or_skill.scoring.risk import EARNINGS_SOON, Risk

STRONG, WEAK = "Strong setup", "Weak setup"
POSITIVE, MIXED, NEGATIVE = "Leaning positive", "Mixed", "Leaning negative"
LABELS = (STRONG, POSITIVE, MIXED, NEGATIVE, WEAK)
# These only name the middle of the scale. They are kept out of config.yaml because a change there
# starts a new set of saved scores, and the scores themselves are the same.
LEAN_UP, LEAN_DOWN = 6.0, 4.0
LEVELS = ("Low", "Medium", "High")
BULLETS = 3


@dataclass(frozen=True)
class Overall:
    score: float  # one decimal, the same number the label is based on
    label: str
    confidence: str
    confidence_reasons: list[str]
    missing: list[str]


def combine(
    factors: list[Factor], risk: Risk, earnings_days: int | None, config: ScoringConfig
) -> Overall:
    weighted = [(f.score, config.weights.of(f.key)) for f in factors]
    if config.risk.mode == "weighted":
        score = risk.score if risk.score is not None else config.missing_factor_score
        weighted.append((score, config.risk.weight_if_weighted))
    total = sum(w for _, w in weighted)
    score = round(sum(s * w for s, w in weighted) / total, 1)
    missing = [f.title for f in factors if f.missing]
    confidence, reasons = _confidence(risk, missing, earnings_days)
    return Overall(score, label(score, config.buckets), confidence, reasons, missing)


def label(score: float, buckets: Buckets) -> str:
    if score >= buckets.strong_min:
        return STRONG
    if score <= buckets.weak_max:
        return WEAK
    return POSITIVE if score >= LEAN_UP else NEGATIVE if score <= LEAN_DOWN else MIXED


def _confidence(risk: Risk, missing: list[str], earnings_days: int | None) -> tuple[str, list[str]]:
    """Starts from the risk level; each limit can only lower it."""
    ceiling = {"Low": "High", "Medium": "Medium", "High": "Low", "Unknown": "Low"}[risk.level]
    limits = [(ceiling, f"{risk.level.lower()} risk")]
    if len(missing) == 1:
        limits.append(("Medium", f"{missing[0]} is missing"))
    elif missing:
        limits.append(("Low", f"{' and '.join(missing)} are missing"))
    if earnings_days is not None and earnings_days <= EARNINGS_SOON:
        limits.append(("Low", f"earnings in {earnings_days} days"))
    lowest = min((level for level, _ in limits), key=LEVELS.index)
    return lowest, [reason for level, reason in limits if level == lowest]


def cases(factors: list[Factor], config: ScoringConfig) -> tuple[list[str], list[str]]:
    """(bull case, bear case): the strongest signals either way, up to three each."""
    ranked = [
        (share * config.weights.of(f.key), signal.reading)
        for f in factors
        if not f.missing
        for share, signal in f.contributions
        if signal.notable
    ]
    ranked.sort(key=lambda pair: abs(pair[0]), reverse=True)
    bull = [text for effect, text in ranked if effect > 0][:BULLETS]
    bear = [text for effect, text in ranked if effect < 0][:BULLETS]
    return bull, bear


def what_would_change(factors: list[Factor]) -> list[str]:
    """The readings closest to their next threshold."""
    flips = [s.flip for f in factors if not f.missing for s in f.signals if s.flip]
    return [f.text for f in sorted(flips, key=lambda f: f.distance)[:BULLETS]]
