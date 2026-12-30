"""Plain explanations of what each move usually means. General knowledge, not advice."""

from __future__ import annotations

from dataclasses import dataclass

SHOPPER, BORROWER, SAVER, INVESTOR = "Shoppers", "Borrowers", "Savers", "Investors"


@dataclass(frozen=True)
class Story:
    steps: tuple[str, ...]  # how one thing can lead to the next
    bull: str  # why the market might like it
    bear: str  # why it might not
    people: dict[str, str]


UP, DOWN = 1, -1
STORIES: dict[tuple[str, int], Story] = {
    ("cpi", DOWN): Story(
        steps=(
            "Prices rise more slowly",
            "The Fed has less reason to keep rates high",
            "Borrowing can get cheaper",
            "Future profits are worth more today",
        ),
        bull="Lower inflation gives the Fed room to cut rates. Companies whose profits lie far in "
        "the future, such as many tech firms, tend to gain most from that.",
        bear="Inflation can also fall because people have stopped spending. Then company profits "
        "fall too, and lower rates arrive too late to help.",
        people={
            SHOPPER: "Prices still rise, only more slowly. They rarely go back down.",
            BORROWER: "New loans may get cheaper if the Fed cuts rates.",
            SAVER: "Interest on savings may fall, but money keeps its value better.",
            INVESTOR: "Good for shares and bonds if the economy stays healthy.",
        },
    ),
    ("cpi", UP): Story(
        steps=(
            "Prices rise faster",
            "The Fed may keep rates high, or raise them",
            "Borrowing costs more",
            "Future profits are worth less today",
        ),
        bull="A small rise can simply mean that people are spending and the economy is strong. "
        "Companies that can raise their own prices may keep their profits.",
        bear="Higher inflation pushes the Fed towards higher rates. Shares and bonds often fall "
        "together, as they did in 2022.",
        people={
            SHOPPER: "The same money buys less, most of all if pay doesn't keep up.",
            BORROWER: "Home and car loans may cost more. Fixed-rate loans don't change.",
            SAVER: "Interest may rise, but cash loses value if prices rise faster.",
            INVESTOR: "Hard on bonds and on shares with high prices against their profits.",
        },
    ),
    ("ppi", DOWN): Story(
        steps=(
            "Producers pay and charge less",
            "Making goods costs less",
            "Shop prices may ease later",
            "The Fed has less reason to keep rates high",
        ),
        bull="Cheaper materials can lift profits, and they hint that shop prices may ease next.",
        bear="Producers also cut prices when orders dry up. That is a sign of a weak economy.",
        people={
            SHOPPER: "Shop prices may ease, though often months later and only in part.",
            BORROWER: "Little direct effect, unless it leads the Fed to cut rates.",
            SAVER: "Little direct effect.",
            INVESTOR: "Helps companies that buy materials and hurts those that sell them.",
        },
    ),
    ("ppi", UP): Story(
        steps=(
            "Producers pay and charge more",
            "Companies earn less, or raise their own prices",
            "Shop prices may follow",
            "The Fed may keep rates high",
        ),
        bull="Energy and mining companies can earn more when the prices they charge go up.",
        bear="Companies that can't pass on higher costs earn less. Inflation in shops may follow.",
        people={
            SHOPPER: "Shop prices may rise in the months ahead.",
            BORROWER: "Rates may stay higher for longer.",
            SAVER: "Little direct effect.",
            INVESTOR: "Watch which companies can raise prices without losing customers.",
        },
    ),
    ("gdp", UP): Story(
        steps=(
            "The economy grows faster",
            "People and companies spend more",
            "Company profits tend to rise",
            "Rates may stay higher",
        ),
        bull="More spending usually means more profit. Of the figures tested here, growth had one "
        "of the clearest links with the market.",
        bear="Growth that is too hot can push prices up, which keeps the Fed from cutting rates.",
        people={
            SHOPPER: "Jobs and pay rises are easier to find.",
            BORROWER: "Rates may stay higher, but incomes are safer.",
            SAVER: "Interest rates may hold up.",
            INVESTOR: "Often good for banks, factories, travel and shops.",
        },
    ),
    ("gdp", DOWN): Story(
        steps=(
            "The economy grows more slowly, or shrinks",
            "People and companies spend less",
            "Company profits tend to fall",
            "The Fed may cut rates to help",
        ),
        bull="Markets look ahead. They have often started to recover while the news was still bad, "
        "especially once rate cuts began.",
        bear="Falling spending means falling profits. The largest drops in share prices have often "
        "come around recessions.",
        people={
            SHOPPER: "Jobs feel less safe, so many people spend less.",
            BORROWER: "Rates may fall, but banks get pickier about lending.",
            SAVER: "Interest rates may fall.",
            INVESTOR: "Companies selling everyday needs tend to hold up better than luxuries.",
        },
    ),
    ("unemployment", UP): Story(
        steps=(
            "More people are out of work",
            "Households spend less",
            "Company profits tend to fall",
            "The Fed may cut rates to help",
        ),
        bull="Weak jobs data makes rate cuts more likely, and shares sometimes rise on bad news.",
        bear="When unemployment starts climbing quickly, a recession has often already begun.",
        people={
            SHOPPER: "Jobs are harder to find and pay rises are smaller.",
            BORROWER: "Rates may fall, but losing a job makes any loan harder to repay.",
            SAVER: "Rainy-day savings matter more, while interest may fall.",
            INVESTOR: "Expect larger swings. Profits at shops and banks can suffer first.",
        },
    ),
    ("unemployment", DOWN): Story(
        steps=(
            "More people have jobs",
            "Households spend more",
            "Company profits tend to rise",
            "Pay may rise, and prices with it",
        ),
        bull="People with jobs spend, and that spending becomes company profit.",
        bear="Few spare workers can mean fast pay rises, higher prices and a Fed that keeps rates "
        "high.",
        people={
            SHOPPER: "Jobs are easier to find and pay may rise faster.",
            BORROWER: "Incomes are safer, though rates may stay high.",
            SAVER: "Interest rates may hold up.",
            INVESTOR: "Good for spending, but watch what it does to rates.",
        },
    ),
    ("fed", DOWN): Story(
        steps=(
            "The Fed cuts its rate",
            "Loans get cheaper",
            "People and companies can spend more",
            "Shares look better against cash",
        ),
        bull="A cut while the economy is healthy has often been good for shares.",
        bear="The Fed also cuts because something is going wrong. In 2001 and 2008 it cut quickly "
        "and shares still fell.",
        people={
            SHOPPER: "Credit gets a little cheaper over time.",
            BORROWER: "New and floating-rate loans usually get cheaper.",
            SAVER: "Savings accounts and fixed deposits pay less.",
            INVESTOR: "The reason for the cut matters more than the cut.",
        },
    ),
    ("fed", UP): Story(
        steps=(
            "The Fed raises its rate",
            "Loans cost more",
            "People and companies spend less",
            "Cash looks better against shares",
        ),
        bull="The Fed raises rates when the economy is strong, and profits can keep growing.",
        bear="Higher rates slow spending and make future profits worth less today. Fast rises, as "
        "in 2022, have hit shares hard.",
        people={
            SHOPPER: "Credit costs more. Price rises may slow later.",
            BORROWER: "New and floating-rate loans usually cost more.",
            SAVER: "Savings accounts and fixed deposits pay more.",
            INVESTOR: "Companies with large debts or no profits yet tend to feel it most.",
        },
    ),
    ("yield_10", UP): Story(
        steps=(
            "Lending to the US government pays more",
            "Home and company loans cost more",
            "Safe bonds compete with shares",
            "Future profits are worth less today",
        ),
        bull="Yields can rise because investors expect faster growth, which also lifts profits.",
        bear="Investors ask more of shares when safe bonds pay more. Highly priced tech shares "
        "tend to feel it most.",
        people={
            SHOPPER: "Little direct effect.",
            BORROWER: "Fixed-rate home loans tend to cost more, in the US above all.",
            SAVER: "New bonds pay more. Bonds you already own fall in price.",
            INVESTOR: "Hard on bonds you hold and on highly priced shares.",
        },
    ),
    ("yield_10", DOWN): Story(
        steps=(
            "Lending to the US government pays less",
            "Home and company loans get cheaper",
            "Shares look better against bonds",
            "Future profits are worth more today",
        ),
        bull="Cheaper borrowing helps, and investors will pay more for future profits.",
        bear="Yields often drop when investors are scared and rush into safe bonds.",
        people={
            SHOPPER: "Little direct effect.",
            BORROWER: "Fixed-rate home loans tend to get cheaper, in the US above all.",
            SAVER: "New bonds pay less. Bonds you already own rise in price.",
            INVESTOR: "Good for bonds you hold. For shares, it depends on why yields fell.",
        },
    ),
}

