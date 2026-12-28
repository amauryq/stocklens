# StockLens

Quantitative stock screening, fundamental analysis, and transparent valuation workspace built around a 3-tribunal methodology (**Quality → Financial Health → Valuation**).

StockLens supports **two data workflows** evaluated through the same canonical scoring engine:
1. **Free Autonomous Screener (Recommended — no subscription required):** Pre-filters primary US exchanges via `yfinance`, pulls multi-year SEC EDGAR XBRL filings (`10-K` / `10-Q`), computes all 25 metrics (including transparent Fair Value & Health models), and generates both a self-contained **interactive HTML report** (inline expandable 3-tribunal breakdowns, sortable tables, search filter) and a diffable **Markdown report** focused on **Deep Dive** and **Watchlist** companies.
2. **InvestingPro Screener Adapter:** Accepts either an InvestingPro `.xlsx` export or a direct Google Sheets link, running the canonical Aprende a Invertir (AAI) engine to produce timestamped Excel and interactive HTML outputs.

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
│       ├── metrics.py                # 25 indicators + transparent Fair Value & Health models
│       ├── html_report.py            # Self-contained interactive HTML report (inline expand + sort)
│       ├── markdown_report.py        # Compact Markdown report generator (Deep Dive + Watchlist)
│       ├── exporter.py               # Optional AAI-compatible .xlsx exporter
│       ├── compare_benchmark.py      # Side-by-side accuracy comparator vs InvestingPro
│       └── run_free_screener.py      # Autonomous CLI entrypoint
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

All execution workflows and variations are defined in [Makefile](Makefile). Run `make` (or `make help`) to see every command and override.

- **Free Way (Autonomous US Scan — SEC EDGAR + `yfinance`, no subscription):** `make free`
- **InvestingPro Way (Excel / Google Sheets export):** `make pro` (or `make pro-gsheet URL="..."`)
- **Benchmark (Free vs. InvestingPro):** `make bench`

## Methodology & Disclaimer

- **Scoring philosophy:** Quality (Greenblatt ROIC + MSCI ROE/Leverage + AQR 4-Pillar) → Financial Health (LTM Piotroski F-Score, Altman Z-Score, LTM Beneish M-Score) → Valuation (EV/EBIT, FCF Yield, Fair Value Upside, Analyst Consensus).
- **Transparent Fair Value:** Median of 3 auditable models—2-stage FCF DCF (CAPM WACC, 2.75% terminal growth), quality-adjusted EV/EBIT multiple, and LTM/Forward P/E multiple.
- **Educational use only:** This project is a quantitative research and screening tool, not financial advice. *Deep Dive* means research further, not buy.

## References

- **Upstream AAI Screening Skill (official package & updates):** https://aprendeainvertir.notion.site/Skill-Screening-Aprende-a-Invertir-3a7a6dd342358159be26ca80b9eb472e
