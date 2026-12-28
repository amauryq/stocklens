# Workspace Guidance — StockLens

This repository (`stocklens`) is the single source of truth for quantitative stock screening, fundamental analysis, and valuation experiments.

## Core Analysis Principles
- Prefer quantitative metrics and explicit thresholds (P/E, EV/EBIT, FCF Yield, ROIC, ROE, Debt-to-Capital, Piotroski, Altman, Beneish) over vague subjective language.
- Cross-reference financial data using workspace Python scripts or verified filings/sources when available, and clearly separate objective data from narrative or speculation.
- Maintain strict educational framing: screening categories are quantitative research filters, never personalized buy/sell advice. *Deep Dive* means research thoroughly, not buy.
- Never override or manually alter classifications produced by the canonical screening engine (`motor_screening.py`).

## Project Conventions
- **Python environment (`uv`)**: Dependencies and Python (`3.13`) are managed with `uv` via `pyproject.toml`, `uv.lock`, and `.python-version`. Run `uv sync` to create/update `.venv`, and execute scripts with `uv run --no-sync python ...`.
- **Configuration (`.env`)**: Free Screener defaults (`MIN_MARKET_CAP`, `FREE_SCREENER_KEEP_BUCKETS`, cloud pre-filter thresholds, `SEC_USER_AGENT`) live in `.env` (template in `.env.example`).
- **Git & PR workflow (`main` protected)**: Never commit or push directly to `main`. Always create a feature branch off `main`, validate syntax (`py_compile`), and open a Pull Request so CI (`lint-and-syntax`) and review rules run before merging.
- **Autonomous Free Screener**: Run `uv run --no-sync python pipelines/free_screener/run_free_screener.py` to pre-filter primary US exchanges, compute all 25 indicators via SEC EDGAR + `yfinance`, and generate both an interactive HTML report (`./outputs/Report_Free_Screener_<YYYY-MM-DD_HH-MM-SS>.html`) and a clean Markdown report (`.md`). Local API caches live in `./cache/` (gitignored).
- **InvestingPro exports**: Optional `.xlsx` exports live in `./data/` (gitignored). For InvestingPro Google Sheets URLs, download a timestamped copy into `./data/` via `.agents/skills/aai-screening-acciones/scripts/fetch_gsheet.py` first. If no file or URL is specified when running the AAI screener, use the most recently modified `.xlsx` in `./data/` and state which file was used.
- **Timestamped AAI reports**: Run via `.agents/skills/aai-screening-acciones/scripts/run_screening.py` with `--outdir ./outputs` so outputs include a full timestamp (`YYYY-MM-DD_HH-MM-SS`) without overwriting earlier same-day runs or modifying `motor_screening.py`.
- **Quick market data**: Use `uv run --no-sync python scripts/market-fetch.py <TICKER>` to pull basic Yahoo Finance metrics (`yfinance`).

## Installed Agent Skills
- `.agents/skills/free-screener/` — Autonomous free SEC EDGAR + `yfinance` pipeline (`pipelines/free_screener/`), transparent Fair Value & Health models, clean Markdown reports, and InvestingPro benchmark comparator (`compare_benchmark.py`).
- `.agents/skills/aai-screening-acciones/` — Ported Aprende a Invertir (AAI) quantitative screening motor (`motor_screening.py`), Google Sheets fetcher (`fetch_gsheet.py`), timestamped runner (`run_screening.py`), and Pro Research PDF deep-dive guide.
  - Preserve the full skill directory structure (`SKILL.md`, `scripts/`, `references/`, `assets/`); `references/sectores_excluidos.csv` is required by the motor.
  - Do not modify scoring logic or thresholds in `scripts/motor_screening.py`.
  - Validate syntax with `uv run --no-sync python -m py_compile pipelines/free_screener/*.py .agents/skills/aai-screening-acciones/scripts/*.py scripts/market-fetch.py`.
- `.agents/skills/stock-eval/` — 5-step fundamental checklist for evaluating an individual stock ticker.