# Ready-made examples: how far each figure moves from today, or where it ends up.
PRESETS: dict[str, dict[str, tuple[str, float]]] = {
    "Inflation cools to 2%": {"cpi": ("to", 2.0)},
    "Inflation jumps 2 points": {"cpi": ("by", 2.0)},
    "Fed cuts 1 point": {"fed": ("by", -1.0)},
    "Fed raises 1 point": {"fed": ("by", 1.0)},
    "Recession": {"gdp": ("to", -2.0), "unemployment": ("by", 2.0), "fed": ("by", -1.5)},
    "Boom": {"gdp": ("to", 6.0), "unemployment": ("by", -0.5)},
}


def story(key: str, start: float, end: float) -> Story:
    return STORIES[(key, UP if end > start else DOWN)]


def where(key: str, value: float) -> str:
    """Whether a level is high or low, in a few words."""
    for limit, text in PLACES[key]:
        if value < limit:
            return text
    return PLACES[key][-1][1]


PLACES: dict[str, list[tuple[float, str]]] = {
    "cpi": [
        (0, "prices are falling"),
        (1.5, "very low"),
        (2.5, "near the 2% most central banks aim for"),
        (4, "above the 2% most central banks aim for"),
        (7, "high"),
        (99, "very high, like the 1970s or 2022"),
    ],
    "ppi": [
        (0, "producers are charging less than a year ago"),
        (3, "calm"),
        (6, "raised"),
        (99, "high"),
    ],
    "gdp": [
        (0, "the economy is shrinking"),
        (1.5, "slow"),
        (3.5, "healthy"),
        (99, "fast"),
    ],
    "unemployment": [
        (4, "very low"),
        (5.5, "normal"),
        (8, "high"),
        (99, "very high, as in deep recessions"),
    ],
    "fed": [
        (1, "very low"),
        (3, "low to normal"),
        (5.5, "fairly high by recent standards"),
        (99, "very high"),
    ],
    "yield_10": [
        (2, "very low"),
        (4, "low to normal"),
        (6, "fairly high by recent standards"),
        (99, "very high"),
    ],
}
