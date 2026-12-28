# REFERENCE — InvestingPro Screener Configuration

Data source: **InvestingPro Pro+** (composite scores such as Piotroski/Altman/Beneish require Pro+). Percentages export as decimals (`0.24` = `24%`); the motor converts them automatically.

## Required Columns (Exact Names — Column Order Does Not Matter)

The motor reads strictly by **column header name**, never by position. Ensure the InvestingPro UI is set to **English** before exporting. A synthetic workbook with all 25 canonical headers is provided at [assets/AAI_Screening_Template.xlsx](../assets/AAI_Screening_Template.xlsx) *(fictional rows; other providers such as Finbox require exact header mapping and decimal-fraction percentage verification before trusting results)*.

**Essential (3 — motor stops if any are missing):**
- `Name` · `Ticker` · `Price, Current`

**Core (17 — scored across the 3 tribunals; missing columns trigger warnings and are treated as N/A):**
- `Fair Value` *(displayed as `Fair Value (InvestingPro)` in the InvestingPro UI picker; exports as `Fair Value`)*
- `Fair Value Label (Analyst Targets)` · `Overall Health Label`
- `EV / EBIT` · `Free Cash Flow Yield`
- `Return on Invested Capital` · `Avg Return on Invested Capital (5y)` · `Return on Equity` *(not `Return on Common Equity`)* · `Gross Profit Margin`
- `Avg EPS Growth (5y)` · `Revenue CAGR (5y)`
- `FCF / Net Income` · `Buyback Yield`
- `Piotroski Score` · `Altman Z-Score` · `Beneish M-Score`
- `Total Debt / Total Capital`

**Optional Recommended (5 — links, sorting, and context):**
- `Full Ticker` — Enables clickable InvestingPro links in the HTML dashboard.
- `Market Cap (Adjusted)` — Displayed in Excel and used to sort Watchlist descending.
- `P/E Ratio` · `PEG Ratio Fwd` · `Beta (5 Year)` — Context columns in Excel.

## Mandatory Screener Filters (Before Exporting)

1. **Entity Type: `Company`** — Equities only (excludes ETFs/funds).
2. **Region: `United States`** — Quantitative thresholds are calibrated to US equities.
3. **`Primary Trading Item`: Enabled** — Excludes secondary foreign listings (`.F`) that evade sector exclusion and displace US equities within the 1,000-row export cap.
4. **Sort:** By `Market Cap (Adjusted)` descending (hard export cap: **1,000 rows**).
5. **Do NOT filter by sector:** The engine automatically separates Financials and Utilities into "Excluded by method" while retaining payment networks.

## How to Export

1. Configure columns and the 3 mandatory filters in InvestingPro using the **English** interface.
2. Choose either option:
   - **Export → Google Sheets:** Copy the generated link and pass it directly (downloads a timestamped `.xlsx` copy into `./data/`).
   - **Export → Excel:** Save the `.xlsx` file into `./data/`.

## Local Requirements (`uv`)

- **`uv` + Python 3.13** configured via `pyproject.toml`, `uv.lock`, and `.python-version` (`uv sync` installs `openpyxl`, `requests`, `pandas`, `yfinance`).
- `./data/` for exports and `./outputs/` for timestamped results (`Screening_AAI_<YYYY-MM-DD_HH-MM-SS>.xlsx` and `Dashboard_AAI_<YYYY-MM-DD_HH-MM-SS>.html`).
- Keep the skill directory structure intact (`SKILL.md`, `scripts/`, `references/`, `assets/`).

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| Header row not found | Non-standard export or renamed headers | Re-export without editing headers |
| Missing core columns warning | Columns not added to active InvestingPro view | Add exact column names to the active view and re-export |
| Non-English headers | InvestingPro UI set to another language | Switch UI to English and re-export |
| Motor won't run | Missing `.venv` or dependencies | Run `uv sync` and execute with `uv run python` |
| Red banner & red "falta" columns | Indicators absent from export | Add exact column names shown in red and re-export |
| Decimal convention warning | Provider changed percentage format (decimal → %) | Do not trust results; inspect numeric scale first |

## Sector Exclusion (`sectores_excluidos.csv`)

Every ticker is checked against `references/sectores_excluidos.csv` (US Financials top 1,000 + full Utilities sector, cutoff `2026-07-13`). Financials and Utilities are excluded because debt is raw material for banks and returns are regulated for utilities.

**Whitelisted payment platforms (analyzed normally):** Visa (`V`), Mastercard (`MA`), PayPal (`PYPL`), Fiserv (`FISV`/`FI`), `FIS`, Global Payments (`GPN`), Jack Henry (`JKHY`), `WEX`, Corpay (`CPAY`), Toast (`TOST`), Block (`XYZ`), and Shift4 (`FOUR`).

Dual-class sibling tickers (e.g. `BRK.A` / `BRK.B`) are also covered. If the CSV is missing, the motor aborts to avoid invalid classifications.

## Upstream Skill Source & Updates

Official Aprende a Invertir Screening Skill package & updates:
https://aprendeainvertir.notion.site/Skill-Screening-Aprende-a-Invertir-3a7a6dd342358159be26ca80b9eb472e
