# Luck or Skill

Learn how money and investing work, then learn to question every number you are shown, including mine.

I built an app that scores stocks out of ten. Then I tested it. On about 9,200 past scores it got the direction right 55% of the time. Just saying "up" every time got 60%. So this became a project about financial literacy instead: how money works, and how to tell evidence from confidence.

**For education only.** It is not financial advice, it never tells you what to buy, and it can't place orders. It runs on your own computer.

![The Learn page, with 15 lessons in three parts](docs/images/learn.png)

## What you can do

| Page | What it teaches |
|---|---|
| **Learn** | 15 short lessons with things to try: saving, debt, inflation, shares, risk, scams, and how to judge a claim |
| **Beat the score** | You see a real past chart with its name hidden. Higher or lower a month later? Play against the score, a coin, and always saying "up" |
| **What if?** | Change inflation, jobs or interest rates, and see what markets did in similar times since 1962 |
| **Report card** | Whether the score works. So far it isn't proven |
| Watchlist, Stock, News, Economy | Public data about stocks you choose, in plain words |

![A room of coin flippers: about 55 in 1,000 get 8 or more out of 10 by luck](docs/images/luck.png)

## Run it

You need about 3 GB of space. Nothing here costs money.

1. Install [uv](https://docs.astral.sh/uv/getting-started/installation/), which sets up Python for you.
2. On this page, press **Code**, then **Download ZIP**, and unzip it.
3. Open a terminal in the unzipped folder.
4. Run `uv sync`. This takes a few minutes the first time.
5. Run `uv run luck-or-skill dashboard`. Your browser opens the **Learn** page, which is ready at once.
6. For **Beat the score** and the **Report card**, first run `uv run luck-or-skill backfill` once. It works out past scores and takes about 5 minutes.

If step 4 complains about `torch` on Windows, you may have a 32-bit Python. Run `uv sync --python cpython-3.12-windows-x86_64-none` instead.

Optional: copy `.env.example` to `.env` and add a free [Finnhub](https://finnhub.io/register) key for live US prices and more news, or an `ANTHROPIC_API_KEY` for a written bull and bear debate, which costs money per use. Never share your `.env` file.

The Watchlist page downloads a language model of about 0.4 GB the first time, for reading headlines.

## How the score was tested

- Six stocks, ten years, about 9,200 scores that clearly leaned one way. Each was compared with the price 20 trading days later.
- Only the trend and volume parts could be tested, because past news and options data aren't free.
- The stocks were picked knowing how they had done, so companies that failed are missing. That flatters every result.
- These are my numbers from 31 December 2026. Yours will differ with your own list and date.

[SCORING.md](SCORING.md) gives the reason for every threshold.

## Commands

| Command | What it does |
|---|---|
| `uv run luck-or-skill report NVDA` | The full overview of one stock |
| `uv run luck-or-skill scan` | Scores the whole watchlist |
| `uv run luck-or-skill add KO` / `remove KO` | Changes the watchlist |
| `uv run luck-or-skill economy` | Latest official figures |
| `uv run pytest` | Runs the tests |

Settings are in `config.yaml`.

## Good to know

- **Built with [Claude](https://claude.com/claude-code).** I set the rules and checked the results. Claude wrote the code.
- **Data:** prices come from Yahoo through yfinance, for personal use only. Your copy fetches its own. Economic figures come from US government agencies. The headline model (FinBERT) is for non-commercial use.
- **Don't host it as a public site as it is.** That would need licensed data, and possibly a licence for giving financial advice.
