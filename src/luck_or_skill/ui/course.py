"""The course: short lessons in three parts, most with something to try, each with one question.

General education only. Nothing here tells anyone what to buy or sell.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from math import comb

import pandas as pd
import streamlit as st

from luck_or_skill.models import Missing
from luck_or_skill.ui import charts
from luck_or_skill.ui.common import load_prices
from luck_or_skill.ui.parts import is_dark


@dataclass(frozen=True)
class Lesson:
    title: str
    icon: str
    minutes: int
    body: str  # markdown
    remember: tuple[str, ...]
    question: str
    options: tuple[str, ...]
    answer: int
    why: str
    demo: Callable[[], None] | None = None
    sources: tuple[tuple[str, str], ...] = ()


# Things to try ----------------------------------------------------------------


def _cash() -> None:
    st.markdown("**Try it: how big is a safety fund?**")
    spend = st.slider("What you spend in a month, $", 200, 8000, 1500, 100, key="demo_spend")
    st.metric("3 to 6 months of it", f"${3 * spend:,} to ${6 * spend:,}")
    st.markdown("**Try it: what $1,000 in cash can still buy**".replace("$", "\\$"))
    left, right = st.columns(2)
    rise = left.slider("Prices rise each year by, %", 0.0, 10.0, 3.0, 0.5, key="demo_inflation")
    years = right.slider("Years", 1, 40, 10, key="demo_cash_years")
    st.metric(f"After {years} years it buys what this buys today",
              f"${1000 / (1 + rise / 100) ** years:,.0f}")  # fmt: skip


def payoff(owed: float, rate: float, monthly: float) -> tuple[int, float] | None:
    """Months until a debt is gone and the interest paid. None if the payment never clears it."""
    step, left, months, interest = rate / 1200, owed, 0, 0.0
    if monthly <= owed * step:
        return None
    while left > 0.005:
        charge = left * step
        interest += charge
        left = max(left + charge - monthly, 0)
        months += 1
    return months, interest


def _debt() -> None:
    st.markdown("**Try it: paying off a card**")
    one, two, three = st.columns(3)
    owed = one.slider("You owe, $", 500, 20_000, 3000, 500, key="demo_owed")
    rate = two.slider("Interest a year, %", 1.0, 35.0, 27.8, 0.1, key="demo_card_rate")
    monthly = three.slider("You pay each month, $", 25, 2000, 100, 25, key="demo_payment")
    result = payoff(owed, rate, monthly)
    if result is None:
        st.warning(
            f"**This is never paid off.** The interest alone is ${owed * rate / 1200:,.0f} a "
            "month, so the debt doesn't shrink.".replace("$", "\\$")
        )
        return
    months, interest = result
    left, right = st.columns(2)
    time = f"{months // 12} years {months % 12} months" if months >= 12 else f"{months} months"
    left.metric("Time to clear it", time)
    right.metric("Interest you pay", f"${interest:,.0f}")
    st.caption("Assumes no new spending and no late fees. Move the payment up a little and watch "
               "both numbers.")  # fmt: skip


FLIPS = 10


def lucky(people: int, right: int) -> float:
    """How many people are expected to get exactly this many of ten coin flips right."""
    return people * comb(FLIPS, right) / 2**FLIPS


def _luck() -> None:
    st.markdown("**Try it: a room of people who only flip coins**")
    st.caption("Each one guesses up or down ten times. Nobody knows anything.")
    people = st.slider("People in the room", 100, 10_000, 1000, 100, key="demo_people")
    rows = pd.DataFrame(
        [{"Right out of 10": k, "People": lucky(people, k)} for k in range(FLIPS + 1)]
    )
    st.altair_chart(
        charts.luck_chart(rows, is_dark()), alt="How many people get each number right by luck"
    )
    great = sum(lucky(people, k) for k in (8, 9, 10))
    left, right = st.columns(2)
    left.metric("Expected to get 8 or more right", f"{great:,.0f}")
    right.metric("Expected to get all 10 right", f"{lucky(people, 10):,.0f}")
    st.caption("If only the winners tell you their results, they look like experts.")


def _slice() -> None:
    st.markdown("**Try it: own part of a bakery**")
    st.caption("The bakery is split into 1,000 equal shares.")
    left, right = st.columns(2)
    shares = left.slider("Shares you own", 1, 1000, 50, key="demo_shares")
    worth = right.slider("What the whole bakery is worth, $", 50_000, 500_000, 100_000, 10_000,
                         key="demo_worth")  # fmt: skip
    a, b, c = st.columns(3)
    a.metric("Your part", f"{shares / 10:.1f}%")
    b.metric("One share", f"${worth / 1000:,.0f}")
    c.metric("Your shares", f"${shares * worth / 1000:,.0f}")


def _surprise() -> None:
    st.markdown("**Try it: profit against what people expected**")
    st.caption("Everyone expects the company to report a profit of $10 million.")
    result = st.slider("What it really reports, $ million", 5, 15, 10, key="demo_profit")
    if result == 10:
        st.info("Just as expected. The price may barely move, because this was already in it.")
    elif result > 10:
        st.success("Better than expected. The price often jumps within seconds.")
    else:
        st.warning("Worse than expected. The price often drops, **even though the company still "
                   "made a profit**.")  # fmt: skip


def _read_chart() -> None:
    st.markdown("**Try it: a real chart of SPY, a fund that follows 500 large US companies**")
    prices = load_prices("SPY")
    if isinstance(prices, Missing):
        st.info("The chart can't be loaded just now.")
        return
    spans = {"3 months": 63, "1 year": 252, "5 years": 1260, "20 years": 5040}
    span = st.segmented_control("Show", list(spans), default="1 year", required=True,
                                key="demo_span")  # fmt: skip
    chart = charts.price_chart(prices, is_dark(), spans[span])
    st.altair_chart(chart, alt=f"SPY's daily closing price over {span}")
    part = prices["close"].iloc[-spans[span] :]
    st.caption(
        f"Over {span} the price changed by {(part.iloc[-1] / part.iloc[0] - 1) * 100:+.0f}%. "
        "Switch the time: the same fund can look calm or wild. Source: yfinance, daily closes."
    )


def _compound() -> None:
    st.markdown("**Try it: small amounts over a long time**")
    one, two, three = st.columns(3)
    monthly = one.slider("Put in each month, $", 50, 1000, 200, 50, key="demo_monthly")
    rate = two.slider("Growth a year, %", 0, 10, 5, key="demo_rate")
    years = three.slider("Years", 5, 40, 25, key="demo_years")
    rows, total = [], 0.0
    step = (1 + rate / 100) ** (1 / 12)
    for year in range(1, years + 1):
        for _ in range(12):
            total = (total + monthly) * step
        paid = monthly * 12 * year
        rows.append({"Year": year, "Paid in": paid, "Growth": total - paid})
    chart = charts.growth_chart(pd.DataFrame(rows), is_dark())
    st.altair_chart(chart, alt=f"Money paid in and growth over {years} years")
    st.caption(
        f"You would have paid in ${paid:,.0f} and it would be worth ${total:,.0f}. This is "
        "arithmetic, not a promise: real growth is uneven, can be negative, and prices in the "
        "shops rise too."
    )


def _basket() -> None:
    st.markdown("**Try it: one company fails completely**")
    count = st.slider("How many companies you hold, in equal parts", 1, 100, 5, key="demo_count")
    left, right = st.columns(2)
    left.metric("You lose", f"{100 / count:.0f}%")
    right.metric("You keep", f"{100 - 100 / count:.0f}%")
    st.markdown("**Try it: climbing back from a fall**")
    fall = st.slider("Your money falls by, %", 5, 90, 50, 5, key="demo_fall")
    needed = (1 / (1 - fall / 100) - 1) * 100
    st.metric("It must then rise by this to get back", f"{needed:.0f}%")


def _pe() -> None:
    st.markdown("**Try it: price against profit**")
    left, right = st.columns(2)
    price = left.slider("Share price, $", 10, 500, 100, 5, key="demo_price")
    profit = right.slider("Profit per share a year, $", 1, 20, 5, key="demo_eps")
    ratio = price / profit
    st.metric("P/E", f"{ratio:.0f}")
    expects = (
        "People expect a lot of growth, or the price is stretched." if ratio > 30
        else "People expect little growth, or see trouble ahead." if ratio < 10
        else "A middling number. Compare it with similar companies."
    )  # fmt: skip
    st.caption(f"You pay ${ratio:.0f} for each $1 of yearly profit. {expects}")


def _call() -> None:
    st.markdown("**Try it: a call option on a $100 share**")
    st.caption("It lets you buy at $100, whatever the price is on the last day.")
    cost = st.slider("What the option costs, $ per share", 1, 20, 5, key="demo_premium")
    rows = pd.DataFrame(
        [{"Share price": p, "Result": max(p - 100, 0) - cost} for p in range(70, 141, 5)]
    )
    st.altair_chart(
        charts.payoff_chart(rows, is_dark()), alt="Profit or loss of a call at each share price"
    )
    st.caption(
        f"If the share ends at $100 or less, the whole ${cost} is gone. It only pays off above "
        f"${100 + cost}."
    )


# Lessons ----------------------------------------------------------------------

# The parts of the course, with how many lessons each has.
PARTS = (("Your money first", 3), ("How investing works", 10), ("Think for yourself", 2))

LESSONS = (
    Lesson(
        "Before you invest",
        "savings",
        4,
        """Investing comes after a few boring things, and they matter more than picking a good stock.

