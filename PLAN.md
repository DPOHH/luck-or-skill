# Luck or Skill: Phase 0 plan

Personal research tool · not financial advice. Analysis only: no orders, no broker connection, no paper trading.

Vendor limits and prices below were read from the vendors' own pages on 18 Dec 2026, unless marked otherwise.

## 1. Decisions needed before Phase 1

Checking the sources turned up three problems with the original spec. Saying "next" accepts the recommended option for each.

| # | Problem | Recommended | Alternative |
|---|---|---|---|
| D1 | **Alpha Vantage NEWS_SENTIMENT is no longer free.** Its documentation now marks it "Premium" (from $49.99/month). The free 25 requests/day don't cover it. | Build the plug-in but leave it off. Finnhub supplies US headlines and FinBERT scores all of them locally, for free. | Pay for Alpha Vantage Premium. |
| D2 | **Finnhub company news covers North American companies only**, so D05.SI has no news source. | Use yfinance's news feed for `.SI` tickers. yfinance is already on your list, but only for prices and options, so this needs your OK. | Show D05.SI news as missing (neutral 5). |
| D3 | **The spec treats Risk in two ways.** The overview says it is "never a buy/sell input"; the scoring model lists it as an equally weighted factor. | Show Risk as its own 1–10 score and let it set the confidence label, with no weight in the overall score. | Give it 20% of the overall score (`risk.mode: weighted`). |

**Added after Phase 3 (approved):** yfinance is also the backup for US news when Finnhub is unavailable. The app asks for up to 200 headlines. Yahoo sends about 130 for a busy ticker, which can still cover less than a day.

**Added after Phase 5 (you asked for CPI, PPI, inflation and GDP):** official figures come straight from BLS, BEA, the New York Fed, the US Treasury and Singapore's Department of Statistics. All are free and need no key. FRED was left out because its terms don't allow saved copies, and the app saves everything it downloads. US retail sales need a free Census Bureau key, so they aren't included.

**Added after Phase 5 (you asked for these too):**

- **Adding stocks:** the Watchlist page searches US and Singapore listings through yfinance. `config.yaml` holds the starting list; additions and removals are saved in the database, up to 25 tickers.
- **What if?:** type in another inflation, growth, jobs or interest rate figure and see what markets did in similar times. SCORING.md section 11 explains the method and its test results.
- **Learn** (the first page): fifteen lessons in three parts, a dictionary and a guide to the site.
- **Finer labels and signs:** "Neutral / wait" became Leaning positive, Mixed and Leaning negative. The Watchlist page shows which way seven aspects point (SCORING.md section 12).
- **New look:** a soft colour theme in `.streamlit/config.toml`, reading tiles with explanations, and full tables one click away.

Two smaller changes follow from the sources:

- **D05.SI chart:** SGX isn't on TradingView's list of markets available in widgets. US tickers get the TradingView widget; `.SI` tickers get our own price chart drawn from yfinance bars.
- **Finnhub can't back up price history:** its candles endpoint is premium. If yfinance is down, we show the last cached bars with their date, or mark the factor missing.

## 2. Sign-ups

