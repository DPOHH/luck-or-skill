"""Event tags from words in a headline. The first match wins, heaviest events first."""

from __future__ import annotations

import re

EVENT_WEIGHTS: dict[str | None, float] = {
    "M&A": 1.5,
    "lawsuit/regulatory": 1.5,
    "guidance": 1.5,
    "earnings": 1.5,
    "analyst move": 1.2,
    "product": 1.0,
    "macro": 0.5,
    None: 1.0,
}

# (?i:...) ignores case. Short names such as SEC and Fed must match exactly.
_PATTERNS = {
    "M&A": r"(?i:acquir\w+|acquisitions?|merg(?:e|es|er|ers|ing)|takeovers?|buyouts?|spin-?offs?"
    r"|divest\w*)",
    "lawsuit/regulatory": r"(?i:lawsuits?|sues?|sued|suing|antitrust|probes?|investigat\w+"
    r"|regulators?|regulatory|fine[ds]|settlements?|court|judge|ban(?:s|ned)?|subpoena\w*"
    r"|indict\w*|recall(?:s|ed)?|class action|charged|(?:face|criminal|fraud)\s+charges"
    r"|export\s+(?:curbs?|controls?|restrictions?|licen[cs]es?))|SEC|DOJ|FTC|FDA",
    "guidance": r"(?i:guidance|profit warning|revenue forecasts?|sales forecasts?"
    r"|(?:raises?|raised|cuts?|lowers?|lowered|boosts?|lifts?|slashes)\s+(?:[\w-]+\s+){0,2}"
    r"(?:outlook|forecasts?))",
    "earnings": r"(?i:earnings|quarterly\s+(?:results?|profits?|revenue|loss)"
    r"|(?:profit|revenue)\s+(?:beats?|tops?|misses|jumps?|falls?|rises?|drops?))"
    r"|EPS|Q[1-4]\s+(?i:results?|profits?|revenue|sales)",
    "analyst move": r"(?i:upgrad(?:e|es|ed)|downgrad(?:e|es|ed)|price targets?|target (?:cut|raised)"
    r"|initiat(?:es|ed) coverage|reiterat(?:es|ed)|overweight|underweight|outperform"
    r"|underperform)",
    "product": r"(?i:launch(?:es|ed)?|unveil(?:s|ed)?|introduc(?:es|ed)|rolls? out|debuts?"
    r"|partner(?:s|ed|ship)?|new (?:chips?|models?|products?|platform))",
    "macro": r"(?i:inflation|interest rates?|rate (?:cuts?|hikes?)|tariffs?|recession|jobs report"
    r"|jobless claims|treasury yields?|central banks?|economic data)|Fed|FOMC|CPI|GDP",
}
_COMPILED = {tag: re.compile(rf"(?<!\w)(?:{p})(?!\w)") for tag, p in _PATTERNS.items()}


def event_tag(headline: str) -> str | None:
    return next((tag for tag, pattern in _COMPILED.items() if pattern.search(headline)), None)