1. **Know what comes in and what goes out.** Write down a month of spending. You may be \
surprised by a line or two.
2. **Keep a safety fund.** The guide from MAS, Singapore's financial regulator, suggests at least 3 \
to 6 months of expenses. Then a lost job or a broken laptop doesn't become a debt, and you are less \
likely to have to sell shares on a bad day.
3. **Deal with expensive debt.** The next lesson shows why.
4. **Protect against the big accidents.** The same guide covers insurance for illness and death.
5. **Then think about investing** with money you won't need for years.

**Why not keep everything in cash?** Because prices rise. This is **inflation**. If prices rise 3% \
a year, $100 in ten years buys what about $74 buys today. The number on your account stays the \
same, but it buys less.

So cash is safe from falls but shrinks slowly, and investments can grow but can fall. Most people \
need some of both.""",
        (
            "A safety fund comes before investing.",
            "Cash you need soon should not depend on the market.",
            "Cash loses buying power when prices rise.",
        ),
        "Why keep a safety fund before investing?",
        (
            "It earns more than shares",
            "So that a bad month doesn't force you to sell or borrow",
            "Because brokers ask for one",
        ),
        1,
        "It buys you time. You can wait for prices to recover, because you don't need the money now.",
        _cash,
        (
            (
                "MAS on the Basic Financial Planning Guide",
                (
                    "https://www.mas.gov.sg/news/media-releases/2023/"
                    "mas-and-financial-industry-launch-basic-financial-planning-guide"
                ),
            ),
        ),
    ),
    Lesson(
        "What debt really costs",
        "credit_card",
        3,
        """Compounding can work for you or against you. With debt, it works against you.

