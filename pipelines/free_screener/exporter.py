# -*- coding: utf-8 -*-
"""
Exports Free Screener results to an .xlsx workbook with the exact 25 canonical headers
and decimal percentage convention expected by motor_screening.py.
"""
from pathlib import Path
from typing import Any

from openpyxl import Workbook
from openpyxl.styles import Alignment, Font, PatternFill

CANONICAL_HEADERS = [
    "Name",
    "Full Ticker",
    "Ticker",
    "Price, Current",
    "Altman Z-Score",
    "Beneish M-Score",
    "Beta (5 Year)",
    "Total Debt / Total Capital",
    "Revenue CAGR (5y)",
    "Gross Profit Margin",
    "Piotroski Score",
    "Return on Invested Capital",
    "Buyback Yield",
    "Free Cash Flow Yield",
    "Market Cap (Adjusted)",
    "P/E Ratio",
    "Fair Value",
    "Fair Value Label (Analyst Targets)",
    "Overall Health Label",
    "EV / EBIT",
    "Avg Return on Invested Capital (5y)",
    "Return on Equity",
    "Avg EPS Growth (5y)",
    "FCF / Net Income",
    "PEG Ratio Fwd",
]


def export_aai_workbook(
    rows: list[dict[str, Any]],
    outpath: str | Path,
    title: str = "StockLens Free Screener (SEC EDGAR + yfinance)",
) -> Path:
    out = Path(outpath)
    out.parent.mkdir(parents=True, exist_ok=True)

    wb = Workbook()
    ws = wb.active
    ws.title = "sheet"

    ws["A1"] = title
    ws["A1"].font = Font(name="Arial", bold=True, size=12)
    ws["A2"] = "Free data pipeline: SEC EDGAR XBRL + yfinance + transparent Fair Value & Health models"
    ws["A2"].font = Font(name="Arial", italic=True, size=9, color="595959")

    header_row = 4
    hdr_fill = PatternFill("solid", start_color="0A1B2D")
    hdr_font = Font(name="Arial", bold=True, color="FFFFFF", size=10)
    for col_idx, col_name in enumerate(CANONICAL_HEADERS, start=1):
        c = ws.cell(row=header_row, column=col_idx, value=col_name)
        c.fill = hdr_fill
        c.font = hdr_font
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)

    sorted_rows = sorted(
        rows,
        key=lambda r: (r.get("Market Cap (Adjusted)") is not None, r.get("Market Cap (Adjusted)") or 0.0),
        reverse=True,
    )

    for r_offset, item in enumerate(sorted_rows, start=1):
        row_idx = header_row + r_offset
        for col_idx, col_name in enumerate(CANONICAL_HEADERS, start=1):
            ws.cell(row=row_idx, column=col_idx, value=item.get(col_name))

    wb.save(out)
    return out