| Service | Needed? | Cost | Card? | What you get | Link |
|---|---|---|---|---|---|
| yfinance | Yes | Free | No | No account or key. Yahoo data, for personal use only. | [PyPI](https://pypi.org/project/yfinance/) |
| Finnhub | Yes | Free | No | 60 calls/min (30/second cap), real-time US quotes, 1 year of company news, personal-use licence | [Register](https://finnhub.io/register) |
| FinBERT | Yes | Free | No | Model download of roughly 0.4 GB plus PyTorch. Non-commercial licence. | [Model page](https://huggingface.co/ProsusAI/finbert) |
| TradingView widget | Yes | Free | No | Delayed US chart. Copying the embed code from their site needs a free account. | [Widget](https://www.tradingview.com/widget-docs/widgets/charts/advanced-chart/) |
| Claude API | Optional | Pay as you go, $5 minimum | **Yes** | The bull / bear / risk text. No key means rules-only output. | [Console](https://platform.claude.com/) |
| Telegram | Optional | Free | No | Bot token from @BotFather, used in Phase 6 | [Bot docs](https://core.telegram.org/bots) |
| Alpha Vantage | Off | $49.99+/month for news | **Yes** | See D1 | [Premium](https://www.alphavantage.co/premium/) |
| Unusual Whales | Off | $99, $150 or $375/month | **Yes** | Flow alerts, gamma exposure, dark pool. I haven't checked which plan includes which. | [API pricing](https://unusualwhales.com/pricing?product=api) |

**To start Phase 1 you need only a Finnhub key.** Everything else can wait.

### Claude API cost estimate

Assumes 5 tickers, one run per trading day (21 a month) and about 9,000 input and 4,500 output tokens per ticker across the three roles. The token counts are my assumption; Phase 3 will log the real ones.

| `ANTHROPIC_MODEL` | Price per 1M tokens (in / out) | Estimated monthly cost |
|---|---|---|
| `claude-opus-5-5` (used if left blank) | $4 / $20 | about $13 |
| `claude-sonnet-5-5` | $2 / $10 | about $7 |
| `claude-haiku-5-5` | $0.10 / $0.50 | about $0.35 |

Claude Max, Ultra and Team plans include monthly API credits that you claim separately.

## 3. This computer

- **uv is not installed.** Install it with the command in section 8.
- **Your Python 3.12 is the 32-bit build.** PyTorch doesn't support 32-bit Windows, so uv will download its own 64-bit Python 3.12 for this project. Your existing Python stays as it is.
- 32 GB of RAM and 16 CPU threads are ample for running FinBERT without a graphics card.

## 4. How the data is handled

- **Scores use completed daily bars only.** A half-finished day makes volume look falsely low. The live price appears in the Price panel but doesn't move the score.
- **Highs and lows use split-adjusted prices without dividend adjustment.** Dividend adjustment lowers old prices and would give a wrong all-time low. Report-card returns do include dividends.
- **Best time to run: about 07:00 Singapore time, Tuesday to Saturday.** The US session is over by then (04:00 or 05:00, depending on daylight saving).
- **Implied volatility is calculated here, not taken from Yahoo.** Phase 1 confirmed that Yahoo's bids, asks and IV are blank or meaningless when the US market is closed. Phase 2 calculates IV from option prices and skips stale ones.
- **Bad ticks are left out of highs and lows.** Yahoo has some, such as a S$0.245 low for D05.SI on 25 May 2007. The report names the dates it ignored.
- **IV history builds only on days you run the tool.** There is no free source for past values.
- **Official figures refresh by the release calendar**, so a new CPI or GDP number shows soon after it is published.
- **Rate limits are shared** between the CLI and dashboard through SQLite. Finnhub is capped at 50 calls/min. yfinance publishes no limit, so I cap it at 1 request/second. HTTP 429 triggers exponential backoff, then the last cached value with its time.
- **DELAYED badge:** everything from yfinance and TradingView gets one. Finnhub US quotes don't.

### AI guardrails

1. The AI sees only computed metrics and numbered headlines. Headlines are treated as untrusted text, never as instructions.
2. Replies must follow a fixed format. Every headline it cites must exist in the input.
3. Code checks every number in the reply against the input. One failure means one retry; a second means rules-only output.
4. Code limits the News adjustment to ±1. The rules score and adjusted score are both stored and shown.
5. Wording that tells you to buy or sell is rejected.

## 5. Folder tree

```text
luck-or-skill/
├── pyproject.toml            uv project, Python 3.12
├── config.yaml               watchlist, vendors, weights, thresholds
├── .env                      your keys (gitignored)
├── .env.example              same names, blank values
├── .gitignore
├── PLAN.md  SCORING.md  README.md
├── .streamlit/config.toml    dashboard reachable from this computer only
├── src/luck_or_skill/
│   ├── cli.py                report, scan, backfill, dashboard
│   ├── config.py             loads and validates config.yaml and .env
│   ├── models.py             typed results with source, as-of time, delayed flag
│   ├── pipeline.py           fetch → indicators → scores → overview
│   ├── data/
│   │   ├── base.py           provider interfaces
│   │   ├── registry.py       picks vendors from config.yaml
│   │   ├── cache.py          SQLite cache and TTLs
│   │   ├── ratelimit.py      shared limits and backoff
│   │   └── providers/        yfinance, finnhub, alphavantage*, unusual_whales*
│   ├── indicators/           price, trend, volume, pressure, options, risk
│   ├── scoring/              technical, volume, options, news, risk, overall, explain
│   ├── news/                 dedupe, finbert, event tags, summary
│   ├── ai/                   prompts, debate, validation
│   ├── storage/              daily scores, IV history
│   ├── outlook.py            levels, range, backdrop and fair value; never part of the score
│   ├── economy/              official figures, release dates and announcements
│   ├── report_card/          partial backfill, later returns, score buckets
│   ├── render/markdown.py    CLI output, and the panel text the dashboard shows
│   ├── ui/                   dashboard pages and charts
│   └── alerts/telegram.py    Phase 6
├── app/
│   └── main.py               page menu
├── research/                 repeats the tests quoted in SCORING.md
├── tests/
│   ├── fixtures/             saved vendor responses, so tests run offline
│   ├── reference/            hand-worked and TA-Lib reference values
│   └── unit/  integration/
└── data/luck-or-skill.db        gitignored
```

\* Paid plug-ins, off by default.

`dashboard` and `backfill` are two commands beyond the `report` and `scan` you listed. Every run saves the day's scores and IV, so the planned `snapshot` command isn't needed.

## 6. config.yaml schema

This is the Phase 0 draft. `config.yaml` is the current version; scoring, AI, report-card and alert settings are added in the phases that use them.

```yaml
watchlist: [NVDA, AAPL, TSLA, SPY, D05.SI]
timezone: Asia/Singapore
horizon_weeks: [2, 8]

providers:                       # vendor per data type; first one that works is used
  history:     [yfinance]
  quote:       {us: [finnhub, yfinance], sgx: [yfinance]}
  intraday:    [yfinance]
  options:     {us: [yfinance], sgx: []}
  news:        {us: [finnhub], sgx: [yfinance]}      # D2
  sentiment:   [finbert]                             # D1
  earnings:    [yfinance]
  paid:
    alphavantage:    {enabled: false}
    unusual_whales:  {enabled: false}

cache_ttl_seconds: {quote: 60, daily_bars: 43200, options: 900, news: 300}

rate_limits:
  finnhub:      {per_minute: 50, per_second: 10}
  yfinance:     {per_second: 1}
  alphavantage: {per_day: 25}
  backoff:      {base_seconds: 2, max_seconds: 120, max_retries: 4}

scoring:
  weights: {technical: 1, volume_pressure: 1, options: 1, news: 1}
  missing_factor_score: 5
  buckets: {strong_min: 8.0, weak_max: 3.0}
  risk: {mode: confidence_only, weight_if_weighted: 1}   # D3
  thresholds: {}                 # overrides for SCORING.md values; empty = defaults

options:
  max_days_to_expiry: 60
  iv_history_min_days: 30
  min_contract_volume: 1000
  index_etfs: [SPY]              # these use the wider index bands
  unusual: {min_volume: 500, min_premium_usd: 250000, min_premium_usd_index: 1000000}

news:
  lookback_days: 7
  half_life_days: 3
  min_articles: 3

ai: {enabled: auto, max_news_adjustment: 1.0}   # auto = on only if a key is set

report_card: {horizons_days: [5, 20, 60], primary: 20, min_samples: 30, benchmark: SPY}

alerts:
  telegram: {enabled: false}
  score_cross: [8.0, 3.0]
  volume_spike: 2.0
  near_ath_pct: 3.0
  negative_news_max: 3.0
```

`.env` names: `FINNHUB_API_KEY`, `ANTHROPIC_API_KEY`, `ANTHROPIC_MODEL`, `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `ALPHAVANTAGE_API_KEY`, `UNUSUAL_WHALES_API_KEY`.

## 7. What to expect from the score

- **"Strong setup" will be rare.** Averaging four factors pulls results towards the middle, and TradingView-style ratings seldom reach their extremes. Phase 5 will show whether the cut-offs need changing, and I'll ask before changing them.
- **D05.SI has a lower ceiling.** With options fixed at 5, its maximum is 8.75. If news is also missing, the maximum is 7.5, so it could never be "Strong".
- **The report card will need time.** Five tickers give few independent samples, and neighbouring days overlap heavily. The page will show sample counts and label any bucket under 30 samples "not enough data".
- **The 20-day return is the main test.** Your 2–8 week horizon is about 10–40 trading days; 5 and 60 days fall outside it and are shown for context.

## 8. Before saying "next"

1. Install uv, then restart the app so it is picked up:

   ```powershell
   winget install --id=astral-sh.uv -e
   ```

2. Register at Finnhub and keep the key ready. In Phase 1 I'll create `.env.example`; you copy it to `.env` and paste the key there yourself. Don't paste keys into chat.
3. Read `SCORING.md` and tell me about any threshold you disagree with.

## 9. Phases

| Phase | Deliverable |
|---|---|
| 1 | Data layer, cache, CLI printing raw metrics |
| 2 | Indicators and scoring, with reference and edge-case tests |
| 3 | News, sentiment and the AI layer |
| 4 | Dashboard: Watchlist and Ticker pages |
| 5 | Score report card and partial backfill |
| 6 | Telegram alerts (optional) |

Each phase ends with tests, a sample output, a status line and a stop.