A credit card is free if you pay the **full** bill on time. If you don't, interest starts. One large \
Singapore bank, DBS, lists 27.80% a year, and more if you miss the minimum payment.

What that means: owe $1,000, pay nothing, and after three years you owe more than $2,000, even \
before late fees.

**The minimum payment is a trap.** It keeps the bank happy, but most of it goes to interest, so the \
debt hardly shrinks.

**Debt isn't all the same.** A home or study loan usually costs far less than a card. What to compare \
is the **effective interest rate (EIR)**, which includes the fees. "0% interest" with a fee isn't 0%.

Now compare. Paying off a debt that costs 27.8% saves you 27.8%, for certain. No investment can \
promise that.""",
        (
            "Pay the full card bill, not the minimum.",
            "Compare loans by their effective interest rate.",
            "Clearing expensive debt is a sure saving. Investing isn't.",
        ),
        "You owe $1,000 on a card at 27.8% a year and pay $20 a month. What happens?",
        (
            "It is gone in 50 months",
            "It never goes away, because interest is more than $20 a month",
            "The bank stops the interest after a year",
        ),
        1,
        "Interest is about $23 a month, so $20 doesn't even cover that.",
        _debt,
        (
            (
                "DBS card interest",
                (
                    "https://www.dbs.com.sg/personal/support/"
                    "card-charges-and-fees-finance-charge.html"
                ),
            ),
        ),
    ),
    Lesson(
        "Time and compounding",
        "hourglass_top",
        3,
        """**Compounding** means that your growth also grows. $100 that grows 5% becomes $105. \
The next 5% is on $105, so you get $110.25, and so on. It feels slow at first and large later.

How have shares done? The S&P 500, a list of about 500 large US \
companies, rose in 65 of the 98 years from 1928 to 2025, without \
dividends. Its worst year was 1931, when it fell 47%. So about one year in three was a losing one.

