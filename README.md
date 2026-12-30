# StockLens

Quantitative stock screening, fundamental analysis, and transparent valuation workspace built around a 3-tribunal methodology (**Quality → Financial Health → Valuation**).

StockLens supports **two data workflows** evaluated through the same canonical scoring engine:
1. **Free Autonomous Screener (Recommended — no subscription required):** Pre-filters primary US exchanges via `yfinance`, pulls multi-year SEC EDGAR XBRL filings (`10-K` / `10-Q`), computes all 25 metrics (including a calibrated 4-model Fair Value & transparent Health model), and generates a self-contained **interactive HTML report** (`outputs/free-<timestamp>.html`) with inline expandable 3-tribunal breakdowns, sortable tables, and live search.
2. **InvestingPro Screener Adapter:** Reads `SOURCE` from `.env` (an InvestingPro Google Sheets URL or the latest `.xlsx` export in `data/`), evaluates through the untouched canonical AAI engine, and produces a matching interactive HTML report (`outputs/<source_stem>.html`).
3. **Side-by-Side Comparison (`make compare`):** Combines your latest Free and InvestingPro runs into a single interactive HTML report (`outputs/compare-<timestamp>.html`) to inspect bucket matches, disagreements, and metric-by-metric diffs side by side.

## Project Structure

```text
stocklens/
├── AGENTS.md                         # Workspace rules & agent conventions
├── Makefile                          # Command shortcuts for Free, InvestingPro & Benchmark runs
├── pyproject.toml                    # Project dependencies managed by uv
├── uv.lock                           # Locked reproducible environment
├── .python-version                   # Pinned Python version (3.13)
├── .env.example                      # Free Screener configuration template
├── pipelines/
│   └── free_screener/                # Autonomous SEC EDGAR + yfinance pipeline
│       ├── config.py                 # .env configuration loader
│       ├── universe.py               # Free US market cloud pre-filter (yf.screen)
│       ├── sec_edgar.py              # SEC EDGAR XBRL client (split-adjusted + LTM 10-Q/10-K)
│       ├── market_data.py            # yfinance market data & LTM fallback with disk cache
│       ├── metrics.py                # 25 indicators + calibrated 4-model Fair Value & Health
│       ├── html_report.py            # Self-contained interactive HTML reports (free, pro, compare)
│       ├── exporter.py               # Optional AAI-compatible .xlsx exporter
│       ├── compare_benchmark.py      # CLI accuracy comparator vs InvestingPro
│       ├── run_free_screener.py      # Autonomous Free Screener CLI (`make free`)
│       ├── run_pro_screener.py       # InvestingPro HTML report CLI (`make pro`)
│       └── run_compare.py            # Combined Free vs. Pro HTML CLI (`make compare`)
├── .agents/skills/
│   ├── free-screener/SKILL.md        # Agent skill for autonomous free screening & benchmarking
│   ├── aai-screening-acciones/       # Ported AAI quantitative screening motor (v1 r13)
│   │   ├── SKILL.md
│   │   ├── scripts/motor_screening.py # Canonical 3-tribunal scoring engine (untouched)
│   │   ├── scripts/fetch_gsheet.py    # Downloads InvestingPro Google Sheets links to data/
│   │   ├── scripts/run_screening.py   # Runs motor_screening.py with timestamped outputs
│   │   ├── references/REFERENCE.md
│   │   ├── references/sectores_excluidos.csv
│   │   └── assets/                   # Logos & canonical AAI_Screening_Template.xlsx
│   └── stock-eval/SKILL.md           # 5-step single-stock fundamental checklist
├── data/                             # Local exports (gitignored)
└── outputs/                          # Generated reports & dashboards (gitignored)
```

## Setup

Requires [`uv`](https://docs.astral.sh/uv/):

```bash
make setup             # Runs uv sync and creates .env from .env.example if missing
```

## Usage

All configuration parameters live in `.env` (see `.env.example`), and all commands live in [Makefile](Makefile). Run `make` to see available targets:

- **`make free`** → generates & opens `outputs/free-<timestamp>.html` (`make run-free` to generate without opening)
- **`make pro`** → generates & opens `outputs/<source_stem>.html` (`make run-pro` without opening; pass `SOURCE="https://..."` or use latest `.xlsx` in `data/`)
- **`make compare`** → generates & opens `outputs/compare-<timestamp>.html` (Free vs. InvestingPro side by side)

## Methodology & Disclaimer

- **Scoring philosophy:** Quality (Greenblatt ROIC + MSCI ROE/Leverage + AQR 4-Pillar) → Financial Health (LTM Piotroski F-Score, Altman Z-Score, LTM Beneish M-Score) → Valuation (EV/EBIT, FCF Yield, Fair Value Upside, Analyst Consensus).
- **Transparent Fair Value (4-Model Median):** 2-stage FCF DCF (CAPM WACC), sector/quality-adjusted EV/EBIT, EV/EBITDA (resilient to M&A amortization), and LTM/Forward P/E, calibrated for forward earnings trajectory.
- **Educational use only:** This project is a quantitative research and screening tool, not financial advice. *Deep Dive* means research further, not buy.

## References

- **Upstream AAI Screening Skill (official package & updates):** https://aprendeainvertir.notion.site/Skill-Screening-Aprende-a-Invertir-3a7a6dd342358159be26ca80b9eb472e
