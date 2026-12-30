"""Finds single-day price spikes that are almost certainly vendor errors."""

from __future__ import annotations

from datetime import date

import pandas as pd

WINDOW = 11  # the bar plus five either side
FAR = 0.4  # more than 40% away


def suspect_ticks(frame: pd.DataFrame) -> tuple[list[date], list[date]]:
    """(dates with a suspect low, dates with a suspect high).

    A tick is suspect only if it is over 40% away from both the typical close around it and its
    own day's open and close. A real surge or crash moves the close as well, so it isn't flagged.
    The newest five bars are never flagged: there is nothing after them to compare with.
    """
    if len(frame) < WINDOW:
        return [], []
    typical = frame["close"].rolling(WINDOW, center=True).median()
    body = frame[["open", "close"]]
    low = frame["low"] < pd.concat([typical, body.min(axis=1)], axis=1).min(axis=1) * (1 - FAR)
    high = frame["high"] > pd.concat([typical, body.max(axis=1)], axis=1).max(axis=1) * (1 + FAR)
    known = typical.notna()
    return (
        [t.date() for t in frame.index[low & known]],
        [t.date() for t in frame.index[high & known]],
    )
