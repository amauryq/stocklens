# -*- coding: utf-8 -*-
"""
Clean, readable Markdown report generator for StockLens Free Screener (SEC EDGAR + yfinance).

Designed to render cleanly in narrow Markdown previews (VS Code, Cursor, Obsidian, GitHub):
  - Compact executive tables (max 8 short columns, no awkward word-splitting).
  - Expandable <details> cards per Deep Dive company showing all 3 tribunals
    (Quality, Financial Health, Price + transparent DCF / EV-EBIT / P-E breakdown).
"""
from collections import Counter
from pathlib import Path
from typing import Any

PRICE_EN = {
    "MUY BARATA": "Deep Value",
    "BARATA": "Cheap",
    "MIXTA": "Mixed",
    "CARA": "Expensive",
}
HEALTH_EN = {
    "EXCELENTE": "Excellent",
    "MIXTA": "Mixed",
    "DÉBIL": "Weak",
}
QUALITY_EN = {
    "EXCELENTE": "Excellent",
    "BUENA": "Good",
    "DÉBIL": "Weak",
}
LENS_EN = {
    "Sí": "Pass",
    "Medio": "Mid",
    "No": "Fail",
    "N/D": "N/A",
}
ALERT_EN = {
    "Posible trampa de valor": "Possible value trap",
    "¿Demasiado barata?": "Too cheap? Verify why",
    "M-Score": "Beneish M-Score flag",
    "Altman zona de riesgo": "Altman distress zone",
    "Excelente pero salud débil": "Great business, weak health",
    "Datos insuficientes": "Insufficient data",
    "Revisar ROIC/moat": "Check ROIC/moat trend",
    "Mejora débil": "Weak Piotroski trend",
}


def _fmt_price(v: float | None) -> str:
    return f"${v:,.2f}" if v is not None else "N/A"


def _fmt_pct(v: float | None, signed: bool = False) -> str:
    if v is None:
        return "N/A"
    return f"{v * 100:+.1f}%" if signed else f"{v * 100:.1f}%"


def _fmt_num(v: float | None, decimals: int = 1) -> str:
    return f"{v:.{decimals}f}" if v is not None else "N/A"


def _fmt_mcap_b(v: float | None) -> str:
    if v is None:
        return "N/A"
    return f"${v / 1e9:,.1f}B"


def _fmt_fv_breakdown(bd: dict[str, float | None] | None) -> str:
    if not bd:
        return "N/A"
    parts = []
    for key, lbl in (("dcf", "DCF"), ("ev_ebit", "EV/EBIT"), ("pe_norm", "P/E")):
        val = bd.get(key)
        parts.append(f"{lbl} `${val:,.2f}`" if val is not None else f"{lbl} `N/A`")
    return " · ".join(parts)


def _ticker_link(ticker: str) -> str:
    yf_sym = ticker.replace(".", "-")
    return f"[**{ticker}**](https://finance.yahoo.com/quote/{yf_sym})"


def _clean_name(name: str, max_len: int = 26) -> str:
    clean = str(name or "").replace("|", "/").strip()
    return (clean[: max_len - 1] + "…") if len(clean) > max_len else clean


def _translate_alerts(row: dict[str, Any], ev: dict[str, Any]) -> str:
    raw_al = ev.get("alertas", "—")
    items = [] if raw_al == "—" else [ALERT_EN.get(tok, tok) for tok in raw_al.split(" · ")]
    r_now = row.get("Return on Invested Capital")
    r_5y = row.get("Avg Return on Invested Capital (5y)")
    if r_now is not None and r_5y is not None and r_now < r_5y:
        items.append("Check ROIC/moat trend")
    return " · ".join(items) if items else "—"


