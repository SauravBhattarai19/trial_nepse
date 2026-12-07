# nepse-data

nepse-data is the collection of all the datasets (from past to present) of various companies listed in the Nepal Stock Market. This repository is built for the students and people who want to perform analysis on Nepal Stock Market using historical (& current) data.

## Data

The data can be found in the [data/company-wise](https://github.com/Aabishkar2/nepse-data/tree/main/data/company-wise) folder, one CSV per company, named by its trading symbol. For example: in `NMB.csv` you can find all the data of NMB Bank Limited sorted in ascending order (date-wise).

The repository currently includes data for around 370 companies, with history going back as far as 1995. Feel free to create an issue if you want data of any particular company urgently.

Each CSV has the following columns:

| Column | Description |
| --- | --- |
| `published_date` | Trading date (`YYYY-MM-DD`) |
| `open` | Opening price |
| `high` | Day's high |
| `low` | Day's low |
| `close` | Closing price |
| `per_change` | Percentage change from the previous close (`nan` for the first row of a series) |
| `traded_quantity` | Number of shares traded |
| `traded_amount` | Total turnover for the day |
| `status` | Derived: `1` if close > open, `-1` if open > close, `0` if equal |

The Github Actions updates the data on an almost daily basis so that the datasets available here are up to date.

## Code

The code through which the data were/are being collected resides in the [src/](https://github.com/Aabishkar2/nepse-data/tree/main/src) folder. The code runs on Python 3.11 (what the GitHub Actions workflows use) and the required libraries are listed in `src/requirements.txt`.

If you want to collect the datasets by yourself then you can run the following commands.

Firstly, Just make sure you have `python3` installed 😉. If not please find python3 installation procedure over [here](https://www.python.org/downloads/)

```bash
# go into the src folder -- the scrapers must be run from here
cd src

# install requirements
pip3 install -r requirements.txt

# refresh the symbol -> company-id map from the live site
# (run this before a backfill so newly listed companies are picked up)
python3 discoverCompanies.py

# for historical data collection
# this only seeds companies that don't have a CSV yet -- existing files are left alone
python3 allDataScrapper.py

# optional -- for daily data updates
python3 dailyDataScrapper.py
```

A few things worth knowing:

- All three scripts import using paths relative to `src/`, so they only work when run from inside that directory.
- `discoverCompanies.py` regenerates `src/constants/companyIdMap.py`. That file is generated — don't hand-edit it. It merges with the existing map, so delisted companies are never dropped.
- `allDataScrapper.py` skips any symbol that already has a CSV, so re-running it won't clobber or duplicate existing data.
- `dailyDataScrapper.py` only appends to CSVs that already exist and is idempotent — running it twice in a day won't add a duplicate row.

The code that updates data on a daily basis resides in the `.github/workflows` directory and runs on Github Actions as a CRON job. The workflow runs 5 times every day (Sunday to Friday), starting at 15:15 Nepal time right after the market closes, so that if the data collection is missed the first time then it will work the second time and so on. A later run also refreshes today's row if the prices on the site changed.

## The NEPSE Plan (GitHub Pages)

**Live: https://sauravbhattarai19.github.io/trial_nepse/**

A daily plan for a mid-term investor: someone who holds shares for one to
three months and wants two answers every evening. **How much of my money
should be in shares right now?** and **which shares?** Everything is rebuilt
after each trading day from the data in this repository.

| Page | What it shows |
|---|---|
| **Today** | the market stance (0%, 33%, 67% or 100% in shares) with the three money-flow readings behind it and what would change it; what to do at the next open; the market in six numbers; the model portfolio (10 slots, buy price, stop, score now); the best-rated shares with the reasons behind each score |
| **My portfolio** | enter what you own (kept in your browser only): for each holding sell / hold, its trailing stop, score and rating, how much to keep in shares at today's stance, and which shares fill your empty slots. Choose your setup (10 or 5 slots, at most 2 per sector or any sector) next to a table of what each setup did, from 1 Jan 2017 and restarted every quarter of 2017–2019. Export/import as a file |
| **Stocks** | every rated share in one sortable table: score, rating (Buy / Hold / Sell / Not rated), returns, distance from the 1-year high, turnover; filter by sector or rating |
| **Stock** | candlesticks with 50/200-day averages, volume, the model portfolio's buys and sells and its stop; the score's history; why it scores what it does; the plan's past trades in it. Chart tools: reset, zoom, log scale, horizontal and trend lines, snapshot, full screen |
| **Market** | NEPSE with the stance, the 10/15/20-session money flow with its 45%/55% lines, % of shares above their 50-day average; a sector table (tap a sector to list its shares) |
| **Track record** | what Rs 1 lakh became under the plan, with the same picks always invested and in the NEPSE index; year by year; every trade; whether the stance and the score really worked; the live record (what the plan said each day, saved as it happened) |
| **How it works** | the rules in plain words, how they were chosen, what to keep in mind |

### The rules

`scripts/invest.py` is the whole engine; `scripts/build_site.py` runs it and
writes the site's data.

1. **How much to invest: the market stance.** *Money flow* is the share of
   NEPSE's turnover that went into shares that closed up rather than down,
   over the last 10, 15 and 20 sessions. Each reading turns **bullish above
   55%** and **bearish below 45%**; in between it keeps its last state, so it
   doesn't flip-flop. Invest one third for each bullish reading: 0%, 33%, 67%
   or 100%.
2. **Which shares: the score (0–100).** Shares are rated once they have 250
   sessions of history, traded in the last week and trade at least Rs 10 lakh
   a day (median; the least-traded quarter is left out). The score is the rank
   of the average of two ranks: four plain readings (12-month trend skipping
   the last month, sector strength, 50-day buying pressure, and size: smaller
   shares have done better here) and a gradient-boosted tree model
   (scikit-learn) that ranks the next 60 sessions' return from 27
   price/turnover readings and 6 market readings. The model is refit **every
   quarter, walk-forward**: each quarter is scored by a model trained only on
   outcomes known before it (65-session gap), and today's scores come from the
   same quarterly model, so the track record and today's list are made the
   same way. The score averages the last four weekly readings (about a month),
   so ratings don't flip from week to week. **Buy ≥ 80, Hold 50–79, Sell < 50.**
3. **When to buy and sell: the model portfolio.** 10 slots of 10%, at most 2
   shares per sector. Fill empty slots with the highest-scored Buy shares.
   Every 20 sessions sell holdings rated Sell. Sell any share whose close falls
   15% under its highest close since buying. When the stance drops, sell the
   lowest-scored holdings first; when it rises, buy the top-rated.

Decisions are made at the close and traded at the next session's open
(at the close before 2018-02-19, when the stored open is not a real open),
at 0.5% cost per buy or sell. Prices are adjusted for bonus and rights shares.

### Track record (1 Jan 2017 – 4 Dec 2026, out of sample)

| | Yearly growth | Worst fall | Rs 1 lakh became |
|---|---|---|---|
| **The plan** | **21.8%** | **−23.8%** | Rs 7.02 lakh |
| Same picks, always fully invested | 12.9% | −53.2% | Rs 3.32 lakh |
| NEPSE index | 6.0% | −43.3% | Rs 1.78 lakh |

- **Timing is the main source of the gain.** With the stance at 100% NEPSE
  rose 2.5% on average over the next 20 sessions (up 58% of the time); with
  it at 0% it rose 0.1%. The stance doesn't call tops and bottoms; it keeps
  you out of most of the long falls (2016–2020, 2021–2023). The plan is in
  shares about half the time and changes the stance about 20 times a year.
- **The score's edge is real but modest.** Shares rated Buy beat the average
  rated share over the next 60 sessions 52% of the time, by +2.6% on average;
  shares rated Sell only 42% of the time (−1.1%). The rank correlation was
  0.07 on average and negative in 2017, 2020 and 2025.
- **It is wrong often.** 46% of the 462 trades made money; winners averaged
  +17.9%, losers −5.5%. Typical hold: 20 sessions.
- **Recent years are weaker.** 2017–2021: 33.6% a year; 2022 – now: 10.9% a
  year (NEPSE 11.6% and 0.2% a year over the same stretches). 2025 was flat and 2026
  is slightly down so far, behind always-invested in both.
- **Not counted:** cash dividends and interest on idle cash (both would add),
  capital-gains tax (7.5% for individuals on holdings under a year; would
  subtract). Survivorship: only about 23 delisted shares are in the data.

`data/plan-log.csv` records what the plan said each day (stance, money flow,
holdings, orders, top 10), upserting only the latest day: a live record that
hindsight can't touch. The site's *Track record* page shows it.

### How the rules were chosen

The study (2013 – Nov 2026, walk-forward, next-open prices, costs included)
compared market-timing rules (money flow, breadth, moving averages, the
McClellan oscillator), stock rankings (15 textbook methods, models with
20/60/120-session targets), Elliott-wave counts and portfolio rules. What held
up:

- **Timing by money flow** raised the return and roughly halved the worst
  fall for every way of picking shares we tried. Slower windows (20/40/60
  sessions) fell much further (−37% to −43%).
- **No single reading picks winners reliably on NEPSE**: momentum worked in
  2013–2016 and stopped after 2018; low volatility helps in falls and hurts in
  rallies. Blending plain readings with a model that knows the market's state
  was steadier than any one of them. Quarterly refits ranked better than
  yearly ones, and smoothing the score over a month raised the plan from
  18.2% to 21.8% a year by cutting churn.
- **Dropped:** Elliott waves, moving-average crossovers and most chart
  patterns did not beat the average share out of sample; holds under a month
  lost their edge to costs.

`python scripts/plan_study.py` re-checks the choices by moving one rule at a
time (about 3 minutes; prints a report, writes nothing):

| Change one rule (all else as the plan) | Yearly growth | Worst fall | 2017–21 | 2022 – now |
|---|---|---|---|---|
| **The plan as it is** | **21.8%** | **−23.8%** | **33.6%** | **10.9%** |
| Always fully invested (no stance) | 12.9% | −53.2% | 18.7% | 6.9% |
| Money-flow band 53% / 47% | 22.0% | −20.0% | 31.0% | 13.5% |
| Money-flow band 58% / 42% | 21.7% | −27.2% | 31.1% | 13.0% |
| Faster windows 5/10/15 sessions | 18.9% | −23.3% | 29.3% | 9.3% |
| Slower windows 20/40/60 sessions | 13.6% | −41.3% | 22.3% | 5.5% |
| Score = the four readings only | 16.2% | −38.2% | 30.0% | 3.6% |
| Score = the model only | 13.1% | −24.1% | 19.4% | 7.2% |
| Score not smoothed / smoothed over 8 weeks | 18.2% / 18.7% | −26.3% / −25.4% | 28.1% / 27.7% | 9.0% / 10.1% |
| Trailing stop 10% / 20% / none | 18.3% / 20.7% / 19.7% | −22.2% / −23.3% / −24.0% | | |
| Review every 10 / 40 sessions | 21.5% / 20.9% | −22.1% / −23.8% | | |
| Buy at score ≥ 70 / ≥ 90 | 21.2% / 18.5% | −24.0% / −21.5% | | |
| 5 slots of 20% | 26.0% | −22.1% | 35.0% | 17.4% |
| 15 slots | 17.0% | −17.6% | 24.6% | 9.8% |
| No sector limit | 27.8% | −23.2% | 37.4% | 18.9% |
| At most 1 per sector | 17.0% | −17.5% | 25.3% | 9.4% |
| Cost 1% per buy or sell (double) | 16.1% | −28.3% | 27.4% | 5.8% |

Reading it: the stance settings sit in a flat region (any 10/15/20 band gives
about 22%; only slower windows clearly hurt), and both halves of the period
agree. The score needs both halves of its blend. The one-month smoothing is
the most fitted choice: no smoothing and two months both gave about 18–19%.
The two rules that *cost* return are the diversification rules: 5 slots or no
sector limit did better in both halves with a similar worst fall. The plan
keeps 10 slots and at most 2 per sector on purpose, because a concentrated
book's result rests on a few shares or one sector; it was not re-tuned to the
best row of this table (that would be hindsight).

### Build it yourself

```bash
pip install -r scripts/requirements.txt
python scripts/build_site.py            # ~1 min: writes _site/ (add --log to record today's plan)
python -m http.server -d _site          # open http://localhost:8000
```

The site is rebuilt and deployed by `.github/workflows/update-breadth-chart.yml`
every time the daily price scraper finishes. `data-freshness-check` runs twice
each evening: if ShareSansar shows a newer trading day than the data here, it
re-runs the scraper and opens a GitHub issue (label `data-alarm`), then closes
it once the data catches up. The page warns when the data is more than four
days old.

**One-time setup:** in the repository's *Settings → Pages*, set **Source** to
**GitHub Actions**. After that, deployments are automatic.

The earlier analysis site (breadth backtester, AI screener, Elliott-wave deep
research) was replaced by this plan in Dec 2026; its forward-test logs are kept
unchanged in `data/archive/`, and its code is in the git history.

This is a rules-based study of past prices and turnover, not investment
advice. It doesn't see earnings, dividends, news, interest rates or NRB policy.

## Market breadth (advancers/decliners, AD Line, NEPSE index)

This fork adds a market-breadth pipeline on top of the company-wise data above.
It runs via `.github/workflows/update-breadth-chart.yml` each time the main
data-collection workflow finishes, and produces:

- `data/market-breadth.csv` — one row per trading day: `advancers`, `decliners`,
  `unchanged`, `total_traded`, counted from every company-wise CSV.
- `data/nepse-index.csv` — the NEPSE index's own daily `open/high/low/close`,
  pulled separately from ShareSansar's index history (index_id 12), back to
  1997-07-20. This is the overall market index, not any single company's price.
- `data/combined.csv` — the two merged, plus `net_advances` (advancers −
  decliners), `ad_line` (cumulative net_advances since 1995 — the classic
  Advance/Decline Line), and 5-day/7-day moving averages of both the AD line
  and the NEPSE close.
- `charts/ad_line_recent.png` — last 250 trading days (AD line rebased to 0 at
  the window start, so short-term moves are visible against a ~30-year-old
  cumulative total).
- `charts/ad_line_full.png` — the full history.

![NEPSE market breadth, recent](charts/ad_line_recent.png)

Scripts live in `scripts/` and run in order: `fetch_nepse_index.py` →
`build_breadth.py` → `build_combined.py` → `plot_chart.py`.

## Contributing

Pull requests are welcome. Please open an issue first to discuss what you would like to change.

Things you can consider doing:

- Github action to update data on a daily basis on Kaggle
- Date-wise Collection of data from past to present

## License

[MIT](https://choosealicense.com/licenses/mit/)
