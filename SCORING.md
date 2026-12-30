# Luck or Skill scoring model (draft v0.1)

Personal research tool · not financial advice. Scores describe a setup. They are not instructions to buy or sell.

**Horizon:** 2–8 weeks (about 10–40 trading days).
**Input:** completed daily bars only, so a score doesn't change during the trading day.

**Where the thresholds come from:**
- **[TV]** TradingView's [published rating rules](https://www.tradingview.com/support/solutions/43000614331-technical-ratings/)
- **[Std]** a level in common use for that indicator
- **[Judgement]** my starting value, not proven; the Phase 5 report card is there to test it

## 1. From signals to a score

Each check gives a signal from −1 (bearish) to +1 (bullish). A factor averages its signals into `x`, then converts it:

- `x ≥ 0`: score = 5 + 5x
- `x < 0`: score = 5 + 4x

So −1 gives 1, 0 gives 5 and +1 gives 10. Reason: a neutral reading and a missing factor both land on 5.

**Overall** = weighted average of Technical, Volume & Pressure, Options and News, to one decimal. Weights are equal by default.

| Overall | Label | Reason |
|---|---|---|
| 8.0–10 | Strong setup | Most factors must agree |
| 6.0–7.9 | Leaning positive | One point or more above neutral [Judgement] |
| 4.1–5.9 | Mixed | Evidence disagrees or is weak |
| 3.1–4.0 | Leaning negative | One point or more below neutral [Judgement] |
| 1–3.0 | Weak setup | Most factors are negative |

The three middle labels replaced "Neutral / wait" at your request. They only describe the score, so old scores stay comparable.

Your buckets left gaps (is 7.5 strong?). I chose the stricter reading, which also matches the alert levels of 8 and 3.

**Missing data:** a missing factor scores 5 and is flagged. If only some checks within a factor are missing, the rest are averaged, as long as the minimum number listed for that factor is met.

## 2. Technical

`x` = average of the moving-average rating and the oscillator rating. Reason: matches TradingView's 50/50 split.

| x | Rating | Score | Source |
|---|---|---|---|
| above 0.5 | Strong Buy | above 7.5 | [TV] |
| above 0.1, up to 0.5 | Buy | 5.5–7.5 | [TV] |
| −0.1 to 0.1 | Neutral | 4.6–5.5 | [TV] |
| −0.5 to below −0.1 | Sell | 3.0–4.6 | [TV] |
| below −0.5 | Strong Sell | below 3.0 | [TV] |

These labels are TradingView's names for an indicator vote count. The app shows them only as "Technical rating (TradingView-style)", never as advice.

### Moving averages: 15 votes [TV]

| Check | +1 | −1 | Reason |
|---|---|---|---|
| SMA and EMA 10, 20, 30, 50, 100, 200 (12 votes) | Price above | Price below | Shows the trend across short to long periods |
| Hull MA 9 | Price above | Price below | Reacts fastest to a turn |
| VWMA 20 | Price above | Price below | Gives heavy-volume days more say |
| Ichimoku 9, 26, 52 | Span A > B, base > A, conversion > base, price > conversion | All reversed | Votes only when the whole structure agrees |

### Oscillators: 11 votes [TV]

