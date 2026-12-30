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
  - `Fair Value`: median of 4 auditable models—2-stage FCF DCF (CAPM WACC), sector/quality-adjusted `EV/EBIT`, `EV/EBITDA` (resilient to M&A amortization), and normalized `P/E` (LTM/Forward EPS blend), calibrated for sector economics and forward earnings trajectory.
  - `Fair Value Label (Analyst Targets)`: derived from consensus target upside (`>=50%` Bargain, `>=18%` Undervalued, `<=-10%` Overvalued, else Fair).
  - `Overall Health Label`: transparent 0–100 composite combining Piotroski (35%), Altman (25%), profitability (20%), and cash/leverage (20%).

## Execution Workflows

### Mode 1 — Autonomous US Scan (`make free`)
Reads `.env` (`MIN_MARKET_CAP`, `FREE_SCREENER_KEEP_BUCKETS=Deep Dive,Watchlist`, `PREFILTER_MIN_ROE`, `PREFILTER_MIN_ROTC`), pre-filters primary US exchanges via `yf.screen`, fetches SEC EDGAR + `yfinance` (disk-cached in `./cache/`), scores with the canonical engine, and writes a self-contained interactive HTML report to `./outputs/free-<YYYY-MM-DD_HH-MM-SS>.html`:

```bash
make free
# or directly: uv run --no-sync python pipelines/free_screener/run_free_screener.py
```

### Mode 2 — InvestingPro HTML & Side-by-Side Comparison (`make pro`, `make compare`)
- `make pro` reads `SOURCE` from CLI/`.env` (shareable Google Sheets URL or newest InvestingPro `.xlsx` in `./data/`) and writes `./outputs/<source_stem>.html` matching the downloaded `.xlsx`.
- `make compare` combines the latest Free and InvestingPro runs into one interactive side-by-side HTML report at `./outputs/compare-<YYYY-MM-DD_HH-MM-SS>.html`.

## Communication Guidelines
- Always state clearly when a run comes from the **StockLens Free Screener** (SEC EDGAR + `yfinance` + transparent models) rather than InvestingPro Pro+.
- When explaining differences vs. InvestingPro, present the exact comparator breakdown (Quality / Health / Price verdicts and Fair Value / Health values).
- Keep educational framing: *Deep Dive* means research thoroughly, never buy/sell advice.