That is why the time you have matters. Money you need next year can be caught by a bad year. Money \
you won't need for decades has had time to recover before, although nobody can promise it will \
again.

**Inflation** works the other way. If prices rise 3% a year, cash loses about a quarter of what \
it can buy in ten years.""",
        (
            "Growth on growth needs time to show.",
            "About one year in three has been a losing one for US shares.",
            "Inflation slowly shrinks what cash can buy.",
        ),
        "Why does money needed next year carry more risk in shares?",
        (
            "Shares always fall in the short run",
            "There may be no time to recover from a bad year",
            "Dividends are only paid after ten years",
        ),
        1,
        "A fall can take years to recover. If you must sell at that moment, the loss is real.",
        _compound,
    ),
    Lesson(
        "What a stock is",
        "pie_chart",
        3,
        """A **stock** is a small piece of a company. Each piece is called a **share**. If a \
company has 1,000 shares and you own 10, you own 1% of it.

People own shares for two reasons:

- **The price can rise.** If the company does well, others may pay more for your piece.
- **Some companies pay dividends.** That is a part of the profit, paid to every owner.

Neither is promised. If the company does badly, the price can fall, even to zero. But you can't \
lose more than you paid for the share.

Companies sell shares to raise money for things like factories and research. After that first \
sale, people trade the shares with each other on a **stock exchange**. That is where the prices \
you see come from.

Every stock has a short code called a **ticker**. Apple is AAPL. DBS is D05 on the Singapore \
Exchange, written D05.SI here.""",
        (
            "A share is a piece of a real company.",
            "You can gain from a rising price and from dividends.",
            "Neither is promised, and a share can go to zero.",
        ),
        "You own 20 of a company's 2,000 shares. How much of it is yours?",
        ("1%", "10%", "20%"),
        0,
        "20 divided by 2,000 is 0.01, which is 1%.",
        _slice,
    ),
    Lesson(
        "Why prices move",
        "swap_vert",
        3,
        """A price is simply what the last buyer and seller agreed on. If more people want to \
buy than sell, the price goes up until enough sellers appear. If more want to sell, it goes down.

So what changes people's minds?

- **Company news:** profits, new products, a new boss, a lawsuit.
- **The economy:** inflation, interest rates, jobs.
- **Mood:** fear and excitement can push prices far, for a while.

