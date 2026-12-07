# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A dataset repository of historical price data for ~370 companies listed on the Nepal Stock Exchange (NEPSE), plus the Python scrapers that produce it. The data — not the code — is the product. A GitHub Actions cron keeps it current by appending each trading day's prices.

## Commands

All scrapers run from the `src/` directory and import using paths relative to it (`config.*`, `constants.*`, `utils.*`), so they must be invoked with `src/` as the working directory.

```bash
cd src
pip3 install -r requirements.txt      # Python 3.11 (what CI uses)

python3 discoverCompanies.py          # refresh constants/companyIdMap.py from the live site (do this before a backfill)
python3 allDataScrapper.py            # full historical backfill; seeds ONLY companies missing a CSV (skips existing)
python3 dailyDataScrapper.py          # append today's row to each existing CSV (idempotent)
```

There are no tests, linters configured beyond `black` (listed in requirements), or build step.

## Data layout

`data/company-wise/<SYMBOL>.csv` — one file per company, sorted ascending by date. Columns:

```
published_date,open,high,low,close,per_change,traded_quantity,traded_amount,status
```

`status` is derived, not sourced: `1` = close > open, `-1` = open > close, `0` = equal (see `utils/status.py`). The filename stem (`<SYMBOL>`) is the canonical company symbol and is used as a join key in the daily scraper.

## Architecture

Two scrapers hit two different sharesansar.com surfaces (`constants/url.py`):

