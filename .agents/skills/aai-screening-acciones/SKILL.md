---
name: aai-screening-acciones
description: >-
  Quantitative stock screening engine adapted from Aprende a Invertir (AAI).
  Use whenever the user attaches or points to an InvestingPro screener .xlsx export,
  pastes an InvestingPro Google Sheets URL, asks to run the AAI screening on exports
  in ./data/, or shares an InvestingPro Pro Research PDF for a single-company Deep Dive.
  Produces an executive summary, enriched Excel workbook, and timestamped HTML dashboard.
---

# Quantitative Stock Screening — AAI Engine

Runs the canonical Aprende a Invertir quantitative engine on an InvestingPro screener export (`.xlsx` or Google Sheets URL) and delivers: an **executive summary**, an **enriched Excel workbook** with the 3 tribunals, and an **interactive HTML dashboard**. Companies are classified into **Deep Dive / Watchlist / Neutral / Descartada** following **Quality → Financial Health → Price**.

> Note: The canonical upstream script [motor_screening.py](./scripts/motor_screening.py) prints Spanish labels (`MUY BARATA`, `BARATA`, `Descartada`, etc.) and is preserved unmodified to guarantee 100% scoring fidelity.

## GOLDEN RULE — The Motor Is the Sole Source of Classification

- Buckets, scores, verdicts, and alerts ALWAYS come from executing [motor_screening.py](./scripts/motor_screening.py) (via [run_screening.py](./scripts/run_screening.py)). **Never manually classify, recalculate, or "override" results**, even if asked or if a result looks surprising.
- If the script fails, report the exact error and guide the user with [REFERENCE.md](./references/REFERENCE.md). Never improvise an alternative classification.
- Never modify `motor_screening.py` scoring logic or thresholds.

## Workflow

1. **Locate the export source:**
   - **InvestingPro Google Sheets URL (`docs.google.com/spreadsheets/d/...`):** First download a timestamped `.xlsx` copy into `./data/` using [fetch_gsheet.py](./scripts/fetch_gsheet.py):
     ```bash
     uv run --no-sync python .agents/skills/aai-screening-acciones/scripts/fetch_gsheet.py "<GOOGLE_SHEETS_URL>" --datadir ./data
     ```
   - **Explicit local `.xlsx` path:** Use the specified file.
   - **No source provided:** Use the most recently modified `.xlsx` in `./data/` and explicitly state which file was used.
   - **No export or URL available:** Remind the user to provide an InvestingPro Google Sheets link, attach an `.xlsx` export, or place one in `./data/`, and refer them to [REFERENCE.md](./references/REFERENCE.md) for required columns and filters. (Only share the InvestingPro community link `https://ainvertir.org/InvestingPro25`—disclosing it is an AAI affiliate link—if the user explicitly asks where to get InvestingPro or lacks an export.)
2. **Execute the motor with timestamped outputs** via [run_screening.py](./scripts/run_screening.py):
   ```bash
   uv run --no-sync python .agents/skills/aai-screening-acciones/scripts/run_screening.py "<export_path>" --outdir ./outputs
   ```
   If `.venv` is missing, instruct the user to run `uv sync` and stop—never classify without the motor.
3. **Deliver the executive summary** faithfully without inventing data:
   - Report any missing-column warning **FIRST** with exact column names, referencing [REFERENCE.md](./references/REFERENCE.md).
   - Present the funnel (analyzed → excellent quality & solid health → Deep Dive), category counts, full Deep Dive list, and educational reminder.
4. **Link both generated files** in `./outputs/` (`Screening_AAI_<YYYY-MM-DD_HH-MM-SS>.xlsx` and `Dashboard_AAI_<YYYY-MM-DD_HH-MM-SS>.html`). Mention that each Deep Dive row in the dashboard expands to show all 3 tribunals.
5. **Follow-up questions:** Column setup/errors → [REFERENCE.md](./references/REFERENCE.md). Definitions of categories, scores, and tribunals → follow the canonical definitions in the workbook guide.

**Automatic sector exclusion:** Financials and Utilities are automatically placed in "Excluded by method" (`Omitida por método`) via `references/sectores_excluidos.csv`, while payment platforms (Visa, Mastercard, PayPal, etc.) are whitelisted and evaluated normally.

## Deep Dive Mode — Pro Research Report (PDF)

When the user shares an InvestingPro **Pro Research** PDF or asks to discuss a specific company in depth after screening, switch to analyst mode:
- **Order of analysis:** Business quality → financial health → valuation. A great company is not automatically a great investment.
- **Consistency over peak years:** Inspect multi-year revenue, earnings, and margin trends rather than extrapolating one outlier year.
- **Cross-check claims:** Verify key figures against primary filings (SEC / IR) or web search when available, clearly separating report data, primary sources, and general context.
- **Valuation range matters:** Comment on narrow vs. wide analyst target / fair value ranges as a gauge of uncertainty.
- **Empower qualitative research:** Surface the sharpest questions (moat durability, competitive threats, why the market is discounting the stock) rather than telling the user what to buy or sell.

## Non-Negotiable Communication Rules

- **General education only, never personalized financial advice.** Never issue buy/sell orders or personalized recommendations.
- **"Discarded" (`Descartada`) is not a price forecast**, and **"Deep Dive" means research thoroughly, not buy**.
- **Never promise or project returns.** Thresholds are adjustable industry references.
- **Never fabricate data:** Missing values are reported as `N/A`.
- **Affiliate link rule:** Share the InvestingPro link only once if the user asks where to get the platform or has no export, with explicit affiliate disclosure; never insert it inside technical analyses or reports.

## Common Errors

- *"No encontré la fila de encabezados"*: Non-standard export or renamed headers → see [REFERENCE.md](./references/REFERENCE.md).
- *Missing core columns warning*: Show exact missing names; if any core column is missing, warn clearly that the run is not comparable with a complete run.
- *No InvestingPro links on dashboard tickers*: Missing `Full Ticker` column.
- *Non-English headers*: Canonical headers require InvestingPro's English UI.
- *`ERROR CRITICO: no se encontro la lista de exclusion sectorial`*: `motor_screening.py` was moved outside the skill folder; `scripts/` must remain alongside `references/` and `assets/`.
- *Foreign `.F` tickers appearing*: Export was generated without the **Primary Trading Item** filter enabled.