| Check | +1 | −1 | Reason |
|---|---|---|---|
| RSI 14 | Below 30 and rising | Above 70 and falling | Waits for the turn, not just an extreme |
| Stochastic 14, 3, 3 | %K and %D below 20, %K > %D | Both above 80, %K < %D | Turn from the edge of the recent range |
| CCI 20 | Below −100 and rising | Above 100 and falling | Unusual distance from average, now reversing |
| ADX 14 | +DI > −DI, ADX above 20 and rising | +DI < −DI, ADX above 20 and falling | Below 20 there is little trend to follow |
| Awesome Oscillator | Crosses above 0, or turns up while above 0 | Crosses below 0, or turns down while below 0 | Momentum changing direction |
| Momentum 10 | Rising | Falling | Simple speed check |
| MACD 12, 26, 9 | Above signal line | Below signal line | Short-term trend against medium-term |
| Stochastic RSI 3, 3, 14, 14 | Downtrend, both below 20, K > D | Uptrend, both above 80, K < D | Early sign that a move is tiring |
| Williams %R 14 | Below −80 and rising | Above −20 and falling | Turn from the edge of the range |
| Bull Bear Power 13 | Uptrend, bear power below 0 and rising | Downtrend, bull power above 0 and falling | A pullback fading within a trend |
| Ultimate Oscillator 7, 14, 28 | Above 70 | Below 30 | Strength confirmed over three periods |

- TradingView doesn't define "uptrend" on that page. We use price above the 50-day EMA **[Judgement]**.
- Its ADX rule isn't symmetrical (the sell side needs a falling ADX). We copy it as published.
- **Minimum:** 200 daily bars; otherwise the factor is missing, because the long averages can't be calculated.

**Shown, not scored separately:** the SMA 20 > 50 > 200 stack. It would count the moving averages twice.

## 3. Volume & Pressure

Average of six signals. **Minimum:** four available.

| Check | Level | Signal | Reason |
|---|---|---|---|
| **RVOL** (volume ÷ prior 20-day average) | Below 1.5× | 0 | Ordinary volume says little [Judgement] |
| | 1.5–3×, up day | +1 | Bullish volume: unusual interest behind a rise [Std] |
| | 1.5–3×, down day | −1 | Unusual interest behind a fall [Std] |
| | Above 3× | ±0.5, by direction | Often a one-off event, so it counts for less; check News [Judgement] |
| **Up/down day cut-off** | Move of at least 0.2% | Sets direction | Smaller moves are noise [Judgement] |
| **OBV trend** | Above its 20-day average, which is higher than 5 days ago | +1 | Volume is building on up days [Judgement] |
| | Both reversed | −1 | Volume is building on down days [Judgement] |
| **Up-day ÷ down-day volume, 50 days** | 1.5 or more | +1 | Buyers clearly more active [Judgement] |
| | 1.2 to below 1.5 | +0.5 | Mild lean to buyers [Judgement] |
| | Between 0.83 and 1.2 | 0 | Balanced [Judgement] |
| | Above 0.67, up to 0.83 | −0.5 | Mirror of 1.2 [Judgement] |
| | 0.67 or less | −1 | Mirror of 1.5 [Judgement] |
| **CMF 20** | +0.20 or more | +1 | Strong closes on volume [Std] |
| | +0.05 to below +0.20 | +0.5 | Accumulation [Std] |
| | Between −0.05 and +0.05 | 0 | Too close to zero to read [Std] |
| | Above −0.20, up to −0.05 | −0.5 | Distribution [Std] |
| | −0.20 or less | −1 | Weak closes on volume [Std] |
| **A/D slope, 50 days** (÷ average volume) | Above +0.05 | +1 | Steady accumulation; 50 days avoids copying CMF 20 [Judgement] |
| | −0.05 to +0.05 | 0 | Flat [Judgement] |
| | Below −0.05 | −1 | Steady distribution [Judgement] |
| **MFI 14** | Above 55, up to 80 | +1 | Money flowing in [Judgement] |
| | 45–55 | 0 | Balanced around 50 [Judgement] |
| | 20 to below 45 | −1 | Money flowing out [Judgement] |
| | Above 80 or below 20 | 0 | Overbought or oversold, so the direction may be ending [Std] |

**Panel labels:** the three pressure indicators show accumulation, neutral or distribution, using CMF ±0.05, A/D slope ±0.05 and MFI 55/45.

**Shown, not scored:**
- RVOL against the 50-day average: nearly repeats the 20-day figure.
- Spike flag above 2×: a prompt to look, and an alert trigger.
- Price vs VWAP: describes one day, too short for a 2–8 week horizon.

