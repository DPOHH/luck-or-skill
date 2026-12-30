"""How to read the scores, for someone who has never seen it. Shown on the Learn page."""

from __future__ import annotations

import streamlit as st

from luck_or_skill.scoring.overall import LEAN_DOWN, LEAN_UP
from luck_or_skill.ui.common import settings


def body() -> None:
    config = settings().config
    buckets, weights = config.scoring.buckets, config.scoring.weights
    st.subheader("What the score means")
    st.markdown(
        f"""This app reads public data about a stock and gives it a score from 1 to 10. The score \
sums up today's numbers. It isn't a forecast: the **Report card** shows how little past scores said \
about later returns.

| Score | Name | In plain words |
|---|---|---|
| {buckets.strong_min:g} to 10 | Strong setup | Most signals point up |
| {LEAN_UP:g} up to {buckets.strong_min:g} | Leaning positive | More signals point up than down |
| Between {LEAN_DOWN:g} and {LEAN_UP:g} | Mixed | Signals disagree, or there isn't enough data |
| Above {buckets.weak_max:g}, up to {LEAN_DOWN:g} | Leaning negative | More signals point down than up |
| 1 to {buckets.weak_max:g} | Weak setup | Most signals point down |"""
    )
    st.subheader("What goes into it")
    st.markdown(
        f"""| Part | Weight | The question it asks |
|---|---:|---|
| Technical (trend) | {weights.technical:g} | Is the price heading up or down? |
| Volume & Pressure | {weights.volume_pressure:g} | Is there more buying or more selling? |
| Options | {weights.options:g} | Which way do options traders lean? |
| News | {weights.news:g} | Do recent headlines sound good or bad? |

Every part follows fixed rules, so the same data always gives the same score. If data is missing, \
that part counts as a neutral 5 and the page says so.

**Risk** and **confidence** are separate. A bumpy stock, or one with missing data, gets a lower \
confidence label but the same score."""
    )
    st.subheader("How to read a stock in one minute")
    st.markdown(
        """1. Read **In short** at the top of its page.
2. Check the **confidence** label. Low means the data is thin or the stock is bumpy.
3. Hover over any :material/help: to see what a word means.
4. Look at **What makes up the score** to see which part is pulling it up or down.
5. Open the **News** tab to see what happened this week.
6. Read **What would change this score**, so you know what to look for next."""
    )
    st.subheader("What it can't do")
    st.markdown(
        """- It can't predict prices. The **Report card** page shows how past scores really did, and in \
**Beat the score** you can try to do better.
- The **What if?** page shows what happened in similar times. It doesn't forecast.
- Support and resistance are a map of past turning points. In tests they held no more often than \
random prices.
- Fair value is an estimate. Small changes in its assumptions move it a lot.
- Most prices are delayed. Anything marked :orange-badge[DELAYED] isn't live.
- It doesn't know your money, goals or situation, so it can't tell you what to do."""
    )
