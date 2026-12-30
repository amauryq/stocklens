# Workspace Guidance — StockLens

This repository (`stocklens`) is the single source of truth for quantitative stock screening, fundamental analysis, and valuation experiments.

## Core Analysis Principles
- Prefer quantitative metrics and explicit thresholds (P/E, EV/EBIT, FCF Yield, ROIC, ROE, Debt-to-Capital, Piotroski, Altman, Beneish) over vague subjective language.
- Cross-reference financial data using workspace Python scripts or verified filings/sources when available, and clearly separate objective data from narrative or speculation.
- Maintain strict educational framing: screening categories are quantitative research filters, never personalized buy/sell advice. *Deep Dive* means research thoroughly, not buy.
- Never override or manually alter classifications produced by the canonical screening engine (`motor_screening.py`).

## Project Conventions
- **Python environment (`uv`)**: Dependencies and Python (`3.13`) are managed with `uv` via `pyproject.toml`, `uv.lock`, and `.python-version`. Run `uv sync` to create/update `.venv`, and execute scripts with `uv run --no-sync python ...`.
- **Configuration (`.env`)**: All screener settings (`MIN_MARKET_CAP`, `FREE_SCREENER_KEEP_BUCKETS`, cloud pre-filter thresholds, `SEC_USER_AGENT`, `SOURCE`) live in `.env` (template in `.env.example`).
- **Git & PR workflow (`main` protected)**: Never commit or push directly to `main`. Always create a feature branch off `main`, validate syntax (`make check` / `py_compile`), and open a Pull Request so CI (`lint-and-syntax`) and review rules run before merging.
- **Reports (HTML-only via `Makefile`)**:
  - `make free` (`pipelines/free_screener/run_free_screener.py`) → `outputs/free-<YYYY-MM-DD_HH-MM-SS>.html` (and caches `cache/latest_free_run.json`).
  - `make pro` (`pipelines/free_screener/run_pro_screener.py`) → `outputs/<source_stem>.html` (reads `SOURCE` from CLI/`.env` — Google Sheets URL or local path — or auto-picks the newest InvestingPro `.xlsx` in `data/`).
  - `make compare` (`pipelines/free_screener/run_compare.py`) → `outputs/compare-<YYYY-MM-DD_HH-MM-SS>.html` (side-by-side Free vs. InvestingPro comparison).
- **Legacy AAI Excel/Dashboard**: Optional `.xlsx` exports live in `./data/` (gitignored). The canonical AAI runner `.agents/skills/aai-screening-acciones/scripts/run_screening.py` remains available for legacy Excel/HTML dashboard outputs without modifying `motor_screening.py`.

## Installed Agent Skills
- `.agents/skills/free-screener/` — Autonomous free SEC EDGAR + `yfinance` pipeline (`pipelines/free_screener/`), transparent Fair Value & Health models, clean Markdown reports, and InvestingPro benchmark comparator (`compare_benchmark.py`).
- `.agents/skills/aai-screening-acciones/` — Ported Aprende a Invertir (AAI) quantitative screening motor (`motor_screening.py`), Google Sheets fetcher (`fetch_gsheet.py`), timestamped runner (`run_screening.py`), and Pro Research PDF deep-dive guide.
  - Preserve the full skill directory structure (`SKILL.md`, `scripts/`, `references/`, `assets/`); `references/sectores_excluidos.csv` is required by the motor.
  - Do not modify scoring logic or thresholds in `scripts/motor_screening.py`.
  - Validate syntax with `uv run --no-sync python -m py_compile pipelines/free_screener/*.py .agents/skills/aai-screening-acciones/scripts/*.py`.
- `.agents/skills/stock-eval/` — 5-step fundamental checklist for evaluating an individual stock ticker.