## 4. Options (US only)

Uses contracts expiring within 60 days, to match the horizon. Average of four signals. **Minimum:** two available and 1,000 contracts traded that day; a thin chain is noise.

Index ETFs get separate bands because large investors routinely buy index puts as insurance, which lifts their normal readings.

| Check | +1 | +0.5 | 0 | −0.5 | −1 |
|---|---|---|---|---|---|
| Put/call, **stocks** | below 0.5 | 0.5 to <0.7 | 0.7–1.0 | >1.0 to 1.3 | above 1.3 |
| Put/call, **index ETFs** | below 0.9 | 0.9 to <1.2 | 1.2–1.8 | >1.8 to 2.2 | above 2.2 |
| Skew, **stocks** | below 0 | 0 to <0.05 | 0.05–0.20 | >0.20 to 0.30 | above 0.30 |
| Skew, **index ETFs** | below 0.15 | 0.15 to <0.25 | 0.25–0.45 | >0.45 to 0.55 | above 0.55 |

All bands are **[Judgement]**.

1. **Put/call by volume:** today's positioning. Heavy call trading reads as bullish.
2. **Put/call by open interest:** the same bands on existing positions, which move more slowly.
3. **Skew:** (25-delta put IV − 25-delta call IV) ÷ at-the-money IV, for the expiry nearest 30 days. A higher value means investors are paying more for protection.
4. **Unusual contracts:** (call premium − put premium) ÷ total premium. Above +0.3 gives +0.5; below −0.3 gives −0.5; otherwise 0. Capped at half because free data doesn't show whether a trade was bought or sold.

**"Unusual" means all of:** volume above open interest (likely new positions), at least 500 contracts (ignores tiny trades) and premium of at least $250,000, or $1 million for index ETFs (large money) **[Judgement]**.

**Shown, not scored:**
- IV rank and percentile: show how expensive options are, not direction. "Collecting" until 30 days are saved, then labelled with the number of days used until a full year exists.
- Max pain: weak evidence, and relevant only near expiry.

## 5. News

Each article from the last 7 days gets:

| Part | Value | Reason |
|---|---|---|
| Sentiment | FinBERT P(positive) − P(negative), −1 to +1 | Built for financial text and runs locally |
| Relevance | 1.0 if the company is in the headline, 0.6 if only in the summary, 0.3 if only tagged | A passing mention matters less [Judgement] |
| Age | Weight halves every 3 days | Older news is usually already priced in [Judgement] |
| Event: earnings, guidance, M&A, lawsuit/regulatory | ×1.5 | Can change a company's value [Judgement] |
| Event: analyst move | ×1.2 | Often moves the price, for a shorter time [Judgement] |
| Event: product, or no tag | ×1.0 | Baseline |
| Event: macro | ×0.5 | Affects the whole market [Judgement] |
| Duplicates | Headlines at least 85% similar count once | One story copied ten times is still one story [Judgement] |

1. `n` = average sentiment, weighted by relevance × age × event.
2. `x = n ÷ 0.5`, limited to ±1. Reason: many headlines are neutral, so an average of ±0.5 is already extreme **[Judgement]**.
3. With fewer than 3 articles, `x` is multiplied by `count ÷ 3`. Reason: one headline shouldn't decide the score **[Judgement]**.
4. No articles means the factor is missing.

**How each part is worked out:**

| Part | Rule | Reason |
|---|---|---|
| Text scored | The headline only | FinBERT was trained on single sentences, and many summaries are adverts for other stories |
| Company name | The company's short name or ticker as a whole word, plus `news.aliases` in `config.yaml` (S&P 500 for SPY). Tickers under 3 letters are skipped | "F" or "ON" would match ordinary words |
| Event tag | From words in the headline. If two match, the heavier event wins: M&A, lawsuit/regulatory, guidance, earnings, analyst move, product, macro | One clear tag for each story |
| Duplicates | Keep the earliest copy | That is when the news came out |
| Labels | Positive or negative from ±0.2, otherwise neutral. Only for display; neutral stories still count but aren't quoted | Weak readings are mostly noise [Judgement] |
| Vendor sentiment | If a paid source supplies its own (Alpha Vantage), it replaces FinBERT's. Its scale is narrower: it calls ±0.35 strong | Follows the original spec |

