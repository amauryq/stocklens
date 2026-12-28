---
name: free-screener
description: >-
  Runs the StockLens autonomous free stock screener (SEC EDGAR XBRL + yfinance,
  no InvestingPro subscription required) with transparent Fair Value & Overall
  Health models, generating a clean Markdown report of Deep Dive and Watchlist
  companies, or benchmarking accuracy against an InvestingPro export. Use when
  the user asks to run the free screener, scan US stocks from SEC EDGAR/yfinance,
  or benchmark StockLens calculations against InvestingPro.
---

# StockLens Free Screener (SEC EDGAR + yfinance)

A 100% free, transparent quantitative screening pipeline that evaluates US equities through the untouched canonical 3-tribunal engine ([motor_screening.py](../aai-screening-acciones/scripts/motor_screening.py)) and outputs clean, diffable Markdown reports.

## How the 25 Indicators Are Computed

- **Historical filings (5–10 years):** Official SEC EDGAR XBRL (`companyfacts` with automatic stock-split chaining for diluted EPS & share counts) plus `yfinance` fallback for non-US-GAAP/IFRS filers.
- **Live market & LTM data:** `yfinance` (current price, Market Cap, EV, 5y Beta, P/E, Forward PEG, quarterly LTM statements, and analyst target consensus).
- **14 standard financial ratios & scores:** ROIC and 5y Avg ROIC (`Invested Capital = Total Debt + Stockholders Equity`), ROE, Gross Profit Margin, 5y Revenue CAGR, 5y Avg EPS Growth (split-adjusted), FCF/Net Income, FCF Yield, Buyback Yield, EV/EBIT, `Total Debt / (Total Debt + Market Cap)`, **LTM Piotroski F-Score** & **LTM Beneish M-Score** (from SEC EDGAR `10-Q`/`10-K`), and Altman Z-Score.
- **Transparent models replacing proprietary InvestingPro metrics:**
  - `Fair Value`: median of 3 auditable models—2-stage FCF DCF (CAPM WACC, 2.75% terminal growth), quality-adjusted `EV/EBIT` (growth + ROIC + gross margin), and normalized `P/E` (LTM/Forward EPS blend; cyclicals with gross margin `< 40%` smooth LTM spikes with a 3y median).
  - `Fair Value Label (Analyst Targets)`: derived from consensus target upside (`>=50%` Bargain, `>=18%` Undervalued, `<=-10%` Overvalued, else Fair).
  - `Overall Health Label`: transparent 0–100 composite combining Piotroski (35%), Altman (25%), profitability (20%), and cash/leverage (20%).

## Execution Workflows

### Mode 1 — Autonomous US Scan (No Excel Required · Recommended)
Reads `.env` (`MIN_MARKET_CAP`, `FREE_SCREENER_KEEP_BUCKETS=Deep Dive,Watchlist`, `PREFILTER_MIN_ROE`, `PREFILTER_MIN_ROTC`), pre-filters primary US exchanges via `yf.screen`, fetches SEC EDGAR + `yfinance` (disk-cached in `./cache/`), scores with the canonical engine, and writes both an interactive HTML report and a clean Markdown report to `./outputs/Report_Free_Screener_<YYYY-MM-DD_HH-MM-SS>.{html,md}`:

```bash
uv run --no-sync python pipelines/free_screener/run_free_screener.py
```

Optional overrides: `--min-market-cap 500000000`, `--keep-buckets "Deep Dive"`, `--force-refresh`, `--save-xlsx`, `--with-aai-outputs`.

### Mode 2 — Custom Tickers or InvestingPro Benchmark
1. **Run on an InvestingPro benchmark universe or custom ticker list:**
   ```bash
   # Validation subset (all InvestingPro Deep Dive + top 20 by Market Cap)
   uv run --no-sync python pipelines/free_screener/run_free_screener.py --from-benchmark "<investingpro.xlsx>" --sample dd+top20 --keep-all --no-motor

   # Custom tickers
   uv run --no-sync python pipelines/free_screener/run_free_screener.py --tickers AAPL,MSFT,DECK,ADBE,CROX
   ```
2. **Compare metric-by-metric and verdict-by-verdict against InvestingPro:**
   ```bash
   uv run --no-sync python pipelines/free_screener/compare_benchmark.py --free "<Free_Screener.xlsx>" --benchmark "<investingpro.xlsx>"
   ```

## Communication Guidelines
- Always state clearly when a run comes from the **StockLens Free Screener** (SEC EDGAR + `yfinance` + transparent models) rather than InvestingPro Pro+.
- When explaining differences vs. InvestingPro, present the exact comparator breakdown (Quality / Health / Price verdicts and Fair Value / Health values).
- Keep educational framing: *Deep Dive* means research thoroughly, never buy/sell advice.
