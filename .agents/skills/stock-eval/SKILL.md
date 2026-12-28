---
name: stock-eval
description: >-
  Use this skill when the user asks to evaluate a single stock ticker outside
  the AAI quantitative screening workflow, using a 5-step fundamental checklist
  (valuation, profitability, balance-sheet health, moat, and structured verdict).
---

# Stock Evaluation Skill

When asked to evaluate an individual stock ticker, gather current market and SEC EDGAR filing data (e.g. via `uv run --no-sync python pipelines/free_screener/run_free_screener.py --tickers <TICKER>` and web/filing checks when available) and execute the following 5-step checklist:

1. **Valuation**: Compare P/E, P/S, and EV/EBITDA against the 5-year historical median and industry peers.
2. **Profitability**: Check Gross Margin trend, Operating Margin, and Return on Invested Capital (ROIC > 10% preferred).
3. **Health Check**: Calculate Debt-to-Equity and review the most recent 10-Q/10-K for cash flow divergence (Net Income vs. Free Cash Flow).
4. **Moat & Competitive Advantage**: Identify pricing power, switching costs, or network effects.
5. **Verdict**: Issue a clear structured summary (Executive Summary, Fundamental & Valuation Breakdown, Balance Sheet & Cash Flow Quality, Bull vs. Bear Case & Key Risks, Catalyst Watch) with a confidence score (1-10) and primary risk factors.