**Known weakness:** FinBERT judges the wording, not what it means for this company. "Tesla would be the biggest beneficiary of a ban" reads as negative, and a story about Micron's earnings can count against NVIDIA if it names both. The AI adjustment exists to correct this.

**AI adjustment:** at most ±1, and it must cite the headlines behind it. Shown as, for example, "6.4 → 6.9 (AI +0.5, headlines 3 and 7)". The report card tracks both versions.

**Checks on the AI, done by code:**
- Every number it writes must appear in the figures or headlines it was given, and every headline it cites must exist. This can't catch a real number used in the wrong context.
- Wording that suggests an action is rejected.
- One failed check means one retry; a second means no AI text and the rules score stands.
- Each ticker's answer is reused for 12 hours on the same daily bar, and there is a limit of 60 requests a day.

**Strongly negative news alert:** rules score of 3.0 or below with at least 3 articles.

## 6. Risk

By default Risk **does not affect the overall score**. It sets the confidence label (decision D3 in `PLAN.md`).

| Check | 0 points | 1 | 2 | 3 | Reason |
|---|---|---|---|---|---|
| ATR(14) as % of price | below 1.5% | 1.5 to <3% | 3–5% | above 5% | Size of a normal daily swing |
| Beta vs SPY | 1.0 or less | >1.0 to 1.5 | >1.5 to 2.0 | above 2.0 | How strongly it moves with the market |
| Max drawdown, 1 year | below 15% | 15 to <30% | 30–50% | above 50% | How bad it has recently been |
| Days to earnings | over 30, or an ETF | 15–30 | 8–14 | 7 or fewer | Results can cause an overnight gap |

All bands are **[Judgement]**. Beta uses two years of weekly returns, because Singapore and US trading days don't overlap.

- **Points** = total out of 12. If a check is missing, the rest are scaled up to 12 and the gap is flagged.
- **Risk score** = 10 − 9 × points ÷ 12, so **10 is the calmest** and 1 the riskiest.

| Points | Risk level | Confidence |
|---|---|---|
| below 4 | Low | High |
| 4 to below 8 | Medium | Medium |
| 8–12 | High | Low |

**Confidence is also limited by:**
- One missing factor: Medium at most. Part of the picture is absent.
- Two or more missing factors: Low. Half the score is a placeholder.
- Earnings within 7 days: Low. One event can outweigh everything else.

## 7. Explanations

- **Drivers:** each factor lists the 2–3 signals that moved it most, with their values.
- **Bull and bear cases:** three bullets each, from the strongest positive and negative signals. If there are fewer than three, the app says so and doesn't pad the list.
- **What would change this score:** the checks closest to their next threshold, for example "CMF is 0.03; above 0.05 it becomes positive".

## 8. Report card