1. **`allDataScrapper.py`** — historical backfill. Iterates `companyIdMap` (`constants/companyIdMap.py`), which maps each symbol to sharesansar's **internal numeric company id** (NOT the symbol). For each company it **POSTs** to the DataTables-style JSON endpoint (`company-price-history`), first with `length=1` to read `recordsTotal`, then pages **50 rows at a time**. The endpoint requires a **Laravel CSRF token + session cookie** (`utils/session.py` primes a `requests.Session` by GETting a company page, scraping the `_token`, and reusing the session cookies); `utils/params.py` builds the POST payload. `utils/history.py` handles pagination + turns the JSON into a DataFrame (drops `DT_Row_Index`, reverses to ascending date order, casts numeric columns to float / `status` to int). To avoid clobbering data, it **skips any symbol that already has a CSV** — only missing companies are seeded.

    Two hard-won gotchas: (a) the endpoint moved from GET to **POST** — a GET now returns `405`; (b) a page `length >= 100` is silently rejected (returns `recordsTotal: 0`, empty data), so `PAGE_SIZE` must stay `<= 50`.

    **`discoverCompanies.py`** regenerates `constants/companyIdMap.py` (a generated file — don't hand-edit). It reads the live universe of symbols from `today-share-price`, then for each visits `/company/<symbol>` and scrapes the numeric id from the hidden `<div id="companyid">`. It merges with the existing map (never drops existing/delisted entries) and writes the file sorted by symbol.

2. **`dailyDataScrapper.py`** — daily incremental. Scrapes the `today-share-price` HTML page (BeautifulSoup + `pandas.read_html`), reads today's date from a `<span class="text-org">`, then for each existing CSV matches the company by the `Symbol` column in the page's first table: if the last row is already today's date it is **replaced** (so later runs pick up corrections; identical values rewrite identical bytes, so it stays idempotent), a page date older than the last row is ignored, otherwise one row is **appended**. Only updates files that already exist — it does not create new company files.

Adding new companies is now largely automatic: run `discoverCompanies.py` to refresh `companyIdMap`, then `allDataScrapper.py` to seed any company that lacks a CSV. After that the daily job maintains it automatically.

`config/headers.py` supplies a browser `User-Agent` + `X-Requested-With` for the history POST API; the session cookies and CSRF token are obtained dynamically at runtime by `utils/session.py` (the old hardcoded `config/cookies.py` was removed). The daily HTML scrape needs no such headers.

`modified_csv.py` is a one-off historical data-fix script (recomputes `per_change` for rows on/before 2018-02-18). It expects to run from the repo root (`./data/company-wise`), unlike the scrapers. Not part of normal operation.

## Automation

`.github/workflows/schedule-updater.yml` runs `dailyDataScrapper.py` five times per day (Sun–Fri), the first at 15:15 NPT right after NEPSE's 15:00 close, commits any changed CSVs as "Update data", and pushes to `main`. The repeated runs are intentional retries in case an earlier run misses the daily data. The repo's commit history is overwhelmingly these automated "Update data" commits.

`.github/workflows/update-breadth-chart.yml` runs on `workflow_run` after each scraper run (and on pushes touching `site/`/`scripts/`). It runs the `scripts/` breadth pipeline (`fetch_nepse_index.py` → `build_breadth.py` → `build_combined.py` → `securities.py` → `sectors.py` → `plot_chart.py`), then `build_site.py --log` (the plan engine + `_site/`), commits the outputs (including `data/plan-log.csv`) and deploys `_site/` to GitHub Pages (repo Settings → Pages → Source must be "GitHub Actions"). `--log` upserts **only the latest day** into `data/plan-log.csv` (a forward-test record; never rewrite earlier rows).

`.github/workflows/data-freshness.yml` runs at 17:45 and 20:45 NPT (Sun–Fri). `scripts/check_freshness.py` compares the date on ShareSansar's `today-share-price` with the newest date in `data/company-wise` (comparing with the site, not the calendar, keeps holidays from alarming). If we are behind it re-dispatches `update-companies-data` and opens/comments an issue labelled `data-alarm`; once fresh it closes those issues. `dailyDataScrapper.py` itself exits non-zero if it cannot read the date, the table lacks expected columns, or fewer than 100 of our companies match (page layout change).

## Interactive site (the NEPSE Plan)

A daily plan for a mid-term investor (holds 1–3 months): **how much to hold in shares** (the market stance) and **which shares** (the score), plus a model portfolio and its out-of-sample track record. It replaced the earlier breadth/screener/Elliott-wave site in Dec 2026 (old forward-test logs kept unchanged in `data/archive/`; code in git history).

**Engine: `scripts/invest.py`** (its docstring states the rules; constants at the top). `load()` builds the panel from bonus-adjusted prices (`stock_features.adjusted_ohlcv`), `price_changes.effective_change`, `data/nepse-index.csv`, `data/sectors.csv` and `securities.py` (equities only). `market()` → per-date readings: money flow (`money_flow` → `stance_of`: share of turnover in rising shares over `MF_WINDOWS` 10/15/20, each with a 55%/45% dead band via `hysteresis`; stance = bullish count / 3), % above 50/200-day, NEPSE. `model_rows()` → long table on every 5th date (+ the last) with within-date percentile ranks of 27 `FACTORS` + 6 `MARKET_INPUTS`, the 60-session forward return from the **next open** (`HORIZON`) and the rated universe (`MIN_AGE` 250, traded in the last 5 sessions, median turnover ≥ `LIQ_MIN` Rs 10 lakh, not the bottom liquidity quarter). `score()` fits a scikit-learn `HistGradientBoostingRegressor` **walk-forward every quarter** from 2016 (65-session embargo) — today's scores come from the current quarter's model, not a separate refit, so the record and today's list are made the same way — then `smoothed_score()`: rank of mean(factor rank, model rank) averaged over the last `SMOOTH` = 4 samples. Ratings: Buy ≥ 80, Hold 50–79, Sell < 50. `simulate()` runs the model portfolio from `BACKTEST_FROM` 2017-01-01: 10 slots, ≤ 2 per sector, buy Buy-rated into empty slots, sell Sell-rated every 20 sessions, 15% trailing stop from the highest close, stance cuts sell the lowest-scored first; decide at close, trade next open (close before 2018-02-19), 0.5% cost per side. Its keyword arguments let `plan_study.py` vary each rule.

**`scripts/build_site.py [--log]`** (~45 s locally) runs the engine and writes `_site/data/plan.json` (rules, stance + readings + change history, market tiles, the model portfolio with pending orders, every share's score/rating/reasons, sectors, the track record: curves, years, halves, trades, stance evidence, score-band evidence, the live log), `_site/data/market.json` (NEPSE OHLC, stance, money flow, breadth from 2012) and `_site/data/s/<SYM>.json` (last 750 sessions, score history, the plan's trades, the open position). It stamps `app.js`/`charttools.js`/`style.css`/vendor links in `index.html` with `?v=<content hash>`; keep plain references in `site/index.html`. Preview: `python scripts/build_site.py && python -m http.server -d _site`.

**`scripts/plan_study.py`** (research, not CI, prints only, ~1 min): plan vs always invested, stance windows/bands grid, score ingredients and smoothing, each portfolio rule and cost, each for 2017–21 and 2022–now. Don't re-tune the rules to the best row of its table (hindsight): the Dec 2026 run showed 5 slots / no sector cap did better in both halves, and the diversified defaults were kept on purpose.

**Front end** (`site/`, no build tooling; vendored TradingView Lightweight Charts v4.2.3). `app.js` is one file with a hash router `#today|portfolio|stocks|stock/<SYM>|market|record|how`. *My portfolio* lives in `localStorage` (`np-portfolio`: cash, holdings and `setup` {slots 10|5, cap 2|null}) and applies the same sell rules (stop, Sell rating, unrated, stance cut lowest-score first) with the chosen slot count and sector limit; `plan.json` `setups` (`build_site.setups_payload`: the plan's rules with 10/5 slots × cap 2/none, from `BACKTEST_FROM` and restarted each quarter of 2017–2019) backs the comparison table there. The model portfolio and the track record always use the plan's 10 slots / 2 per sector; theme in `np-theme`. `site/charttools.js` (`ChartTools.attach`, loaded before `app.js`) gives the Stock chart its tool strip (reset, zoom, latest, log, horizontal/trend lines in `np-draw:<SYM>`, snapshot, full screen); drawings only use times already on the axis and never autoscale. Multi-pane charts stay in sync because every series has a point or whitespace on every shared date (`syncPanes`). In LC v4 the chart-wide `localization.priceFormatter` wins over a series' `priceFormat`, so 0–100 panes set both (`pctScale`/`pctFmt`). Colours come from CSS variables (light/dark).

**Sectors.** `scripts/sectors.py` keeps `data/sectors.csv` (symbol, sector, source): a hand-made `SEED` plus, in CI, a lookup of every not-yet-verified row on ShareSansar's `/company/<symbol>` page (only answers matching a known NEPSE sector name are accepted; source becomes `sharesansar`; set `manual` to pin a value). The engine uses it for sector strength and the sector cap.

**README charts.** The breadth pipeline (`build_breadth.py`, `build_combined.py`, `plot_chart.py`) still writes `data/market-breadth.csv`, `data/combined.csv` and `charts/*.png` for the README; the site doesn't use them.

## Gotchas

- The daily scraper derives the symbol via `str(file).split(".")[2].split("/")[-1]`, which assumes the exact path shape `../data/company-wise/SYMBOL.csv`. Changing the data directory depth or path format will break symbol extraction.
- Scrapers depend on sharesansar.com's page structure and endpoint contract; site changes (table order, column names like `Diff %`/`Vol`/`Turnover`, the date `<span>` class, the `#companyid` div, the `_token` input, GET-vs-POST) are the usual failure mode.
- The history POST endpoint silently returns an empty result (`recordsTotal: 0`) for a page `length >= 100` — keep `allDataScrapper.PAGE_SIZE <= 50`. An empty response is otherwise indistinguishable from a genuinely untraded company.
- `per_change` is stored as `nan` for the first record of a series; downstream consumers should handle it.
- Don't count breadth from raw `per_change`: before 2018-02-19 it is often a placeholder 0 although the price moved. Use `scripts/price_changes.effective_change()` (close-to-close for that era, skipping >±10.5% bonus/rights adjustments; ShareSansar's adjusted `per_change` after; listing day skipped; NaN = leave out, not "unchanged"). `build_breadth.py` and `invest.py` (via `stock_features.adjusted_ohlcv`) use it. Since 2026 ±15% daily moves are routine, so a fixed ±10% filter must not be applied to modern data.
- Each company CSV must have one row per `published_date`, ascending. Until Nov 2026, 122 files had repeated dates (2006–2016 source duplicates and a 2023-11-06/07 block re-appended in 104 files), which double-counted those days in the breadth; `scripts/clean_company_csvs.py` repaired them (line-level, idempotent; `--check` reports). Readers also guard: `securities.load_companies`, `stock_features.adjusted_ohlcv` and `invest.load` sort and keep the last row of a repeated date, and `src/utils/history.py` dedupes backfill pages.
- Both workflows push to `main`, so each declares `permissions: contents: write` — this repo's default `GITHUB_TOKEN` is read-only. Don't drop that block.
- GitHub's `schedule` trigger is best-effort: runs can be late or skipped (especially in the first days of a new repo). If a day is missed, run `update-companies-data` by hand (Actions → Run workflow); `update-breadth-chart-and-site` follows automatically.