def generate_markdown_report(
    evaluated: list[tuple[dict[str, Any], dict[str, Any]]],
    outpath: str | Path,
    timestamp: str,
    mode_label: str,
    keep_buckets: list[str],
    cloud_stats: dict[str, Any] | None = None,
    edgar_hits: int = 0,
    errors: int = 0,
) -> Path:
    """Writes a compact, English Markdown screening report to outpath."""
    out = Path(outpath)
    out.parent.mkdir(parents=True, exist_ok=True)

    counts = Counter(
        ("Excluded" if ev.get("sectx") else "Fund/ETF") if ev["fund"] else ev["balde"]
        for _, ev in evaluated
    )
    dd_items = [
        (row, ev)
        for row, ev in evaluated
        if (not ev["fund"]) and ev["balde"] == "Deep Dive"
    ]
    wl_items = [
        (row, ev)
        for row, ev in evaluated
        if (not ev["fund"]) and ev["balde"] == "Watchlist"
    ]

    dd_items.sort(
        key=lambda pair: (
            -pair[1]["punt"],
            -(pair[1]["upside"] if pair[1]["upside"] is not None else -999.0),
            pair[0].get("Ticker", ""),
        )
    )
    wl_items.sort(
        key=lambda pair: (
            -(pair[0].get("Market Cap (Adjusted)") or 0.0),
            pair[0].get("Ticker", ""),
        )
    )

    lines: list[str] = []
    lines.append(f"# StockLens Screening Report ({timestamp.replace('_', ' ')})")
    lines.append("")
    lines.append(
        "> **Data Sources:** SEC EDGAR XBRL + `yfinance` + transparent `Fair Value` & `Overall Health` models · "
        "**Scoring Engine:** Canonical AAI 3-Tribunal Motor (v1 r13)"
    )
    lines.append("")

    # ── Summary & Funnel ──
    lines.append("## Summary & Funnel")
    lines.append("")
    lines.append(f"- **Universe:** {mode_label}")
    if cloud_stats:
        lines.append(
            f"- **Cloud Pre-Filter (`yf.screen`):** `{cloud_stats['cloud_total']}` US primary-exchange matches "
            f"(ROE >= `{cloud_stats['min_roe']}%`, ROTC >= `{cloud_stats['min_rotc']}%`) "
            f"→ `{cloud_stats['excluded_sector']}` Financials/Utilities excluded "
            f"→ **`{len(evaluated)}` evaluated** (`{edgar_hits}` with SEC EDGAR XBRL, `{errors}` errors)"
        )
    else:
        lines.append(f"- **Evaluated:** `{len(evaluated)}` companies (`{edgar_hits}` with SEC EDGAR XBRL, `{errors}` errors)")

    lines.append(
        f"- **Results:** 🔬 **Deep Dive `{counts['Deep Dive']}`** · "
        f"📋 **Watchlist `{counts['Watchlist']}`** "
        f"*(filtered out: `{counts['Neutral']}` Neutral · `{counts['Descartada']}` Discarded)*"
    )
    lines.append("")

    # ── Deep Dive (compact 8-column table + expandable cards) ──
    if "Deep Dive" in keep_buckets:
        lines.append(f"## 🔬 Deep Dive ({len(dd_items)} companies)")
        lines.append("")
        lines.append("*Excellent business quality (3/3 lenses) + solid financial health + attractive valuation. Click any company card below for full 3-tribunal details.*")
        lines.append("")
        if dd_items:
            lines.append("| # | Ticker | Company | Score | Price | Fair Value | Upside | Health |")
            lines.append("|---:|---|---|---:|---:|---:|---:|---|")
            for idx, (row, ev) in enumerate(dd_items, start=1):
                tk = str(row.get("Ticker") or "")
                nm = _clean_name(row.get("Name", ""))
                hlth = HEALTH_EN.get(ev["salud"], ev["salud"])
                lines.append(
                    f"| {idx} | {_ticker_link(tk)} | {nm} | **{ev['punt']}/10** | "
                    f"{_fmt_price(row.get('Price, Current'))} | {_fmt_price(row.get('Fair Value'))} | "
                    f"**{_fmt_pct(ev.get('upside'), signed=True)}** | {hlth} |"
                )
            lines.append("")
            lines.append("### Deep Dive Breakdown")
            lines.append("")
            for idx, (row, ev) in enumerate(dd_items, start=1):
                tk = str(row.get("Ticker") or "")
                nm = str(row.get("Name") or tk).strip()
                al = _translate_alerts(row, ev)
                up_s = _fmt_pct(ev.get("upside"), signed=True)
                pio = int(row["Piotroski Score"]) if row.get("Piotroski Score") is not None else "N/A"
                pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
                hl_lbl = HEALTH_EN.get(ev["salud"], ev["salud"])
                q_lbl = QUALITY_EN.get(ev["cal"], ev["cal"])
                lenses = ", ".join(LENS_EN.get(x, x) for x in ev["L"])
                al_badge = f" · ⚠️ {al}" if al != "—" else ""
                lines.append(
                    f"<details>\n"
                    f"<summary><strong>{idx}. {tk}</strong> — {nm} · <strong>{ev['punt']}/10</strong> · "
                    f"{pr_lbl} ({up_s}) · Health {hl_lbl}{al_badge}</summary>\n"
                )
                lines.append(
                    f"- **Price & Valuation ({pr_lbl}):** "
                    f"Price `{_fmt_price(row.get('Price, Current'))}` · "
                    f"Fair Value `{_fmt_price(row.get('Fair Value'))}` (`{up_s}`) · "
                    f"Analyst Target `{_fmt_price(row.get('_analyst_target'))}` ({row.get('Fair Value Label (Analyst Targets)') or 'N/A'}) · "
                    f"EV/EBIT `{_fmt_num(row.get('EV / EBIT'), 1)}x` · "
                    f"FCF Yield `{_fmt_pct(row.get('Free Cash Flow Yield'))}` · "
                    f"P/E `{_fmt_num(row.get('P/E Ratio'), 1)}x`"
                )
                lines.append(f"- **Fair Value Model Breakdown:** {_fmt_fv_breakdown(row.get('_fv_breakdown'))}")
                lines.append(
                    f"- **Quality ({q_lbl} · Greenblatt/MSCI/AQR: {lenses}):** "
                    f"ROIC `{_fmt_pct(row.get('Return on Invested Capital'))}` (5y `{_fmt_pct(row.get('Avg Return on Invested Capital (5y)'))}`) · "
                    f"ROE `{_fmt_pct(row.get('Return on Equity'))}` · "
                    f"Gross Margin `{_fmt_pct(row.get('Gross Profit Margin'))}` · "
                    f"Rev CAGR 5y `{_fmt_pct(row.get('Revenue CAGR (5y)'))}` · "
                    f"FCF/NI `{_fmt_num(row.get('FCF / Net Income'), 2)}` · "
                    f"Buyback `{_fmt_pct(row.get('Buyback Yield'))}`"
                )
                lines.append(
                    f"- **Financial Health ({hl_lbl}):** "
                    f"Piotroski `{pio}/9` · "
                    f"Altman Z `{_fmt_num(row.get('Altman Z-Score'), 2)}` · "
                    f"Beneish M `{_fmt_num(row.get('Beneish M-Score'), 2)}` · "
                    f"Debt/Cap `{_fmt_pct(row.get('Total Debt / Total Capital'))}` · "
                    f"Health Label `{row.get('Overall Health Label') or 'N/A'}` · "
                    f"MCap `{_fmt_mcap_b(row.get('Market Cap (Adjusted)'))}`"
                )
                if al != "—":
                    lines.append(f"- **Alerts:** {al}")
                lines.append(
                    f"- **Links:** [Yahoo Finance](https://finance.yahoo.com/quote/{tk.replace('.', '-')}) · "
                    f"[SEC EDGAR](https://www.sec.gov/edgar/browse/?CIK={tk})"
                )
                lines.append("\n</details>\n")
        else:
            lines.append("*No companies qualified for Deep Dive in this run.*")
            lines.append("")

    # ── Watchlist (compact 8-column table) ──
    if "Watchlist" in keep_buckets:
        lines.append(f"## 📋 Watchlist ({len(wl_items)} companies)")
        lines.append("")
        lines.append("*Excellent business quality + solid financial health, waiting for a better entry price. Sorted by Market Cap.*")
        lines.append("")
        if wl_items:
            lines.append("| # | Ticker | Company | MCap | Score | Price | Upside | Valuation |")
            lines.append("|---:|---|---|---:|---:|---:|---:|---|")
            for idx, (row, ev) in enumerate(wl_items, start=1):
                tk = str(row.get("Ticker") or "")
                nm = _clean_name(row.get("Name", ""))
                pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
                lines.append(
                    f"| {idx} | {_ticker_link(tk)} | {nm} | {_fmt_mcap_b(row.get('Market Cap (Adjusted)'))} | "
                    f"{ev['punt']}/10 | {_fmt_price(row.get('Price, Current'))} | "
                    f"{_fmt_pct(ev.get('upside'), signed=True)} | {pr_lbl} |"
                )
        else:
            lines.append("*No companies qualified for Watchlist in this run.*")
        lines.append("")

    # ── Methodology & Disclaimer ──
    lines.append("## Methodology Notes")
    lines.append("")
    lines.append("- **Transparent Fair Value:** median of 3 models — `DCF` (2-stage FCF with CAPM WACC and 2.75% terminal growth), normalized `EV/EBIT` (adjusted for growth, ROIC, and gross margin), and normalized `P/E` (LTM/Forward EPS blend). Cyclical businesses (gross margin `< 40%`) smooth LTM spikes with a 3-year median.")
    lines.append("- **LTM Financial Health:** Piotroski F-Score and Beneish M-Score computed on trailing 12-month SEC EDGAR (`10-Q` + `10-K`) snapshots, plus Altman Z-Score.")
    lines.append("- **3-Tribunal Scoring (Quality → Health → Price):** Quality (Greenblatt + MSCI + AQR) → Health (Piotroski `>= 7`, Altman `>= 3`, Beneish `<= -1.78`) → Price (EV/EBIT `<= 10`, Upside `>= 20%`, FCF Yield `>= 4%`, Analyst Consensus).")
    lines.append("")
    lines.append("> **Educational Disclaimer:** Quantitative screening tool for research and educational purposes only—not financial advice or a buy/sell recommendation. *Deep Dive* means research thoroughly, not buy; numbers are only half the work.")
    lines.append("")

    out.write_text("\n".join(lines), encoding="utf-8")
    return out