- **Return:** from the next day's open to the close 5, 20 and 60 trading days later, dividends included. Reason: the score exists only after the close, so using that day's close would be cheating.
- **Compared with SPY over the same days.** In a rising market almost every bucket looks good. SPY can't be compared with itself, so it is left out of the combined figures and shows plain returns on its own.
- **Fewer than 30 samples:** shown as "not enough data".
- **Separate periods:** days far enough apart that their returns don't overlap, counted per ticker. Reason: 20 neighbouring days share most of the same price move, so they aren't 20 pieces of evidence. Under 30 of them shows "few separate periods" [Judgement].
- **Rough margin:** 1.96 × the spread of the returns ÷ the square root of the separate periods. Reason: shows when a difference could be chance. Tickers also move together, so the true margin is wider.
- **Missing factors:** left out when that factor is tested on its own, because the 5 is only a placeholder.
- **Do high scores beat low ones?** The page opens with the average 20-day return against SPY after scores of 6 or more, minus the same after 4 or less. Reason: those are the labels' own limits, and 20 days is the main test. It needs at least 30 days on each side.
- **Could the gap be luck?** Whole quarters are redrawn at random 5,000 times, and the middle 95% of the results is shown. The score counts as shown to work only if that range is all above zero [Std]. Reason: days in the same quarter move together, so counting each one separately would look far too sure.
- **Which scores open first:** live scores, once at least 30 separate 20-day periods exist. Until then the past-price test does.
- **Late scores:** left out, because they could already know the next day's news.
- **Partial backfill:** Technical and Volume only, kept separate from live scores. Past options and news data aren't available for free. The partial score averages just those two at their usual weights. Reason: filling Options and News with 5 would squeeze every score into 3.0–7.5, and no day could ever be "strong". It covers 10 years, set in `config.yaml`, and each day is scored using only the bars known that day.

**Which score is saved:** one per ticker and trading day, on any day you run a report, a scan or the dashboard. The last run before the next session opens is kept, because a later one could already contain that session's news. If the only run comes after that, it is saved but marked late. Scores made with different scoring, options or news settings are never compared. The dashboard's "Change" column compares with the latest saved score from an earlier trading day, which is yesterday only if you ran Luck or Skill then.

## 9. Worked example (invented numbers)

| Factor | x | Score |
|---|---|---|
| Technical | +0.40 | 7.0 |
| Volume & Pressure | +0.50 | 7.5 |
| Options | −0.25 | 4.0 |
| News | +0.28 | 6.4 |

Overall = (7.0 + 7.5 + 4.0 + 6.4) ÷ 4 = **6.2, Leaning positive**.

Risk: ATR 3.4% (2 points), beta 1.8 (2), drawdown 35% (2) and earnings in 40 days (0) make 6 of 12 points. Risk score 5.5, Medium, so confidence is **Medium**.

## 10. Levels, range, backdrop and fair value (not part of the score)

You asked for these after Phase 5. They never change the score, so the report card still tests the same rules.

| Item | Rule | Reason |
|---|---|---|
| Turning point | The highest high or lowest low of the 5 daily bars either side, in the past 252 bars | About a week each way filters out daily noise [Judgement] |
| Zone | Turning points within one ATR(14) of the lowest one are grouped. The 52-week high and low and the 50- and 200-day averages are added | One ATR is a normal day's move, so closer prices are the same area [Judgement] |
| Support / resistance | Up to three zones wholly below / above the price | More would clutter the list |
| Likely and wide range | Price × e^(±1 or ±2 × yearly volatility × √(20 ÷ 252)), from the last 60 daily moves | Tested: the close 20 days later was inside 66% and 92% of the time |
| Market link | Correlation of weekly moves over 104 weeks, at least 52 | Weekly, because Singapore and US days don't overlap |
| Clear link | 0.2 or more either way | Chance alone reaches this about 1 time in 20 with 104 weeks |
| Effect now | Link × the 4-week change, if that change is at least half its usual size | Ignores tiny moves [Judgement] |
| Large move | The 10th or 90th percentile 4-week move, × the ticker's usual response | Shows a bad case that has really happened |
| Expected inflation | Price of TIP ÷ price of IEF | Inflation-linked bonds beat ordinary ones when investors expect more inflation. It isn't the CPI figure |
| Selling pressure | Volume & Pressure at 4 or less pulls down, at 6 or more lifts | One point either side of neutral [Judgement] |

**Official figures** (CPI, PPI, PCE, GDP, jobs, pay and interest rates) are background only.

