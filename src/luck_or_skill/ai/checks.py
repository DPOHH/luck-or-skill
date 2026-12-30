"""Checks every AI reply against the facts it was given. Code decides, not the AI."""

from __future__ import annotations

import re

_NUMBER = re.compile(
    r"(?<![\w.])(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"\s?(%|percent\b|thousand\b|million\b|billion\b|trillion\b|[KMBT]\b)?",
    re.IGNORECASE,
)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "billion": 1e9}
_SCALE |= {"t": 1e12, "trillion": 1e12}
_NUMBER_WORDS = re.compile(
    r"\b(two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|dozens?|twice"
    r"|doubl(?:e|ed|ing)|tripl(?:e|ed|ing)|halv(?:e|ed|ing))\b",
    re.IGNORECASE,
)
_ADVICE = re.compile(
    r"\b(?:buy|sell)\b(?!-)|\brecommend\w*|\bgo (?:long|short)\b|\btake profits?\b|\bstop-loss\b"
    r"|\b(?:you|investors?|traders?|holders?) (?:should|must|need to|ought to|could consider)\b"
    r"|\bshould (?:be )?(?:bought|sold|avoid\w*|hold|held|exit\w*|enter\w*|trim\w*|add\w*"
    r"|consider\w*|wait\w*)\b|\btime to (?:get in|get out|enter|exit|add|trim)\b",
    re.IGNORECASE,
)


def numbers(text: str) -> set[tuple[float, bool]]:
    """Each number as (size, is a percentage). Signs are dropped: "-3%" is "3% below"."""
    found = set()
    for digits, unit in _NUMBER.findall(text):
        unit = unit.lower()
        value = float(digits.replace(",", "")) * _SCALE.get(unit, 1)
        found.add((round(value, 6), unit in ("%", "percent")))
    return found


def problems(texts: list[str], facts: str) -> list[str]:
    """Everything wrong with the AI's wording, in words it can act on."""
    known, found = numbers(facts), []
    for text in texts:
        for value, percent in sorted(numbers(text) - known):
            shown = f"{value:g}{'%' if percent else ''}"
            found.append(f"The number {shown} is not in the data. Copy figures exactly.")
        if word := _NUMBER_WORDS.search(text):
            found.append(f"Write quantities as digits from the data, not as {word[0]!r}.")
        if phrase := _ADVICE.search(text):
            found.append(f"Remove {phrase[0]!r}: describe the setup and never suggest an action.")
    return list(dict.fromkeys(found))


def bad_citations(cited: list[int], available: int) -> list[str]:
    wrong = sorted({n for n in cited if not 1 <= n <= available})
    return [f"Headline {n} doesn't exist." for n in wrong]