The part that surprises most beginners: **prices move on surprises, not on good or bad news.** \
Today's price already includes what most people expect. A company can report a record profit and \
still fall, because people had hoped for more.""",
        (
            "More buyers than sellers pushes a price up.",
            "Expected news is already in the price.",
            "Surprises are what move it.",
        ),
        "A company's profit grows 20%, but people expected 30%. What often happens?",
        (
            "The price rises, because profit grew",
            "The price falls, because people hoped for more",
            "Nothing, because profit doesn't matter",
        ),
        1,
        "The price already assumed 30%. Getting 20% is a disappointment.",
        _surprise,
    ),
    Lesson(
        "How to read a price chart",
        "show_chart",
        4,
        """A chart shows the price over time. Left is the past, right is now.

- **The line** is the closing price of each day.
- **A moving average** is the average of the last 50 or 200 days. It smooths the daily noise, so \
you can see the general direction.
- **Volume** is how many shares were traded. A big move with high volume means many people took \
part.

Useful words:

- **Uptrend:** the price keeps making higher highs and higher lows. A **downtrend** is the \
opposite.
- **Support:** an area where the price stopped falling before.
- **Resistance:** an area where it stopped rising before.

Be careful: our eyes find patterns everywhere, even in random lines. When this app tested \
support and resistance on ten years of prices, they held no more often than random levels did.""",
        (
            "Always check how much time a chart covers.",
            "An average shows direction with less noise.",
            "A pattern in the past is not a promise.",
        ),
        "A price is above its 200-day average. What does that tell you?",
        (
            "It will keep rising",
            "It is higher than its average of the last 200 days",
            "It is too expensive",
        ),
        1,
        "It only describes the past. It says nothing certain about what comes next.",
        _read_chart,
    ),
    Lesson(
        "Indexes and funds",
        "inventory_2",
        3,
        """An **index** is a list of companies used to measure a market.

- The **S&P 500** holds about 500 large US companies.
- The **Nasdaq Composite** holds thousands, with many tech companies.
- The **Straits Times Index** holds 30 large companies listed in Singapore.

You can't buy an index itself, but you can buy a fund that copies it. An **ETF** (exchange-traded \
fund) is a basket of shares that trades like a single stock. SPY is an ETF that follows the \
S&P 500, so one share of SPY is a tiny piece of about 500 companies.

Funds charge a yearly fee, called the **expense ratio**. It is often well under 1% for funds that \
copy an index, and higher for funds where someone picks the shares. Small fees add up over many \
years, so people compare them.""",
        (
            "An index measures a market.",
            "An ETF is a basket of shares in one purchase.",
            "Check a fund's yearly fee and what it holds.",
        ),
        "What do you own when you own one share of SPY?",
        (
            "A piece of one company",
            "A tiny piece of about 500 companies",
            "A loan to the government",
        ),
        1,
        "SPY copies the S&P 500, so it holds the companies in that index.",
    ),
    Lesson(
        "Risk and spreading it",
        "shield",
        4,
        """**Risk** is how far, and how fast, the value of something can fall.

Some real falls of the S&P 500, without dividends:

| When | Fall | Back to the old high |
|---|---:|---|
| Oct 2007 to Mar 2009 | −57% | Mar 2013 |
| Feb to Mar 2020 | −34% | Aug 2020 |
| Jan to Oct 2022 | −25% | Jan 2024 |

Single companies can fall much further, and many never come back.

**Diversification** means spreading your money so that one failure can't ruin you: across \
companies, industries, countries, and things other than shares. It can't remove the risk of the \
whole market falling.

Two habits many careful people share: they keep some months of expenses in cash before investing, \
and they avoid investing borrowed money, because a fall then costs more than they have.""",
        (
            "Falls of 25% or more have happened many times.",
            "Spreading limits the damage of one failure.",
            "After a 50% fall, you need a 100% rise to get back.",
        ),
        "What can diversification not protect you from?",
        ("One company going bust", "The whole market falling", "One industry having a bad year"),
        1,
        "In a broad fall, nearly all shares drop together.",
        _basket,
    ),
    Lesson(
        "Company profits",
        "receipt_long",
        3,
        """In the long run, a share follows the company's profit. Most US companies report every \
three months, in what people call **earnings**.

What to look for:

- **Revenue:** all the money that came in from customers.
- **Profit:** what is left after all costs.
- **EPS**, earnings per share: the profit that belongs to one share.
- **Guidance:** what the company expects next. It often moves the price more than the results do.

Prices can jump or drop sharply on the day. This app shows how many days are left until the next \
report, and lowers its confidence label when one is close.

A company can be excellent and its share still do badly, if people already paid too much for it. \
The next lesson is about that.""",
        (
            "Revenue is money in, profit is what stays.",
            "Guidance about the future often matters most.",
            "Prices can jump on report days, in both directions.",
        ),
        "What is guidance?",
        (
            "A rule set by the stock exchange",
            "What the company expects its next results to be",
            "A tip from a broker",
        ),
        1,
        "It is the company's own view of the months ahead.",
    ),
    Lesson(
        "Cheap or expensive?",
        "sell",
        4,
        """A $10 share isn't cheaper than a $500 share. What counts is what you get for the price.

The best-known measure is **P/E**: the price divided by a year's profit per share. A P/E of 20 \
means you pay $20 for each $1 of yearly profit.

- **A high P/E** usually means people expect fast growth. If the growth doesn't come, the fall can \
be hard.
- **A low P/E** can mean a bargain, or a company in trouble.

Compare a company with similar ones and with its own past. A bank and a software company normally \
have very different numbers.

**Fair value** is an estimate of what a share should be worth. Every estimate depends on guesses \
about the future, so treat it as a rough range. This app shows up to three methods side by side, \
and they often disagree. That is the honest picture.""",
        (
            "The share price alone says nothing about cheap or expensive.",
            "A high P/E means high hopes.",
            "Fair value is an estimate, not a fact.",
        ),
        "Company A costs $20 a share and earns $1. Company B costs $200 and earns $20. Which has "
        "the lower P/E?",
        ("Company A", "Company B", "They are the same"),
        1,
        "A is 20 ÷ 1 = 20. B is 200 ÷ 20 = 10, even though one share costs more.",
        _pe,
    ),
    Lesson(
        "The economy and your stocks",
        "public",
        4,
        """Some news moves every share at once. The main figures:

- **CPI (inflation):** how fast prices in shops rise. Most central banks aim for about 2% a year.
- **Interest rates:** set in the US by the **Federal Reserve**, or Fed. Higher rates slow \
borrowing and spending.
- **GDP:** how fast the whole economy grows.
- **Unemployment:** how many people want a job and can't find one.

How they fit together:

1. Inflation rises too fast.
2. The Fed raises rates to cool things down.
3. Loans cost more, so people and companies spend less.
4. Profits may fall, and safe savings look better against shares.

It also works in reverse, and this is why bad economic news sometimes lifts shares: people then \
expect lower rates.

Singapore is different. Its central bank, **MAS**, steers the exchange rate of the Singapore \
dollar instead of an interest rate.

The **What if?** page lets you change these figures and see what markets did when that really \
happened.""",
        (
            "Interest rates touch almost everything.",
            "Good news for the economy can be bad news for shares, and the reverse.",
            "What counts is the figure against what people expected.",
        ),
        "Why can higher interest rates hurt shares?",
        (
            "Companies must close when rates rise",
            "Borrowing costs more, and safe savings look better",
            "Shares can't be sold when rates rise",
        ),
        1,
        "Both effects pull money and profits away from shares.",
        sources=(("How MAS sets policy", "https://www.mas.gov.sg/monetary-policy"),),
    ),
    Lesson(
        "How buying works in Singapore",
        "account_balance",
        5,
        """This explains how it works. It isn't a suggestion to buy anything, and this app \
can't place orders.

**Accounts.** You trade through a **broker** licensed in Singapore. For Singapore shares there are \
two ways to hold them:

| | CDP account | Custodian account |
|---|---|---|
| Who holds the shares | You, in your own name, at the Central Depository | The broker, for you |
| Often | Higher fees | Lower fees |
| If the broker fails | Your shares sit with CDP | You depend on how the broker kept them |

US shares are nearly always held in a custodian account.

**How many you can buy.** SGX sells shares in **lots**. Since 5 October 2026 the lot depends on \
the price: 100 shares up to S\\$10, 10 shares above S\\$10 and up to S\\$100, and single shares \
above S\\$100. SGX reviews which group a share is in, so check its lot before you plan. In the US you \
can buy one share, and many brokers sell part of one.

**Costs to look for:** commission, platform fees, the charge for changing Singapore dollars into US \
dollars, and a fund's yearly fee.

**Tax on US shares.** The US keeps 30% of dividends paid to people living in Singapore, because \
the two countries have no tax treaty. US estate tax can also apply when someone who isn't a US \
citizen or resident dies holding more than US\\$60,000 of US assets. Ask a tax professional about \
your own case.

**Hours, Singapore time.** SGX is open 09:00 to 12:00 and 13:00 to 17:00. The main US session runs \
from 21:30 to 04:00 in the US summer and 22:30 to 05:00 in winter. In December 2026, US exchanges \
also began trading nearly round the clock on weekdays. Fewer people trade at those hours, so \
prices can jump more.

**Order types.** A **market order** takes the best price available now. A **limit order** only goes \
through at your price or better, and may not go through at all.""",
        (
            "Check that a broker is licensed by MAS.",
            "Look at all the costs, not only the commission.",
            "A limit order controls the price. A market order doesn't.",
        ),
        "You place a limit order to buy at $50. The price stays at $52. What happens?",
        ("You buy at $52", "Nothing is bought", "You buy half the shares"),
        1,
        "A limit order to buy never pays more than your price.",
        sources=(
            (
                "MoneySense on starting to trade",
                "https://www.moneysense.gov.sg/investments/a-step-by-step-guide-to-start-trading/",
            ),
            (
                "SGX lot sizes",
                (
                    "https://www.allenandgledhill.com/vn/publication/articles/33309/"
                    "sgx-reduces-standard-board-lot-size-and-enhances-custody-structure"
                ),
            ),
            (
                "US dividend tax",
                "https://www.syfe.com/magazine/us-withholding-tax-dividends-singapore-investor-guide/",
            ),
            ("US estate tax", "https://schwab.com.sg/us-taxes"),
            ("SGX hours", "https://www.syfe.com/magazine/sgx-trading-hours/"),
            ("Longer US hours", "https://www.nasdaq.com/docs/nasdaq-global-trading-hours-faqs"),
        ),
    ),
    Lesson(
        "Options in plain words",
        "alt_route",
        4,
        """An **option** is a contract about a share, with an end date. You pay for the right to \
do something, without having to do it.

- **A call** is the right to buy at a set price. It gains when the share rises.
- **A put** is the right to sell at a set price. It gains when the share falls. Some people use it \
as insurance.

The set price is the **strike**. The cost is the **premium**. One US contract covers 100 shares.

Why they are risky: an option can lose all its value by its end date, even when the company is \
fine. And people who *sell* options can lose far more than they were paid.

This app uses options only as a mood meter. If many more puts than calls are traded, traders may \
be nervous. If options get expensive, they expect big moves. It can't tell whether a trade was \
bought or sold, so it is a hint and no more.""",
        (
            "Calls gain when a share rises, puts when it falls.",
            "A bought option can easily become worth nothing.",
            "Here, options only show the mood of traders.",
        ),
        "You buy a call for $5 with a strike of $100. The share ends at $98. What do you get back?",
        ("$5", "$2", "Nothing"),
        2,
        "Nobody pays to buy at $100 what costs $98, so the option ends worthless.",
        _call,
    ),
    Lesson(
        "Can you trust a number?",
        "fact_check",
        4,
        """An app gives a stock 8 out of 10. A guru says 90% of their calls were right. An AI sounds sure. \
How do you know if it means anything? Ask four questions.

**1. How was it tested?** If nobody can show you, it is an opinion with a number on it.

**2. Compared with what?** This app's own score got the direction right about 55% of the time in \
December 2026. That sounds fine, until you learn that saying "up" every single time got 60%.

**3. Who is missing?** That test only used stocks that were already known to have done well. \
Companies that failed weren't in it, so everything looks better than it was. This is \
**survivorship bias**. It is also why you hear from winners and never from the people who lost.

**4. Could it be luck?** Let 1,000 people flip a coin ten times. About 55 of them get 8 or more \
right. Not one of them knows anything.

A number can fail these questions and still be interesting. Just don't put money on it as if it had \
passed. You can try it yourself in **Beat the score**, and the **Report card** shows how this app's \
own score holds up.""",
        (
            "A confident number isn't evidence.",
            "Always ask what it was compared with.",
            "Look for who is missing from the test.",
        ),
        "A fund company shows its five funds, and all beat the market. What should you ask first?",
        (
            "Which one did best",
            "How many funds it closed, and why",
            "How soon you can join",
        ),
        1,
        "Funds that do badly are often closed or merged. If only the winners are shown, the list "
        "tells you little.",
        _luck,
    ),
    Lesson(
        "Common mistakes and scams",
        "gpp_maybe",
        4,
        """**Mistakes nearly everyone makes at some point**

- Buying because a price has already shot up, for fear of missing out.
- Selling in a panic after a fall, then missing the recovery.
- Putting too much in one company, often the one they work for.
- Investing money they need soon.
- Checking every hour. The S&P 500 has closed lower on almost half of all days, so frequent \
checking mostly shows losses and noise.
- Trusting one number too much, including the score in this app.

**Signs of a scam**

- A promise of high returns with no risk. Nobody can promise that.
- Pressure to act today, or to keep it secret.
- A stranger in a chat group, or a "famous person" in an advert, who shares tips.
- An app or site you were sent to by a link.
- You can see your profits, but must pay a fee to take them out.

**How to check in Singapore**

1. Look the firm up in the MAS Financial Institutions Directory.
2. Look at the MAS Investor Alert List. It isn't complete, so a missing name doesn't mean a firm is \
safe.
3. If unsure, call the ScamShield helpline at 1799.""",
        (
            "Feelings are the most expensive part of investing.",
            "High returns without risk don't exist.",
            "Check the MAS directory before sending money.",
        ),
        "Someone offers 5% a month, guaranteed, if you join today. What is this?",
        ("A good deal, if it is guaranteed", "Very likely a scam", "A normal savings account"),
        1,
        "High, guaranteed and urgent are three warning signs in one sentence.",
        sources=(
            ("MAS Financial Institutions Directory", "https://www.mas.gov.sg/directories"),
            ("MAS Investor Alert List", "https://www.mas.gov.sg/ial"),
            ("ScamShield", "https://www.scamshield.gov.sg"),
        ),
    ),
)