| Item | Rule | Reason |
|---|---|---|
| Inflation, producer prices, pay | The index against the same month a year earlier. US CPI and PPI use the figures that aren't seasonally adjusted; PCE and pay use the adjusted ones | This is how each agency quotes them |
| Latest month's inflation | Seasonally adjusted index against the month before | Also how BLS quotes it |
| A month that was never published | Left out, along with any change that needs it. October 2025 is one | A filled-in number would be a guess |
| Refresh | Every 3 hours, right after each scheduled release, then every 10 minutes for an hour | New figures show quickly without going over the BLS limit of 25 requests a day |

**News freshness:** headlines are reloaded every 5 minutes while the dashboard is open, and the Fed's and BEA's announcements every 10. The app asks Yahoo for up to 200 headlines. It sends about 130 for a busy ticker, which can still cover less than a day. The News score rules in section 5 haven't changed.

**Fair value** is the middle of up to three methods. Funds such as SPY have none.

| Method | Rule | Reason |
|---|---|---|
| Future earnings | Analysts' next-12-month EPS. Growth starts at their next-year rate, held between 0% and 25%, and fades to 3% by year 10. Growth costs (growth ÷ return on equity) of earnings, with that return held between 15% and 100% | High growth rarely lasts, and it has to be paid for [Judgement] |
| Discount rate | 10-year Treasury yield + adjusted beta × 5%. Adjusted beta is 0.67 × beta + 0.33, held between 0.8 and 1.5 | Links value to the yield: a higher yield lowers it. Betas tend to drift towards 1 [Std]. The limits are [Judgement] |
| Low and high | Lowest estimate with the rate one point higher; highest estimate with it one point lower | Shows how much the answer depends on the inputs |
| Its own usual P/E | EPS for the past 12 months × the median P/E of its past financial years, at least 3. Low and high are the quartiles | What buyers have usually paid for it |
| Analyst targets | Average, lowest and highest, from at least 3 analysts | Opinion, not a calculation |
| Low confidence | Earnings over 2× or under half their recent average, or methods more than 2× apart | Earnings at a peak make a share look cheap [Judgement] |

**What testing showed** (10 years of NVDA, AAPL, TSLA, SPY and D05.SI; repeat it with `research/levels_and_ranges.py`):
- **Zones don't act as barriers.** Support held 48% of the time and random prices the same distance away 48%. Resistance held 41%, random prices 39%.
- **The ranges work** about as often as they claim.
- **The market links don't predict.** Their match with the next 4 weeks was 0.01, where 1 is perfect.
- **Fair value is untested.** Old analyst forecasts aren't available for free.

## 11. What if? (not part of the score)

The What if page finds past periods that look like the change you type in. It never touches a score.

| Step | Rule | Reason |
|---|---|---|
| History | Monthly figures since 1962 from BLS, BEA and the Federal Reserve, in `src/luck_or_skill/whatif/history.csv`. Newer months come from the live figures | All six figures exist from 1962 |
| Similarity | For each changed figure: the gap in starting level and the gap in movement, each divided by its usual spread, squared and added | Puts different units on one scale [Std] |
| Periods kept | The 15 closest that don't overlap | With 9, the guesses were worse. Overlapping periods would count one event many times |
| Bear and bull case | Average of the 5 worst and the 5 best S&P 500 results | Simple to explain [Judgement] |
| Warnings | When a figure has never moved that far, or the periods are on average more than one usual spread away | Says when history has no real answer [Judgement] |
| Your watchlist | Market case × the stock's beta, never below −100% | Rough, and labelled so |

**What testing showed** (repeat it with `research/whatif_test.py`). Each past period was hidden in turn and guessed from the others:

- The real result landed between the bear and bull case about 2 times in 3.
- **Knowing a figure's move in advance hardly helped.** Compared with always guessing the usual result, the guess was at best 9% better (growth, over 12 months). For several figures it was no better or worse.
- So the page shows what did happen, not what will.

## 12. Signs (not part of the score)

The Watchlist page shows which way seven aspects point, and whether the rating agrees.

| Aspect | Points up | Points down | Reason |
|---|---|---|---|
| Trend, Buying, Options, News | Score of 6 or more | 4 or less | Same limits as the labels |
| Fair value | Middle of our own estimates at least 10% above the price | At least 10% below | Smaller gaps are inside the error [Judgement]. With a fair-value warning it counts as no clear lean |
| Analysts | Average target at least 15% above the price | Below the price | Targets nearly always sit above the price, so the bar is higher [Judgement] |
| Market | At least 2 more market forces help than hurt | At least 2 more hurt | One force alone is often noise [Judgement] |

**Check:** the signs lean one way when at least 2 more point that way than the other. "Rating fits" means the score's label leans the same way. "Signs less clear" means the label leans but the signs don't. "Signs better" and "Signs weaker" mean they lean further up or down than the label.

The signs are untested: past options, news, fair values and targets aren't available for free. Fair value and analyst targets also look a year or more ahead, further than the score's 2–8 weeks.

## 13. Beat the score (not part of the score)

A game that asks whether a hidden stock was higher or lower 20 trading days later.

| Rule | Reason |
|---|---|
| Same days and score as the past-price test: trend and volume only, without SPY | The only past scores there are |
| Only scores of 6 or more, or 4 or less | A mixed score gives no answer to compare with |
| Up or down is measured from that day's close, dividends included | It must match the end of the line on the chart. The Report card starts from the next open, so its figures differ slightly |
| 126 trading days are shown, 20 are hidden | About six months to judge from, and the same 20 days as the Report card |
| Charts of one stock never overlap in a game | One answer could give another away |
| Counted in right answers, never money | The app has no pretend trading |

## 14. Details settled while building

The tables above left these open. None of them changes a threshold.

| Where | Rule | Reason |
|---|---|---|
| All factors | If the last daily bar is more than 5 days old, Technical, Volume and Options are missing | The ticker may be halted, and old prices don't describe a setup [Judgement] |
| Technical | A reading that can't be calculated votes neutral; RSI is 50 if the price never moves | No movement is neither strong nor weak |
| Ichimoku | Uses the cloud as drawn under today's price (calculated 25 bars ago) | With today's undrawn cloud, "conversion > base > span A" can never be true, because span A is the average of the other two |
| Up ÷ down volume | No volume on down days counts as +1 | It is above any limit |
| Put/call by volume | Counts only contracts that traded in the latest session | Yahoo keeps showing old volume for days |
| Implied volatility | Calculated with Black-76 from out-of-the-money options. Market open: bid-ask midpoint, if the gap is at most 50% of it. Closed: trades from the last hour only. Prices under $0.05 are skipped | Yahoo's own figure is meaningless when the market is closed; old or tiny prices distort the result [Judgement] |
| Implied volatility | Blended to exactly 30 days from the expiries either side, ignoring those under 7 days away | Makes readings from different days comparable |
| Interest rate | 4%, set in `config.yaml` | Assumption, not live data; small effect over 60 days |
| IV rank | Position between the lowest and highest saved value, up to 252 sessions | Usual definition [Std] |
| Max pain | Nearest expiry after the latest session | The only one it might matter for |
| Unusual premium | Price × volume × 100; the price is the midpoint when the market is open, otherwise the last trade | An estimate: trades happened at many prices |
| Beta | Needs at least 52 weeks; otherwise that check is missing | Less history gives an unstable figure [Judgement] |
| Earnings date | Unknown counts as a missing check, not as "far away" | Never guess |
| What would change | Distances are scaled by a typical step for each check, and moving averages by ATR | Lets different units be ranked; doesn't affect the score [Judgement] |

## 15. Changing the rules

Any change to a threshold, weight or formula is proposed first and needs your approval. Stored scores carry the model version, so the report card never mixes two rule sets.
