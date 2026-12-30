# -*- coding: utf-8 -*-
"""
Self-contained interactive HTML report generator for StockLens.

Generates three consistent, zero-dependency offline HTML reports:
  1) outputs/free-<YYYY-MM-DD_HH-MM-SS>.html     — Autonomous Free Screener (SEC EDGAR + yfinance)
  2) outputs/<source_stem>.html                  — InvestingPro export / Google Sheet via canonical AAI motor
  3) outputs/compare-<YYYY-MM-DD_HH-MM-SS>.html  — Side-by-side Free vs. InvestingPro comparison
"""
import html
import json
import re
import statistics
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
BUCKET_EN = {
    "Deep Dive": "Deep Dive",
    "Watchlist": "Watchlist",
    "Neutral": "Neutral",
    "Descartada": "Discarded",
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


def _load_metric_help() -> dict[str, dict[str, str]]:
    p = Path(__file__).resolve().parent / "metric_definitions.json"
    if not p.exists():
        return {}
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}


METRIC_HELP: dict[str, dict[str, str]] = _load_metric_help()

_METRIC_KEY_ALIAS = {
    "Analyst Label": "Analyst Targets",
    "ROIC (LTM)": "ROIC (LTM / 5y)",
    "ROIC (5y Avg)": "ROIC (LTM / 5y)",
    "EPS Growth (5y)": "Avg EPS Growth (5y)",
}


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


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


def _short_summary(text: str | None, max_len: int = 280) -> str:
    """Trims a business description cleanly to 1-2 sentences within max_len chars."""
    if not text:
        return ""
    cleaned = " ".join(str(text).split())
    if len(cleaned) <= max_len:
        return cleaned
    sentences = re.split(r"(?<=[.!?])\s+", cleaned)
    out = ""
    for s in sentences:
        if not out:
            out = s
        elif len(out) + 1 + len(s) <= max_len:
            out += " " + s
        else:
            break
    if len(out) > max_len:
        out = out[: max_len - 1].rsplit(" ", 1)[0] + "…"
    return out


def _company_profile_html(row: dict[str, Any]) -> str:
    sector = str(row.get("_sector") or "").strip()
    industry = str(row.get("_industry") or "").strip()
    summary = _short_summary(row.get("_summary"))
    if not sector and not industry and not summary:
        return ""
    meta_parts = [p for p in (sector, industry) if p]
    badge = (
        f'<span class="profile-sector">{_esc(" · ".join(meta_parts))}</span>'
        if meta_parts
        else ""
    )
    sum_html = f'<p class="profile-summary">{_esc(summary)}</p>' if summary else ""
    return f'<div class="profile-box">{badge}{sum_html}</div>'


def _metric_label_html(label: str, help_key: str | None = None) -> str:
    key = help_key or _METRIC_KEY_ALIAS.get(label, label)
    info = METRIC_HELP.get(key)
    if not info:
        return _esc(label)
    title = info.get("label", label)
    desc = info.get("description", "")
    rng = info.get("ranges", "")
    return (
        f'<span class="m-lbl">{_esc(label)}'
        f'<span class="tip" tabindex="0" aria-label="About {_esc(label)}">?'
        f'<span class="tip-box"><strong>{_esc(title)}</strong><br/>'
        f'{_esc(desc)}<span class="tip-rng"><strong>Ranges:</strong> {_esc(rng)}</span>'
        f"</span></span></span>"
    )


def _metric_glossary_rows_html() -> str:
    rows = []
    for info in METRIC_HELP.values():
        rows.append(
            f"<tr><td><strong>{_esc(info.get('label', ''))}</strong></td>"
            f'<td><span class="pill pill-blue">{_esc(info.get("category", ""))}</span></td>'
            f"<td>{_esc(info.get('description', ''))}</td>"
            f"<td>{_esc(info.get('ranges', ''))}</td></tr>"
        )
    return "".join(rows)


def _investingpro_url(row: dict[str, Any]) -> str | None:
    ft = str(row.get("Full Ticker") or "").strip()
    if ft and ":" in ft:
        return f"https://www.investing.com/pro/{ft}"
    return None


def _edgar_url(row: dict[str, Any]) -> str | None:
    cik = row.get("_cik")
    if cik:
        return f"https://www.sec.gov/edgar/browse/?CIK={cik}"
    return None


def _tradingview_url(row: dict[str, Any]) -> str:
    tk = str(row.get("Ticker") or "").strip().upper()
    ft = str(row.get("Full Ticker") or "").strip()
    exch_map = {
        "NASDAQGS": "NASDAQ",
        "NASDAQGM": "NASDAQ",
        "NASDAQCM": "NASDAQ",
        "NASDAQ": "NASDAQ",
        "NMS": "NASDAQ",
        "NGM": "NASDAQ",
        "NCM": "NASDAQ",
        "NYSE": "NYSE",
        "NYQ": "NYSE",
        "NYSEAM": "AMEX",
        "AMEX": "AMEX",
        "ASE": "AMEX",
    }
    if ":" in ft:
        exch_raw, sym = ft.split(":", 1)
        tv_exch = exch_map.get(exch_raw.strip().upper())
        if tv_exch:
            return f"https://www.tradingview.com/chart/?symbol={tv_exch}:{sym.strip().upper()}"
    return f"https://www.tradingview.com/chart/?symbol={tk}"


def _ticker_link_html(row: dict[str, Any]) -> str:
    tk = str(row.get("Ticker") or "")
    ip_url = _investingpro_url(row)
    yf_url = f"https://finance.yahoo.com/quote/{tk.replace('.', '-')}"
    if ip_url:
        return (
            f'<a class="tk-link" href="{_esc(ip_url)}" target="_blank" rel="noopener noreferrer" '
            f'title="Open {_esc(tk)} on InvestingPro"><strong>{_esc(tk)}</strong></a>'
        )
    return (
        f'<a class="tk-link" href="{_esc(yf_url)}" target="_blank" rel="noopener noreferrer" '
        f'title="Open {_esc(tk)} on Yahoo Finance"><strong>{_esc(tk)}</strong></a>'
    )


def _company_cell_html(nm: str, sector: str) -> str:
    sec_html = f'<div class="sec-sub">{_esc(sector)}</div>' if sector else ""
    return f'<div class="co-name">{_esc(nm)}</div>{sec_html}'


def _fv_status(upside: float | None) -> tuple[str, str, float]:
    """InvestingPro-style Fair Value label & gauge pointer position (0=left green, 100=right red)."""
    if upside is None:
        return "N/A", "fv-na", 50.0
    if upside >= 0.20:
        label, cls = "Undervalued", "fv-under"
    elif upside <= -0.20:
        label, cls = "Overvalued", "fv-over"
    else:
        label, cls = "Fair", "fv-fair"
    pos = max(5.0, min(95.0, 50.0 - (upside * 90.0)))
    return label, cls, pos


def _fv_gauge_html(
    fv: float | None,
    upside: float | None,
    spread: float | None = None,
    show_spread: bool = False,
) -> str:
    if fv is None or upside is None:
        return '<span class="muted">N/A</span>'
    label, cls, pos = _fv_status(upside)
    price_txt = _fmt_price(fv)
    pct_txt = _fmt_pct(upside, signed=True)
    spread_badge = (
        f' <span class="pill pill-amber fv-spread" title="Wide internal model spread ({spread:.1f}x)">±{spread:.1f}x</span>'
        if (show_spread and spread is not None and spread >= 2.0)
        else ""
    )
    return (
        f'<div class="fv-cell {cls}" title="Fair Value: {_esc(price_txt)} ({_esc(pct_txt)}) · {_esc(label)}">'
        f'<div class="fv-top">'
        f'<span class="fv-val fv-mode-usd">{_esc(price_txt)}</span>'
        f'<span class="fv-val fv-mode-pct">{_esc(pct_txt)}</span>'
        f'<span class="fv-sub fv-mode-usd">{_esc(pct_txt)}</span>'
        f'<span class="fv-sub fv-mode-pct">{_esc(price_txt)}</span>'
        f"{spread_badge}"
        f"</div>"
        f'<div class="fv-lbl">{_esc(label)}</div>'
        f'<div class="fv-bar-wrap"><div class="fv-bar"></div>'
        f'<span class="fv-ptr" style="left:{pos:.1f}%"></span></div>'
        f"</div>"
    )


def _list_fv_summary(items: list[tuple[dict[str, Any], dict[str, Any]]], list_name: str) -> str:
    ups = [ev["upside"] for _, ev in items if ev.get("upside") is not None]
    if not ups:
        return ""
    med_up = statistics.median(ups)
    label, cls, _ = _fv_status(med_up)
    return (
        f'<div class="list-fv-summary {cls}">'
        f'<span>Overall the <strong>{len(items)}</strong> companies in {list_name} are</span> '
        f'<strong class="fv-lbl-inline">{_esc(label)} ({_esc(_fmt_pct(med_up, signed=True))} median)</strong>'
        f"</div>"
    )


def _translate_alerts(row: dict[str, Any], ev: dict[str, Any]) -> list[str]:
    raw_al = ev.get("alertas", "—")
    items = [] if raw_al == "—" else [ALERT_EN.get(tok, tok) for tok in raw_al.split(" · ")]
    r_now = row.get("Return on Invested Capital")
    r_5y = row.get("Avg Return on Invested Capital (5y)")
    if r_now is not None and r_5y is not None and r_now < r_5y:
        items.append("Check ROIC/moat trend")
    spread = row.get("_fv_spread")
    if spread is not None and spread >= 2.0:
        items.append(f"Wide FV spread ({spread:.1f}x)")
    return items


def _health_pill_class(health_en: str) -> str:
    low = health_en.lower()
    if low == "excellent":
        return "pill-green"
    if low == "mixed":
        return "pill-amber"
    return "pill-red"


def _price_pill_class(price_en: str) -> str:
    low = price_en.lower()
    if low in ("deep value", "cheap"):
        return "pill-green"
    if low == "mixed":
        return "pill-amber"
    return "pill-red"


def _bucket_pill_class(bucket: str) -> str:
    if bucket == "Deep Dive":
        return "pill-green"
    if bucket == "Watchlist":
        return "pill-blue"
    if bucket == "Neutral":
        return "pill-amber"
    return "pill-red"


def _lens_pill(raw_lens: str, label: str) -> str:
    en = LENS_EN.get(raw_lens, raw_lens)
    cls = "pill-green" if en == "Pass" else ("pill-amber" if en == "Mid" else "pill-red")
    return f'<span class="pill {cls}">{_esc(label)}: {_esc(en)}</span>'


def _metric_range_class(col: str, val: Any, row: dict[str, Any] | None = None, upside: float | None = None) -> str:
    """Returns 'num-pos' (green), 'num-warn' (yellow/amber), or 'num-neg' (red) based on target ranges."""
    if col == "Fair Value":
        if upside is None and row:
            p, fv = row.get("Price, Current"), row.get("Fair Value")
            if p and fv and p > 0:
                upside = (fv - p) / p
        if upside is None:
            return ""
        return "num-pos" if upside >= 0.20 else ("num-neg" if upside <= -0.20 else "num-warn")
    if val is None:
        return ""
    if col == "Fair Value Label (Analyst Targets)":
        low = str(val).strip().lower()
        if low in ("bargain", "undervalued"):
            return "num-pos"
        if low == "overvalued":
            return "num-neg"
        return "num-warn"
    if col == "Overall Health Label":
        low = str(val).strip().lower()
        if low in ("excellent", "great", "good"):
            return "num-pos"
        if low in ("weak", "poor"):
            return "num-neg"
        return "num-warn"
    try:
        v = float(val)
    except (TypeError, ValueError):
        return ""
    if col == "EV / EBIT":
        return "num-pos" if (0 < v <= 10.0) else ("num-neg" if (v <= 0 or v >= 20.0) else "num-warn")
    if col == "Free Cash Flow Yield":
        return "num-pos" if v >= 0.04 else ("num-neg" if v <= 0.02 else "num-warn")
    if col == "P/E Ratio":
        return "num-pos" if (0 < v <= 15.0) else ("num-neg" if (v <= 0 or v > 30.0) else "num-warn")
    if col == "PEG Ratio Fwd":
        return "num-pos" if (0 < v <= 1.0) else ("num-neg" if (v <= 0 or v > 2.0) else "num-warn")
    if col == "Return on Invested Capital":
        if v < 0.10:
            return "num-neg"
        if row and row.get("Avg Return on Invested Capital (5y)") is not None and v < row["Avg Return on Invested Capital (5y)"]:
            return "num-warn"
        return "num-pos" if v >= 0.20 else "num-warn"
    if col == "Avg Return on Invested Capital (5y)":
        return "num-pos" if v >= 0.20 else ("num-neg" if v < 0.10 else "num-warn")
    if col == "Return on Equity":
        return "num-pos" if v >= 0.15 else ("num-neg" if v < 0.10 else "num-warn")
    if col == "Gross Profit Margin":
        return "num-pos" if v >= 0.40 else ("num-neg" if v < 0.25 else "num-warn")
    if col in ("Revenue CAGR (5y)", "Avg EPS Growth (5y)"):
        return "num-pos" if v >= 0.10 else ("num-neg" if v < 0.0 else "num-warn")
    if col == "FCF / Net Income":
        return "num-pos" if v >= 0.80 else ("num-neg" if v < 0.50 else "num-warn")
    if col == "Buyback Yield":
        return "num-pos" if v >= 0.0 else ("num-neg" if v < -0.02 else "num-warn")
    if col == "Piotroski Score":
        return "num-pos" if v >= 7.0 else ("num-neg" if v <= 3.0 else "num-warn")
    if col == "Altman Z-Score":
        return "num-pos" if v >= 3.0 else ("num-neg" if v < 1.81 else "num-warn")
    if col == "Beneish M-Score":
        return "num-pos" if v <= -1.78 else ("num-neg" if v > -1.0 else "num-warn")
    if col == "Total Debt / Total Capital":
        return "num-pos" if v <= 0.30 else ("num-neg" if v > 0.60 else "num-warn")
    if col == "Beta (5 Year)":
        return "num-pos" if v <= 1.0 else ("num-neg" if v > 1.3 else "num-warn")
    return ""


def _dd_cls(col: str, row: dict[str, Any], upside: float | None = None) -> str:
    cls = _metric_range_class(col, row.get(col), row=row, upside=upside)
    return f' class="{cls}"' if cls else ""


def _fv_cards_html(bd: dict[str, float | None] | None) -> str:
    if not bd:
        return ""
    model_specs = (
        ("dcf", "2-Stage DCF"),
        ("ev_ebit", "EV / EBIT"),
        ("ev_ebitda", "EV / EBITDA"),
        ("pe_norm", "P/E Multiple"),
    )
    chunks = []
    for key, lbl in model_specs:
        if key not in bd:
            continue
        val = bd.get(key)
        val_s = f"${val:,.2f}" if val is not None else "N/A"
        chunks.append(
            f'<div class="fv-chip"><span class="fv-k">{_esc(lbl)}</span>'
            f'<span class="fv-v">{_esc(val_s)}</span></div>'
        )
    if not chunks:
        return ""
    cols = min(len(chunks), 4)
    return (
        '<div class="sub-label">Fair Value Model Breakdown</div>'
        f'<div class="fv-grid" style="grid-template-columns:repeat({cols},1fr)">'
        + "".join(chunks)
        + "</div>"
    )


def _detail_panel_html(row: dict[str, Any], ev: dict[str, Any], col_count: int, source_kind: str = "free") -> str:
    tk = str(row.get("Ticker") or "")
    up_s = _fmt_pct(ev.get("upside"), signed=True)
    pio = f"{int(round(row['Piotroski Score']))}/9" if row.get("Piotroski Score") is not None else "N/A"
    pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
    hl_lbl = HEALTH_EN.get(ev["salud"], ev["salud"])
    q_lbl = QUALITY_EN.get(ev["cal"], ev["cal"])
    alerts = _translate_alerts(row, ev)
    lenses_raw = ev.get("L") or ["N/D", "N/D", "N/D"]
    lens_html = " ".join(
        _lens_pill(lenses_raw[i] if i < len(lenses_raw) else "N/D", lbl)
        for i, lbl in enumerate(("Greenblatt", "MSCI", "AQR"))
    )

    ip_url = _investingpro_url(row)
    tv_url = _tradingview_url(row)
    yf_url = f"https://finance.yahoo.com/quote/{tk.replace('.', '-')}"
    edgar_url = _edgar_url(row)

    links = []
    if ip_url:
        links.append(
            f'<a class="ext-btn ext-primary" href="{_esc(ip_url)}" target="_blank" rel="noopener noreferrer">'
            f"InvestingPro ({_esc(row.get('Full Ticker'))}) ↗</a>"
        )
    links.append(
        f'<a class="ext-btn" href="{_esc(tv_url)}" target="_blank" rel="noopener noreferrer">TradingView Chart ↗</a>'
    )
    links.append(
        f'<a class="ext-btn" href="{_esc(yf_url)}" target="_blank" rel="noopener noreferrer">Yahoo Finance ↗</a>'
    )
    if edgar_url:
        links.append(
            f'<a class="ext-btn" href="{_esc(edgar_url)}" target="_blank" rel="noopener noreferrer">'
            f'SEC EDGAR (CIK {_esc(row["_cik"])}) ↗</a>'
        )

    profile_html = _company_profile_html(row)
    alert_html = (
        f'<div class="alert-bar">⚠️ <strong>Alerts:</strong> {_esc(" · ".join(alerts))}</div>'
        if alerts
        else ""
    )

    analyst_val = (
        f"{_fmt_price(row.get('_analyst_target'))} · {row.get('Fair Value Label (Analyst Targets)') or 'N/A'}"
        if row.get("_analyst_target") is not None
        else f"{row.get('Fair Value Label (Analyst Targets)') or 'N/A'}"
    )
    fv_breakdown_html = _fv_cards_html(row.get("_fv_breakdown")) if source_kind == "free" else ""

    r_now = row.get("Return on Invested Capital")
    r_5y = row.get("Avg Return on Invested Capital (5y)")
    roic_erosion = r_now is not None and r_5y is not None and r_now < r_5y
    moat_badge = (
        '<div class="moat-note">↘ Current ROIC below 5y average — review moat trend</div>'
        if roic_erosion
        else ""
    )

    return f"""
    <tr class="detail-row" hidden>
      <td colspan="{col_count}">
        <div class="detail-card">
          {profile_html}
          {alert_html}
          <div class="tribunal-grid">
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Valuation · {ev.get('n_val', 0)} for / {ev.get('v_c', 0)} against</span>
                <span class="pill {_price_pill_class(pr_lbl)}">{_esc(pr_lbl)}</span>
              </div>
              <dl class="kv-list">
                <div><dt>{_metric_label_html('Price')}</dt><dd>{_esc(_fmt_price(row.get('Price, Current')))}</dd></div>
                <div><dt>{_metric_label_html('Fair Value')}</dt><dd{_dd_cls('Fair Value', row, upside=ev.get('upside'))}>{_esc(_fmt_price(row.get('Fair Value')))} ({_esc(up_s)})</dd></div>
                <div><dt>{_metric_label_html('Analyst Targets')}</dt><dd{_dd_cls('Fair Value Label (Analyst Targets)', row)}>{_esc(analyst_val)}</dd></div>
                <div><dt>{_metric_label_html('EV / EBIT')}</dt><dd{_dd_cls('EV / EBIT', row)}>{_esc(_fmt_num(row.get('EV / EBIT'), 1))}x</dd></div>
                <div><dt>{_metric_label_html('FCF Yield')}</dt><dd{_dd_cls('Free Cash Flow Yield', row)}>{_esc(_fmt_pct(row.get('Free Cash Flow Yield')))}</dd></div>
                <div><dt>{_metric_label_html('P/E Ratio')}</dt><dd{_dd_cls('P/E Ratio', row)}>{_esc(_fmt_num(row.get('P/E Ratio'), 1))}x</dd></div>
                <div><dt>{_metric_label_html('PEG Fwd')}</dt><dd{_dd_cls('PEG Ratio Fwd', row)}>{_esc(_fmt_num(row.get('PEG Ratio Fwd'), 2))}</dd></div>
              </dl>
              {fv_breakdown_html}
            </div>
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Quality · {ev.get('n_cal', 0)}/3 lenses</span>
                <span class="pill pill-blue">{_esc(q_lbl)}</span>
              </div>
              <div class="lens-row">{lens_html}</div>
              {moat_badge}
              <dl class="kv-list">
                <div><dt>{_metric_label_html('ROIC (LTM / 5y)')}</dt><dd><span class="{_metric_range_class('Return on Invested Capital', r_now, row=row)}">{_esc(_fmt_pct(r_now))}</span> / <span class="{_metric_range_class('Avg Return on Invested Capital (5y)', r_5y, row=row)}">{_esc(_fmt_pct(r_5y))}</span></dd></div>
                <div><dt>{_metric_label_html('ROE')}</dt><dd{_dd_cls('Return on Equity', row)}>{_esc(_fmt_pct(row.get('Return on Equity')))}</dd></div>
                <div><dt>{_metric_label_html('Gross Margin')}</dt><dd{_dd_cls('Gross Profit Margin', row)}>{_esc(_fmt_pct(row.get('Gross Profit Margin')))}</dd></div>
                <div><dt>{_metric_label_html('Rev CAGR (5y)')}</dt><dd{_dd_cls('Revenue CAGR (5y)', row)}>{_esc(_fmt_pct(row.get('Revenue CAGR (5y)')))}</dd></div>
                <div><dt>{_metric_label_html('Avg EPS Growth (5y)')}</dt><dd{_dd_cls('Avg EPS Growth (5y)', row)}>{_esc(_fmt_pct(row.get('Avg EPS Growth (5y)')))}</dd></div>
                <div><dt>{_metric_label_html('FCF / Net Income')}</dt><dd{_dd_cls('FCF / Net Income', row)}>{_esc(_fmt_num(row.get('FCF / Net Income'), 2))}</dd></div>
                <div><dt>{_metric_label_html('Buyback Yield')}</dt><dd{_dd_cls('Buyback Yield', row)}>{_esc(_fmt_pct(row.get('Buyback Yield')))}</dd></div>
              </dl>
            </div>
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Financial Health · {ev.get('n_sal', 0)}/3 signals</span>
                <span class="pill {_health_pill_class(hl_lbl)}">{_esc(hl_lbl)}</span>
              </div>
              <dl class="kv-list">
                <div><dt>{_metric_label_html('Piotroski F-Score')}</dt><dd{_dd_cls('Piotroski Score', row)}>{_esc(pio)}</dd></div>
                <div><dt>{_metric_label_html('Altman Z-Score')}</dt><dd{_dd_cls('Altman Z-Score', row)}>{_esc(_fmt_num(row.get('Altman Z-Score'), 2))}</dd></div>
                <div><dt>{_metric_label_html('Beneish M-Score')}</dt><dd{_dd_cls('Beneish M-Score', row)}>{_esc(_fmt_num(row.get('Beneish M-Score'), 2))}</dd></div>
                <div><dt>{_metric_label_html('Debt / Capital')}</dt><dd{_dd_cls('Total Debt / Total Capital', row)}>{_esc(_fmt_pct(row.get('Total Debt / Total Capital')))}</dd></div>
                <div><dt>{_metric_label_html('Beta (5y)')}</dt><dd{_dd_cls('Beta (5 Year)', row)}>{_esc(_fmt_num(row.get('Beta (5 Year)'), 2))}</dd></div>
                <div><dt>{_metric_label_html('Health Label')}</dt><dd{_dd_cls('Overall Health Label', row)}>{_esc(row.get('Overall Health Label') or 'N/A')}</dd></div>
                <div><dt>{_metric_label_html('Market Cap')}</dt><dd>{_esc(_fmt_mcap_b(row.get('Market Cap (Adjusted)')))}</dd></div>
              </dl>
            </div>
          </div>
          <div class="detail-links">{' '.join(links)}</div>
        </div>
      </td>
    </tr>"""


def _sort_val(v: float | None) -> str:
    return "" if v is None else f"{v:.6f}"


def _alerts_cell_html(alerts: list[str]) -> str:
    if not alerts:
        return '<span class="muted">—</span>'
    pills = []
    for a in alerts[:2]:
        cls = "pill-red" if ("M-Score" in a or "Altman" in a) else "pill-amber"
        pills.append(f'<span class="pill {cls}">{_esc(a)}</span>')
    return " ".join(pills)


def _row_filter_tags(ev: dict[str, Any], alerts: list[str]) -> str:
    tags = []
    up = ev.get("upside")
    if up is not None and up >= 0.20:
        tags.append("undervalued")
    if ev.get("salud") == "EXCELENTE":
        tags.append("clean")
    if not alerts:
        tags.append("noalerts")
    return " ".join(tags)


def _build_deep_dive_rows(items: list[tuple[dict[str, Any], dict[str, Any]]], source_kind: str = "free") -> str:
    rows_html = []
    for idx, (row, ev) in enumerate(items, start=1):
        tk = str(row.get("Ticker") or "")
        nm = str(row.get("Name") or tk).strip()
        sector = str(row.get("_sector") or "").strip()
        industry = str(row.get("_industry") or "").strip()
        hlth = HEALTH_EN.get(ev["salud"], ev["salud"])
        pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
        up = ev.get("upside")
        price = row.get("Price, Current")
        fv = row.get("Fair Value")
        alerts = _translate_alerts(row, ev)
        fv_html = _fv_gauge_html(fv, up, spread=row.get("_fv_spread"), show_spread=(source_kind == "free"))
        search_txt = f"{tk} {nm} {sector} {industry} {' '.join(alerts)}".lower()
        tags = _row_filter_tags(ev, alerts)
        rows_html.append(
            f"""
    <tr class="summary-row" data-search="{_esc(search_txt)}" data-sector="{_esc(sector)}" data-filter="{_esc(tags)}"
        data-idx="{idx}" data-score="{ev['punt']}" data-price="{_sort_val(price)}" data-fv="{_sort_val(fv)}"
        data-upside="{_sort_val(up)}" data-name="{_esc(nm.lower())}" tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}">{_ticker_link_html(row)}</td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_company_cell_html(nm, sector)}</td>
      <td class="num" data-sort="{ev['punt']}"><strong>{ev['punt']}/10</strong></td>
      <td class="num" data-sort="{_sort_val(price)}">{_esc(_fmt_price(price))}</td>
      <td class="col-fv" data-sort="{_sort_val(fv)}">{fv_html}</td>
      <td data-sort="{_esc(pr_lbl)}"><span class="pill {_price_pill_class(pr_lbl)}">{_esc(pr_lbl)}</span></td>
      <td data-sort="{_esc(hlth)}"><span class="pill {_health_pill_class(hlth)}">{_esc(hlth)}</span></td>
      <td class="col-notes" data-sort="{_esc(' '.join(alerts))}">{_alerts_cell_html(alerts)}</td>
    </tr>"""
            + _detail_panel_html(row, ev, col_count=9, source_kind=source_kind)
        )
    return "\n".join(rows_html)


def _build_watchlist_rows(items: list[tuple[dict[str, Any], dict[str, Any]]], source_kind: str = "free") -> str:
    rows_html = []
    for idx, (row, ev) in enumerate(items, start=1):
        tk = str(row.get("Ticker") or "")
        nm = str(row.get("Name") or tk).strip()
        sector = str(row.get("_sector") or "").strip()
        industry = str(row.get("_industry") or "").strip()
        pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
        hlth = HEALTH_EN.get(ev["salud"], ev["salud"])
        up = ev.get("upside")
        price = row.get("Price, Current")
        fv = row.get("Fair Value")
        mcap = row.get("Market Cap (Adjusted)")
        alerts = _translate_alerts(row, ev)
        fv_html = _fv_gauge_html(fv, up, spread=row.get("_fv_spread"), show_spread=(source_kind == "free"))
        search_txt = f"{tk} {nm} {sector} {industry} {' '.join(alerts)}".lower()
        tags = _row_filter_tags(ev, alerts)
        rows_html.append(
            f"""
    <tr class="summary-row" data-search="{_esc(search_txt)}" data-sector="{_esc(sector)}" data-filter="{_esc(tags)}"
        data-idx="{idx}" data-score="{ev['punt']}" data-price="{_sort_val(price)}" data-fv="{_sort_val(fv)}"
        data-upside="{_sort_val(up)}" data-name="{_esc(nm.lower())}" tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}">{_ticker_link_html(row)}</td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_company_cell_html(nm, sector)}</td>
      <td class="num" data-sort="{_sort_val(mcap)}">{_esc(_fmt_mcap_b(mcap))}</td>
      <td class="num" data-sort="{ev['punt']}">{ev['punt']}/10</td>
      <td class="num" data-sort="{_sort_val(price)}">{_esc(_fmt_price(price))}</td>
      <td class="col-fv" data-sort="{_sort_val(fv)}">{fv_html}</td>
      <td data-sort="{_esc(pr_lbl)}"><span class="pill {_price_pill_class(pr_lbl)}">{_esc(pr_lbl)}</span></td>
      <td data-sort="{_esc(hlth)}"><span class="pill {_health_pill_class(hlth)}">{_esc(hlth)}</span></td>
    </tr>"""
            + _detail_panel_html(row, ev, col_count=9, source_kind=source_kind)
        )
    return "\n".join(rows_html)


def _sector_options_html(rows: list[dict[str, Any]]) -> str:
    sectors = sorted({str(r.get("_sector")).strip() for r in rows if r.get("_sector")})
    opts = ['<option value="">All Sectors</option>']
    for s in sectors:
        opts.append(f'<option value="{_esc(s)}">{_esc(s)}</option>')
    return "".join(opts)


def _guide_section_html() -> str:
    return f"""
  <section data-tab-panel="guide" class="guide-wrap" hidden>
    <div class="guide-card">
      <h3>Philosophy — Quality First, Then Safety, Then Price</h3>
      <p>The canonical AAI 3-tribunal engine evaluates every company in strict sequence: <strong>Quality</strong> is the entry gate (without Excellent quality, a stock cannot enter Deep Dive or Watchlist), <strong>Financial Health</strong> is the safety belt (anti-bankruptcy and accounting red-flag screen), and <strong>Valuation</strong> decides whether to research immediately or wait on the Watchlist.</p>
    </div>
    <div class="guide-card">
      <h3>Categories &amp; 3-Tribunal Thresholds</h3>
      <ul>
        <li><strong>Deep Dive:</strong> Excellent quality (3/3 lenses) + solid health (Excellent or Mixed) + attractive price (Deep Value or Cheap). Literal meaning: <em>research thoroughly</em>, not buy.</li>
        <li><strong>Watchlist:</strong> Excellent quality + solid health, waiting for a better price (Mixed or Expensive).</li>
        <li><strong>Quality (3 lenses):</strong> Greenblatt (ROIC ≥ 20% LTM &amp; 5y avg) · MSCI (ROE ≥ 15% &amp; Debt/Cap ≤ 60%) · AQR (Profitability, 5y Growth, Safety, Share Buybacks).</li>
        <li><strong>Financial Health (3 signals):</strong> Piotroski F-Score ≥ 7 · Altman Z-Score ≥ 3 (&lt; 1.81 forces Weak) · Beneish M-Score ≤ -1.78.</li>
        <li><strong>Valuation (4 judges, net vote):</strong> EV/EBIT ≤ 10 (positive) · Fair Value upside ≥ +20% · FCF Yield ≥ 4% · Analyst consensus (Bargain/Undervalued).</li>
      </ul>
    </div>
    <div class="guide-card">
      <h3>Deep Dive Qualitative Checklist — The Human Half</h3>
      <p>Numbers are only half the work. Before making any decision on a Deep Dive candidate, answer these 8 questions:</p>
      <ol>
        <li><strong>How does it make money?</strong> Explain the business model in one plain sentence.</li>
        <li><strong>What is the moat?</strong> What protects returns on capital from competitors?</li>
        <li><strong>Why is it cheap?</strong> The market rarely gives away quality for free — separate temporary headwinds from structural decay.</li>
        <li><strong>What could break it in 5–10 years?</strong> Disruption, regulation, technological shifts, customer concentration.</li>
        <li><strong>Are returns improving or eroding?</strong> Check ROIC vs. 5y average first — declining ROIC is often an early moat warning.</li>
        <li><strong>Check the Fair Value spread:</strong> Open the company profile (InvestingPro / SEC EDGAR) and inspect the range of valuation models; wide spread demands a larger margin of safety.</li>
        <li><strong>Inspect M-Score / health alerts:</strong> If Beneish M-Score flags, inspect revenue recognition, receivables, and cash conversion closely.</li>
        <li><strong>Circle of competence:</strong> If you don't truly understand the business, skip it — new candidates appear every run.</li>
      </ol>
    </div>
    <div class="guide-card">
      <h3>Metric Reference &amp; Target Ranges</h3>
      <p>Hover or tap any <code>?</code> icon next to a metric inside any expanded company card for a quick reminder, or browse the complete glossary below (loaded from <code>metric_definitions.json</code>):</p>
      <div class="table-wrap">
        <table class="cmp-table glossary-table">
          <thead><tr><th>Metric</th><th>Category</th><th>What It Measures</th><th>Target Ranges</th></tr></thead>
          <tbody>{_metric_glossary_rows_html()}</tbody>
        </table>
      </div>
    </div>
  </section>
"""


_COMMON_CSS = """
  :root {
    --bg: #0d1117;
    --surface: #161b22;
    --surface-2: #1c222b;
    --border: #30363d;
    --text: #e6edf3;
    --muted: #8b949e;
    --accent: #58a6ff;
    --green-bg: rgba(46, 160, 67, 0.18);
    --green-fg: #56d364;
    --amber-bg: rgba(210, 153, 34, 0.18);
    --amber-fg: #e3b341;
    --red-bg: rgba(248, 81, 73, 0.18);
    --red-fg: #ff7b72;
    --blue-bg: rgba(56, 139, 253, 0.18);
    --blue-fg: #79c0ff;
    --hover: rgba(88, 166, 255, 0.08);
  }
  body.light {
    --bg: #f6f8fa;
    --surface: #ffffff;
    --surface-2: #f0f3f6;
    --border: #d0d7de;
    --text: #1f2328;
    --muted: #59636e;
    --accent: #0969da;
    --green-bg: #dafbe1;
    --green-fg: #116329;
    --amber-bg: #fff8c5;
    --amber-fg: #9a6700;
    --red-bg: #ffebe9;
    --red-fg: #cf222e;
    --blue-bg: #ddf4ff;
    --blue-fg: #0969da;
    --hover: rgba(9, 105, 218, 0.06);
  }
  * { box-sizing: border-box; }
  html { scroll-behavior: smooth; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.5;
  }
  .container { max-width: 1340px; margin: 0 auto; padding: 24px 20px 64px; }
  header {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    margin-bottom: 16px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 16px;
  }
  .hdr-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  h1 { margin: 0 0 6px; font-size: 1.5rem; }
  .meta { color: var(--muted); font-size: 0.88rem; margin: 0; }
  .muted { color: var(--muted); }
  .warn-banner {
    background: var(--red-bg);
    border: 1px solid var(--red-fg);
    color: var(--red-fg);
    border-radius: 10px;
    padding: 12px 16px;
    margin-bottom: 16px;
    font-size: 0.88rem;
  }
  .funnel-row {
    display: flex;
    align-items: stretch;
    gap: 10px;
    flex-wrap: wrap;
    margin-bottom: 12px;
  }
  .funnel-stage {
    flex: 1 1 180px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 11px 15px;
  }
  .funnel-stage.hl { border-color: var(--green-fg); background: var(--green-bg); }
  .funnel-stage .fn-n { font-size: 1.55rem; font-weight: 800; line-height: 1.1; }
  .funnel-stage.hl .fn-n { color: var(--green-fg); }
  .funnel-stage .fn-l { font-size: 0.76rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; margin-top: 4px; }
  .funnel-arrow { align-self: center; color: var(--muted); font-size: 1.3rem; font-weight: 700; }
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(145px, 1fr));
    gap: 10px;
    margin-bottom: 16px;
  }
  .kpi {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 14px;
  }
  .kpi-label { color: var(--muted); font-size: 0.73rem; text-transform: uppercase; letter-spacing: 0.04em; }
  .kpi-val { font-size: 1.22rem; font-weight: 700; margin-top: 2px; }
  .kpi-sub { font-size: 0.73rem; color: var(--muted); margin-top: 2px; }

  /* Tabs Bar */
  .tabs-bar {
    display: flex;
    flex-wrap: wrap;
    gap: 8px;
    border-bottom: 2px solid var(--border);
    padding-bottom: 10px;
    margin-bottom: 14px;
  }
  .tab-btn {
    padding: 8px 15px;
    border-radius: 9px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--muted);
    font-size: 0.88rem;
    font-weight: 600;
    cursor: pointer;
    display: inline-flex;
    align-items: center;
    gap: 7px;
  }
  .tab-btn:hover { color: var(--text); border-color: var(--accent); }
  .tab-btn.active {
    background: var(--blue-bg);
    border-color: var(--accent);
    color: var(--blue-fg);
  }
  .tab-cnt {
    font-size: 0.76rem;
    padding: 1px 7px;
    border-radius: 999px;
    background: var(--surface-2);
    color: var(--muted);
  }
  .tab-btn.active .tab-cnt { background: rgba(88, 166, 255, 0.25); color: var(--blue-fg); }

  .toolbar {
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--bg);
    padding: 10px 0 12px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 18px;
  }
  .search-input, .select-input {
    padding: 7px 11px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.86rem;
  }
  .search-input { flex: 1 1 200px; }
  .search-input:focus, .select-input:focus { outline: 2px solid var(--accent); border-color: transparent; }
  .btn {
    padding: 7px 11px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.83rem;
    cursor: pointer;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }
  .btn:hover { background: var(--surface-2); border-color: var(--accent); }
  .btn.active { background: var(--blue-bg); border-color: var(--accent); color: var(--blue-fg); font-weight: 600; }
  .toggle-wrap {
    display: inline-flex;
    align-items: center;
    gap: 6px;
    padding: 6px 10px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    font-size: 0.82rem;
    cursor: pointer;
    user-select: none;
  }
  .toggle-wrap input { accent-color: var(--accent); cursor: pointer; }
  .match-counter { font-size: 0.8rem; color: var(--muted); margin-left: auto; }
  .card-section { margin-bottom: 28px; }
  .section-hdr { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 10px; margin-bottom: 10px; }
  h2 { margin: 0 0 3px; font-size: 1.18rem; display: flex; align-items: center; gap: 8px; }
  .count-badge {
    font-size: 0.78rem;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 1px 9px;
    color: var(--muted);
  }
  .subtitle { margin: 0; color: var(--muted); font-size: 0.85rem; }
  .list-fv-summary {
    padding: 6px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    font-size: 0.84rem;
  }
  .list-fv-summary.fv-under .fv-lbl-inline, .fv-under .fv-lbl-inline { color: var(--green-fg); }
  .list-fv-summary.fv-fair .fv-lbl-inline, .fv-fair .fv-lbl-inline { color: var(--amber-fg); }
  .list-fv-summary.fv-over .fv-lbl-inline, .fv-over .fv-lbl-inline { color: var(--red-fg); }
  .table-wrap {
    overflow-x: auto;
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--surface);
  }
  table.data-table { width: 100%; border-collapse: collapse; font-size: 0.88rem; }
  table.data-table th, table.data-table td {
    padding: 9px 11px;
    border-bottom: 1px solid var(--border);
    text-align: left;
    white-space: nowrap;
  }
  table.data-table td.col-name { white-space: normal; min-width: 195px; }
  table.data-table td.col-notes { white-space: normal; min-width: 150px; }
  .co-name { font-weight: 500; }
  .sec-sub { font-size: 0.74rem; color: var(--muted); margin-top: 1px; }
  table.data-table thead th {
    background: var(--surface-2);
    color: var(--muted);
    font-weight: 600;
    font-size: 0.75rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    user-select: none;
  }
  table.data-table thead th.sortable { cursor: pointer; }
  table.data-table thead th.sortable::after { content: " ⇅"; font-size: 0.68rem; opacity: 0.45; }
  table.data-table thead th.sortable:hover { color: var(--text); }
  table.data-table thead th.sortable:hover::after { opacity: 0.9; }
  table.data-table thead th.sort-asc::after { content: " ▲"; opacity: 1; color: var(--accent); }
  table.data-table thead th.sort-desc::after { content: " ▼"; opacity: 1; color: var(--accent); }
  .num { text-align: right !important; font-variant-numeric: tabular-nums; }
  .num-pos { color: var(--green-fg); }
  .num-neg { color: var(--red-fg); }
  .num-warn { color: var(--amber-fg); }
  tr.summary-row { cursor: pointer; transition: background 0.12s; }
  tr.summary-row:hover { background: var(--hover); }
  tr.summary-row.expanded { background: var(--surface-2); }
  tr.summary-row.row-diff { background: rgba(210, 153, 34, 0.08); }
  tr.summary-row.row-diff:hover { background: rgba(210, 153, 34, 0.15); }
  tr.summary-row.row-diff td:first-child { box-shadow: inset 3px 0 0 var(--amber-fg); }
  tr.summary-row.row-fv-diff td:first-child { box-shadow: inset 3px 0 0 var(--blue-fg); }
  .tk-link { color: var(--accent); text-decoration: none; border-bottom: 1px dashed rgba(88, 166, 255, 0.45); }
  .tk-link:hover { border-bottom-style: solid; }
  .chev { display: inline-block; width: 12px; color: var(--muted); transition: transform 0.15s; }
  tr.summary-row.expanded .chev { transform: rotate(90deg); color: var(--accent); }

  /* InvestingPro-style Fair Value Gauge Cell */
  .col-fv { min-width: 138px; }
  .fv-cell { display: flex; flex-direction: column; align-items: flex-end; gap: 2px; line-height: 1.2; }
  .fv-top { display: flex; align-items: baseline; gap: 5px; font-variant-numeric: tabular-nums; }
  .fv-val { font-weight: 700; font-size: 0.9rem; }
  .fv-sub { font-size: 0.74rem; color: var(--muted); }
  .fv-lbl { font-size: 0.73rem; font-weight: 600; }
  .fv-under .fv-val, .fv-under .fv-lbl { color: var(--green-fg); }
  .fv-fair .fv-val, .fv-fair .fv-lbl { color: var(--amber-fg); }
  .fv-over .fv-val, .fv-over .fv-lbl { color: var(--red-fg); }
  .fv-spread { font-size: 0.66rem !important; padding: 1px 5px !important; }
  .fv-mode-pct { display: none; }
  body.fv-pct-mode .fv-mode-usd { display: none; }
  body.fv-pct-mode .fv-mode-pct { display: inline; }
  .fv-bar-wrap { position: relative; width: 108px; height: 9px; margin-top: 2px; }
  .fv-bar {
    position: absolute;
    left: 0; right: 0; top: 4px;
    height: 4px;
    border-radius: 999px;
    background: linear-gradient(90deg, #2ea043 0%, #d29922 50%, #f85149 100%);
  }
  .fv-ptr {
    position: absolute;
    top: 0;
    width: 0; height: 0;
    transform: translateX(-50%);
    border-left: 4px solid transparent;
    border-right: 4px solid transparent;
    border-top: 6px solid var(--text);
  }

  tr.detail-row > td { padding: 0; background: var(--bg); }
  .detail-card { padding: 16px 18px; border-bottom: 1px solid var(--border); }
  .profile-box {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 10px 14px;
    margin-bottom: 12px;
  }
  .profile-sector {
    display: inline-block;
    font-size: 0.74rem;
    font-weight: 700;
    text-transform: uppercase;
    letter-spacing: 0.04em;
    color: var(--blue-fg);
    background: var(--blue-bg);
    padding: 2px 8px;
    border-radius: 999px;
    margin-bottom: 5px;
  }
  .profile-summary { margin: 4px 0 0; font-size: 0.85rem; color: var(--text); line-height: 1.48; white-space: normal; }
  .alert-bar {
    background: var(--amber-bg);
    color: var(--amber-fg);
    border-radius: 8px;
    padding: 8px 12px;
    margin-bottom: 12px;
    font-size: 0.85rem;
  }
  .moat-note {
    font-size: 0.78rem;
    color: var(--amber-fg);
    background: var(--amber-bg);
    border-radius: 6px;
    padding: 4px 8px;
    margin-bottom: 8px;
  }
  .tribunal-grid { display: grid; grid-template-columns: repeat(auto-fit, minmax(290px, 1fr)); gap: 14px; }
  .tribunal-box {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px 14px;
  }
  .tribunal-hdr {
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-weight: 700;
    font-size: 0.88rem;
    margin-bottom: 10px;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }
  .lens-row { display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }
  .kv-list { margin: 0; display: grid; gap: 5px; font-size: 0.84rem; }
  .kv-list > div { display: flex; justify-content: space-between; gap: 12px; align-items: baseline; }
  .kv-list dt { color: var(--muted); }
  .kv-list dd { margin: 0; font-weight: 600; text-align: right; font-variant-numeric: tabular-nums; }
  .m-lbl { display: inline-flex; align-items: center; gap: 5px; }
  .tip {
    position: relative;
    display: inline-flex;
    align-items: center;
    justify-content: center;
    width: 15px;
    height: 15px;
    border-radius: 999px;
    border: 1px solid var(--border);
    background: var(--surface-2);
    color: var(--muted);
    font-size: 0.68rem;
    font-weight: 700;
    cursor: help;
    line-height: 1;
    flex: none;
  }
  .tip:hover, .tip:focus { color: var(--accent); border-color: var(--accent); outline: none; }
  .tip-box {
    display: none;
    position: absolute;
    left: 0;
    bottom: calc(100% + 8px);
    z-index: 60;
    width: 280px;
    white-space: normal;
    text-align: left;
    padding: 9px 11px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.78rem;
    font-weight: 400;
    line-height: 1.45;
    box-shadow: 0 8px 24px rgba(0, 0, 0, 0.35);
    pointer-events: none;
  }
  .tip:hover .tip-box, .tip:focus .tip-box { display: block; }
  .tip-rng { display: block; margin-top: 5px; padding-top: 5px; border-top: 1px solid var(--border); color: var(--muted); }
  .glossary-table td { white-space: normal !important; vertical-align: top; }
  .sub-label { margin: 10px 0 6px; font-size: 0.76rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; }
  .fv-grid { display: grid; grid-template-columns: repeat(4, 1fr); gap: 6px; }
  .fv-chip {
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 8px;
    text-align: center;
  }
  .fv-k { display: block; font-size: 0.72rem; color: var(--muted); }
  .fv-v { display: block; font-size: 0.84rem; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }
  .cmp-table { width: 100%; border-collapse: collapse; font-size: 0.84rem; margin-top: 8px; }
  .cmp-table th, .cmp-table td { padding: 6px 10px; border-bottom: 1px solid var(--border); }
  .cmp-table th { color: var(--muted); font-weight: 600; text-align: left; background: var(--surface-2); }
  .cmp-table tr.diff-row td { background: rgba(210, 153, 34, 0.14); font-weight: 600; }
  .cmp-table tr.diff-row td:first-child { box-shadow: inset 3px 0 0 var(--amber-fg); }
  .detail-links { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }
  .ext-btn {
    padding: 6px 11px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--accent);
    text-decoration: none;
    font-size: 0.82rem;
    font-weight: 600;
  }
  .ext-btn.ext-primary { background: var(--blue-bg); border-color: var(--accent); color: var(--blue-fg); }
  .ext-btn:hover { background: var(--surface-2); border-color: var(--accent); }
  .pill {
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.75rem;
    font-weight: 600;
  }
  .pill-green { background: var(--green-bg); color: var(--green-fg); }
  .pill-amber { background: var(--amber-bg); color: var(--amber-fg); }
  .pill-red { background: var(--red-bg); color: var(--red-fg); }
  .pill-blue { background: var(--blue-bg); color: var(--blue-fg); }
  .empty-msg { text-align: center; color: var(--muted); padding: 28px !important; white-space: normal !important; }
  .guide-wrap { display: grid; gap: 16px; margin-bottom: 28px; }
  .guide-card {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 16px 20px;
  }
  .guide-card h3 { margin: 0 0 8px; font-size: 1rem; color: var(--accent); }
  .guide-card p, .guide-card li { font-size: 0.9rem; color: var(--text); }
  .guide-card ul, .guide-card ol { margin: 6px 0; padding-left: 20px; display: grid; gap: 6px; }
  footer { border-top: 1px solid var(--border); padding-top: 16px; color: var(--muted); font-size: 0.84rem; }
  footer ul { margin: 8px 0 12px; padding-left: 18px; }
"""

_COMMON_JS = """
(() => {
  const toggleRow = (row, forceState) => {
    const detail = row.nextElementSibling;
    if (!detail || !detail.classList.contains("detail-row")) return;
    const expand = forceState !== undefined ? forceState : detail.hidden;
    detail.hidden = !expand;
    row.classList.toggle("expanded", expand);
    row.setAttribute("aria-expanded", String(expand));
  };

  document.querySelectorAll("tr.summary-row").forEach((row) => {
    row.addEventListener("click", (e) => {
      if (e.target.closest("a, .tip")) return;
      toggleRow(row);
    });
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggleRow(row);
      }
    });
  });

  const activePanel = () => document.querySelector("[data-tab-panel]:not([hidden])");

  document.getElementById("expand-all")?.addEventListener("click", () => {
    activePanel()?.querySelectorAll("tr.summary-row").forEach((row) => {
      if (!row.hidden) toggleRow(row, true);
    });
  });

  document.getElementById("collapse-all")?.addEventListener("click", () => {
    activePanel()?.querySelectorAll("tr.summary-row").forEach((row) => toggleRow(row, false));
  });

  document.getElementById("theme-toggle")?.addEventListener("click", () => {
    document.body.classList.toggle("light");
  });

  document.getElementById("fv-pct-toggle")?.addEventListener("change", (e) => {
    document.body.classList.toggle("fv-pct-mode", e.target.checked);
  });

  let activeFilter = "all";
  const applyFilters = () => {
    const q = (document.getElementById("search-box")?.value || "").trim().toLowerCase();
    const sec = document.getElementById("sector-filter")?.value || "";
    const panel = activePanel();
    let shown = 0, total = 0;
    document.querySelectorAll("tr.summary-row").forEach((row) => {
      const inActive = panel ? panel.contains(row) : true;
      const textMatch = !q || (row.dataset.search || "").includes(q);
      const secMatch = !sec || (row.dataset.sector || "") === sec;
      const tags = (row.dataset.filter || "").split(" ").filter(Boolean);
      const catMatch = activeFilter === "all" || tags.includes(activeFilter);
      const show = textMatch && secMatch && catMatch;
      row.hidden = !show;
      if (inActive) {
        total++;
        if (show) shown++;
      }
      const detail = row.nextElementSibling;
      if (detail && detail.classList.contains("detail-row") && !show) {
        detail.hidden = true;
        row.classList.remove("expanded");
        row.setAttribute("aria-expanded", "false");
      }
    });
    const counter = document.getElementById("match-counter");
    if (counter) {
      counter.textContent = total > 0 ? `Showing ${shown} of ${total}` : "";
    }
  };

  document.querySelectorAll("[data-tab-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tabBtn;
      document.querySelectorAll("[data-tab-btn]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      document.querySelectorAll("[data-tab-panel]").forEach((p) => {
        p.hidden = p.dataset.tabPanel !== target;
      });
      const tb = document.getElementById("main-toolbar");
      if (tb) tb.hidden = target === "guide";
      applyFilters();
    });
  });

  document.getElementById("search-box")?.addEventListener("input", applyFilters);
  document.getElementById("sector-filter")?.addEventListener("change", applyFilters);
  document.querySelectorAll("[data-filter-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFilter = btn.dataset.filterBtn || "all";
      document.querySelectorAll("[data-filter-btn]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      applyFilters();
    });
  });

  const sortTableByKey = (table, key, dir, isStr) => {
    const tbody = table.querySelector("tbody");
    if (!tbody) return;
    const pairs = [];
    const rows = Array.from(tbody.children);
    for (let i = 0; i < rows.length; i++) {
      if (rows[i].classList.contains("summary-row")) {
        const next = rows[i + 1]?.classList.contains("detail-row") ? rows[i + 1] : null;
        pairs.push([rows[i], next]);
      }
    }
    pairs.sort((a, b) => {
      const av = a[0].dataset[key] ?? "";
      const bv = b[0].dataset[key] ?? "";
      if (isStr) return dir === "asc" ? av.localeCompare(bv) : bv.localeCompare(av);
      const an = av === "" ? -Infinity : Number(av);
      const bn = bv === "" ? -Infinity : Number(bv);
      return dir === "asc" ? an - bn : bn - an;
    });
    pairs.forEach(([summary, detail]) => {
      tbody.appendChild(summary);
      if (detail) tbody.appendChild(detail);
    });
  };

  document.getElementById("sort-select")?.addEventListener("change", (e) => {
    const val = e.target.value;
    if (!val) return;
    const [key, dir, kind] = val.split(":");
    const isStr = kind === "str";
    document.querySelectorAll("table.data-table").forEach((tbl) => {
      tbl.querySelectorAll("thead th.sortable").forEach((h) => h.classList.remove("sort-asc", "sort-desc"));
      sortTableByKey(tbl, key, dir, isStr);
    });
  });

  document.querySelectorAll("table.data-table").forEach((table) => {
    const tbody = table.querySelector("tbody");
    const headers = table.querySelectorAll("thead th.sortable");
    headers.forEach((th) => {
      th.addEventListener("click", () => {
        const colIdx = Number(th.dataset.col);
        const type = th.dataset.type || "str";
        const asc = !th.classList.contains("sort-asc");
        headers.forEach((h) => h.classList.remove("sort-asc", "sort-desc"));
        th.classList.add(asc ? "sort-asc" : "sort-desc");

        const pairs = [];
        const rows = Array.from(tbody.children);
        for (let i = 0; i < rows.length; i++) {
          if (rows[i].classList.contains("summary-row")) {
            const next = rows[i + 1]?.classList.contains("detail-row") ? rows[i + 1] : null;
            pairs.push([rows[i], next]);
          }
        }

        pairs.sort((a, b) => {
          const av = a[0].children[colIdx]?.dataset.sort ?? "";
          const bv = b[0].children[colIdx]?.dataset.sort ?? "";
          if (type === "num") {
            const an = av === "" ? -Infinity : Number(av);
            const bn = bv === "" ? -Infinity : Number(bv);
            return asc ? an - bn : bn - an;
          }
          return asc ? av.localeCompare(bv) : bv.localeCompare(av);
        });

        pairs.forEach(([summary, detail]) => {
          tbody.appendChild(summary);
          if (detail) tbody.appendChild(detail);
        });
      });
    });
  });

  applyFilters();
})();
"""


def generate_html_report(
    evaluated: list[tuple[dict[str, Any], dict[str, Any]]],
    outpath: str | Path,
    timestamp: str,
    mode_label: str,
    keep_buckets: list[str],
    cloud_stats: dict[str, Any] | None = None,
    edgar_hits: int = 0,
    errors: int = 0,
    source_kind: str = "free",
    missing_cols: list[str] | None = None,
    suspicious_pct_cols: list[str] | None = None,
) -> Path:
    """Writes a self-contained, tabbed interactive HTML screening report (Free or InvestingPro)."""
    out = Path(outpath)
    out.parent.mkdir(parents=True, exist_ok=True)

    counts = Counter(
        ("Excluded" if ev.get("sectx") else "Fund/ETF") if ev["fund"] else ev["balde"]
        for _, ev in evaluated
    )
    non_funds = [(row, ev) for row, ev in evaluated if not ev["fund"]]
    sectx_cnt = counts["Excluded"]
    funds_cnt = counts["Fund/ETF"]
    analizadas = len(non_funds) + sectx_cnt
    exc_cnt = sum(1 for _, ev in non_funds if ev["cal"] == "EXCELENTE" and ev["salud"] != "DÉBIL")
    traps_cnt = sum(1 for _, ev in non_funds if "Posible trampa" in (ev.get("alertas") or ""))

    dd_items = [(row, ev) for row, ev in non_funds if ev["balde"] == "Deep Dive"]
    wl_items = [(row, ev) for row, ev in non_funds if ev["balde"] == "Watchlist"]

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

    ts_display = timestamp.replace("_", " ")
    warn_banners = []
    if missing_cols:
        warn_banners.append(
            f'<div class="warn-banner">⚠️ <strong>Missing {len(missing_cols)} indicator(s) in export:</strong> '
            f"{_esc(' · '.join(missing_cols))} — add these exact column names in InvestingPro and re-export.</div>"
        )
    if suspicious_pct_cols:
        warn_banners.append(
            f'<div class="warn-banner">⚠️ <strong>Percentage format warning:</strong> '
            f"{_esc(', '.join(suspicious_pct_cols))} do not appear to be in decimal format.</div>"
        )

    if source_kind == "pro":
        title = f"StockLens InvestingPro — From {analizadas:,} Stocks to {len(dd_items)} Candidates"
        engine_meta = f"{ts_display} · {mode_label} · InvestingPro Export + Canonical AAI Motor (v1 r13)"
        funnel_note = f"{analizadas:,} companies analyzed · {funds_cnt} funds/ETFs excluded · {sectx_cnt} Financials/Utilities omitted"
        fv_note = (
            "<strong>Fair Value &amp; Health:</strong> Sourced directly from the InvestingPro export and evaluated "
            "through the untouched canonical AAI 3-tribunal engine. Click any ticker to open its InvestingPro page."
        )
    else:
        title = f"StockLens Free Screener — From {analizadas:,} Candidates to {len(dd_items)} Deep Dives"
        engine_meta = f"{ts_display} · {mode_label} · SEC EDGAR XBRL + yfinance + Canonical AAI Motor (v1 r13)"
        funnel_note = (
            f"Cloud pre-filter: {cloud_stats['cloud_total']} matches "
            f"(ROE ≥ {cloud_stats['min_roe']}%, ROTC ≥ {cloud_stats['min_rotc']}%) · "
            f"{cloud_stats['excluded_sector']} Financials/Utilities excluded · "
            f"{len(evaluated)} evaluated ({edgar_hits} SEC EDGAR XBRL, {errors} errors)"
            if cloud_stats
            else f"{len(evaluated)} evaluated ({edgar_hits} SEC EDGAR XBRL, {errors} errors)"
        )
        fv_note = (
            "<strong>Transparent Fair Value (4-Model Median):</strong> 2-stage FCF DCF (CAPM WACC), "
            "sector/quality-adjusted EV/EBIT, EV/EBITDA (resilient to M&amp;A amortization), and LTM/Forward P/E, "
            "calibrated for forward earnings trajectory. Amber <code>±Nx</code> tags mark wide internal model spread (≥ 2.0x)."
        )

    extra_kpis = ""
    if sectx_cnt:
        extra_kpis += (
            f'<div class="kpi"><div class="kpi-label">Omitted (Fin/Util)</div>'
            f'<div class="kpi-val">{sectx_cnt}</div><div class="kpi-sub">Analyzed separately</div></div>'
        )
    if source_kind == "pro":
        extra_kpis += f'<div class="kpi"><div class="kpi-label">Funds / ETFs</div><div class="kpi-val">{funds_cnt}</div></div>'
    else:
        extra_kpis += f'<div class="kpi"><div class="kpi-label">SEC EDGAR XBRL</div><div class="kpi-val">{edgar_hits}</div></div>'

    all_kept_rows = [r for r, _ in dd_items] + [r for r, _ in wl_items]
    sector_opts = _sector_options_html(all_kept_rows)

    show_dd = "Deep Dive" in keep_buckets
    show_wl = "Watchlist" in keep_buckets
    first_tab = "dd" if show_dd else ("wl" if show_wl else "guide")

    tabs_html = []
    if show_dd:
        tabs_html.append(
            f'<button class="tab-btn{" active" if first_tab == "dd" else ""}" data-tab-btn="dd" type="button">'
            f'Deep Dive <span class="tab-cnt">{len(dd_items)}</span></button>'
        )
    if show_wl:
        tabs_html.append(
            f'<button class="tab-btn{" active" if first_tab == "wl" else ""}" data-tab-btn="wl" type="button">'
            f'Watchlist <span class="tab-cnt">{len(wl_items)}</span></button>'
        )
    tabs_html.append('<button class="tab-btn" data-tab-btn="guide" type="button">How to Read &amp; Glossary</button>')

    dd_section = ""
    if show_dd:
        dd_body = (
            _build_deep_dive_rows(dd_items, source_kind=source_kind)
            if dd_items
            else '<tr><td colspan="9" class="empty-msg">No companies qualified for Deep Dive in this run.</td></tr>'
        )
        dd_section = f"""
  <section data-tab-panel="dd" class="card-section"{'' if first_tab == 'dd' else ' hidden'}>
    <div class="section-hdr">
      <div>
        <h2>Deep Dive <span class="count-badge">{len(dd_items)}</span></h2>
        <p class="subtitle">Excellent quality (3/3 lenses) + solid health + attractive valuation. Click column headers to sort; click any row to inspect profile &amp; 25 metrics.</p>
      </div>
      {_list_fv_summary(dd_items, 'Deep Dive')}
    </div>
    <div class="table-wrap">
      <table class="data-table" id="table-dd">
        <thead>
          <tr>
            <th class="num sortable" data-col="0" data-type="num">#</th>
            <th class="sortable" data-col="1" data-type="str">Ticker</th>
            <th class="sortable" data-col="2" data-type="str">Company</th>
            <th class="num sortable" data-col="3" data-type="num">Score</th>
            <th class="num sortable" data-col="4" data-type="num">Price</th>
            <th class="num sortable" data-col="5" data-type="num">Fair Value</th>
            <th class="sortable" data-col="6" data-type="str">Valuation</th>
            <th class="sortable" data-col="7" data-type="str">Health</th>
            <th class="sortable" data-col="8" data-type="str">Alerts</th>
          </tr>
        </thead>
        <tbody>{dd_body}</tbody>
      </table>
    </div>
  </section>"""

    wl_section = ""
    if show_wl:
        wl_body = (
            _build_watchlist_rows(wl_items, source_kind=source_kind)
            if wl_items
            else '<tr><td colspan="9" class="empty-msg">No companies qualified for Watchlist in this run.</td></tr>'
        )
        wl_section = f"""
  <section data-tab-panel="wl" class="card-section"{'' if first_tab == 'wl' else ' hidden'}>
    <div class="section-hdr">
      <div>
        <h2>Watchlist <span class="count-badge">{len(wl_items)}</span></h2>
        <p class="subtitle">Excellent quality + solid health, waiting for a better entry price (sorted by Market Cap). Click column headers to sort; click any row to expand.</p>
      </div>
      {_list_fv_summary(wl_items, 'Watchlist')}
    </div>
    <div class="table-wrap">
      <table class="data-table" id="table-wl">
        <thead>
          <tr>
            <th class="num sortable" data-col="0" data-type="num">#</th>
            <th class="sortable" data-col="1" data-type="str">Ticker</th>
            <th class="sortable" data-col="2" data-type="str">Company</th>
            <th class="num sortable" data-col="3" data-type="num">MCap</th>
            <th class="num sortable" data-col="4" data-type="num">Score</th>
            <th class="num sortable" data-col="5" data-type="num">Price</th>
            <th class="num sortable" data-col="6" data-type="num">Fair Value</th>
            <th class="sortable" data-col="7" data-type="str">Valuation</th>
            <th class="sortable" data-col="8" data-type="str">Health</th>
          </tr>
        </thead>
        <tbody>{wl_body}</tbody>
      </table>
    </div>
  </section>"""

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>{_esc(title)} ({_esc(ts_display)})</title>
<style>{_COMMON_CSS}</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>{_esc(title)}</h1>
      <p class="meta">{_esc(engine_meta)}</p>
      <p class="meta">{_esc(funnel_note)}</p>
    </div>
    <div class="hdr-actions">
      <button class="btn" id="theme-toggle" type="button">Light / Dark</button>
    </div>
  </header>

  {''.join(warn_banners)}

  <div class="funnel-row">
    <div class="funnel-stage"><div class="fn-n">{analizadas:,}</div><div class="fn-l">Companies Analyzed</div></div>
    <div class="funnel-arrow">→</div>
    <div class="funnel-stage"><div class="fn-n">{exc_cnt:,}</div><div class="fn-l">Excellent Quality &amp; Solid Health</div></div>
    <div class="funnel-arrow">→</div>
    <div class="funnel-stage hl"><div class="fn-n">{len(dd_items):,}</div><div class="fn-l">Deep Dive · Research Thoroughly</div></div>
  </div>

  <div class="kpi-grid">
    <div class="kpi"><div class="kpi-label">Deep Dive</div><div class="kpi-val" style="color:var(--green-fg)">{counts['Deep Dive']}</div></div>
    <div class="kpi"><div class="kpi-label">Watchlist</div><div class="kpi-val" style="color:var(--blue-fg)">{counts['Watchlist']}</div></div>
    <div class="kpi"><div class="kpi-label">Neutral</div><div class="kpi-val">{counts['Neutral']}</div></div>
    <div class="kpi"><div class="kpi-label">Discarded</div><div class="kpi-val" style="color:var(--red-fg)">{counts['Descartada']}</div><div class="kpi-sub">{traps_cnt} possible value traps</div></div>
    {extra_kpis}
  </div>

  <div class="tabs-bar">{''.join(tabs_html)}</div>

  <div class="toolbar" id="main-toolbar">
    <input id="search-box" class="search-input" type="search" placeholder="Search ticker, company, sector, or alert..." />
    <select id="sector-filter" class="select-input" aria-label="Filter by sector">{sector_opts}</select>
    <select id="sort-select" class="select-input" aria-label="Sort rows">
      <option value="idx:asc:num">Sort: Default</option>
      <option value="upside:desc:num">Sort: Upside (High → Low)</option>
      <option value="fv:desc:num">Sort: Fair Value ($ High → Low)</option>
      <option value="price:asc:num">Sort: Price ($ Low → High)</option>
      <option value="price:desc:num">Sort: Price ($ High → Low)</option>
      <option value="score:desc:num">Sort: Score (High → Low)</option>
      <option value="name:asc:str">Sort: Company (A → Z)</option>
    </select>
    <label class="toggle-wrap" title="Switch Fair Value column between $ price and % upside">
      <input type="checkbox" id="fv-pct-toggle" />
      <span>Fair Value (%)</span>
    </label>
    <button class="btn active" data-filter-btn="all" type="button">All</button>
    <button class="btn" data-filter-btn="undervalued" type="button">Undervalued ≥20%</button>
    <button class="btn" data-filter-btn="clean" type="button">Clean Health</button>
    <button class="btn" data-filter-btn="noalerts" type="button">No Alerts</button>
    <button class="btn" id="expand-all" type="button">Expand</button>
    <button class="btn" id="collapse-all" type="button">Collapse</button>
    <span id="match-counter" class="match-counter"></span>
  </div>

  {dd_section}
  {wl_section}
  {_guide_section_html()}

  <footer id="methodology">
    <strong>Methodology Notes</strong>
    <ul>
      <li>{fv_note}</li>
      <li><strong>Fair Value Gauge:</strong> Green = Undervalued (≥ +20% upside) · Amber = Fair (-20% to +20%) · Red = Overvalued (≤ -20%). Click any column header (<code>⇅</code>) or use the <strong>Sort</strong> dropdown to re-order.</li>
      <li><strong>3-Tribunal Scoring:</strong> Quality (Greenblatt + MSCI + AQR) → Health (Piotroski ≥ 7, Altman ≥ 3, Beneish ≤ -1.78) → Valuation (EV/EBIT ≤ 10, Upside ≥ 20%, FCF Yield ≥ 4%, Analyst Consensus).</li>
    </ul>
    <p><strong>Educational Disclaimer:</strong> Quantitative research and screening tool only—not financial advice or a buy/sell recommendation. <em>Deep Dive</em> means research thoroughly, not buy.</p>
  </footer>
</div>
<script>{_COMMON_JS}</script>
</body>
</html>
"""
    out.write_text(doc, encoding="utf-8")
    return out


_COMPARE_METRICS: list[tuple[str, str, str]] = [
    ("Price, Current", "Price", "price"),
    ("Fair Value", "Fair Value", "price"),
    ("EV / EBIT", "EV / EBIT", "mult"),
    ("Free Cash Flow Yield", "FCF Yield", "pct"),
    ("P/E Ratio", "P/E Ratio", "mult"),
    ("PEG Ratio Fwd", "PEG Fwd", "num2"),
    ("Fair Value Label (Analyst Targets)", "Analyst Label", "str"),
    ("Return on Invested Capital", "ROIC (LTM)", "pct"),
    ("Avg Return on Invested Capital (5y)", "ROIC (5y Avg)", "pct"),
    ("Return on Equity", "ROE", "pct"),
    ("Gross Profit Margin", "Gross Margin", "pct"),
    ("Revenue CAGR (5y)", "Rev CAGR (5y)", "pct"),
    ("Avg EPS Growth (5y)", "EPS Growth (5y)", "pct"),
    ("FCF / Net Income", "FCF / Net Income", "num2"),
    ("Buyback Yield", "Buyback Yield", "pct"),
    ("Piotroski Score", "Piotroski F-Score", "int"),
    ("Altman Z-Score", "Altman Z-Score", "num2"),
    ("Beneish M-Score", "Beneish M-Score", "num2"),
    ("Total Debt / Total Capital", "Debt / Capital", "pct"),
    ("Beta (5 Year)", "Beta (5y)", "num2"),
    ("Overall Health Label", "Health Label", "str"),
]

_AAI_THRESHOLDS: dict[str, tuple[float, ...]] = {
    "Return on Invested Capital": (0.10, 0.20),
    "Avg Return on Invested Capital (5y)": (0.10, 0.20),
    "Return on Equity": (0.10, 0.15),
    "Gross Profit Margin": (0.40,),
    "Revenue CAGR (5y)": (0.0,),
    "Avg EPS Growth (5y)": (0.0,),
    "FCF / Net Income": (0.80,),
    "Buyback Yield": (-0.02, 0.0),
    "Total Debt / Total Capital": (0.60,),
    "EV / EBIT": (0.0, 10.0, 20.0),
    "Free Cash Flow Yield": (0.02, 0.04),
    "Piotroski Score": (3.5, 6.5),
    "Altman Z-Score": (1.81, 3.0),
    "Beneish M-Score": (-1.78,),
}


def _crossed_threshold(col: str, pro_v: float, free_v: float) -> bool:
    for t in _AAI_THRESHOLDS.get(col, ()):
        if (pro_v >= t) != (free_v >= t):
            return True
    return False


def _fmt_metric_val(val: Any, kind: str) -> str:
    if val is None:
        return "N/A"
    if kind == "price":
        return _fmt_price(val)
    if kind == "pct":
        return _fmt_pct(val)
    if kind == "mult":
        return f"{val:.1f}x"
    if kind == "num2":
        return f"{val:.2f}"
    if kind == "int":
        return f"{int(round(val))}/9"
    return str(val)


def _metric_diff_info(col: str, pro_v: Any, free_v: Any, kind: str) -> tuple[str, bool]:
    if pro_v is None and free_v is None:
        return "—", False
    if pro_v is None or free_v is None:
        return "Missing", True
    if kind == "str":
        same = str(pro_v).strip().lower() == str(free_v).strip().lower()
        return ("Match" if same else "Diff"), (not same)
    diff = free_v - pro_v
    crossed = _crossed_threshold(col, float(pro_v), float(free_v))
    if kind == "pct":
        pp = diff * 100.0
        return f"{pp:+.1f} pp", (abs(pp) >= 5.0 or crossed)
    if kind == "price":
        pct = (diff / abs(pro_v) * 100.0) if abs(pro_v) > 1e-6 else 0.0
        return f"{pct:+.1f}%", (abs(pct) >= 20.0 or crossed)
    if kind == "int":
        d = int(round(diff))
        return f"{d:+d}", (abs(d) >= 2 or crossed)
    if kind == "mult":
        return f"{diff:+.1f}x", (abs(diff) >= 4.0 or crossed)
    return f"{diff:+.2f}", (abs(diff) >= 0.5 or crossed)


def generate_compare_html_report(
    free_map: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    pro_map: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    outpath: str | Path,
    timestamp: str,
    free_label: str,
    pro_label: str,
) -> tuple[Path, dict[str, Any]]:
    """Writes a self-contained, tabbed side-by-side Free vs. InvestingPro interactive HTML report."""
    out = Path(outpath)
    out.parent.mkdir(parents=True, exist_ok=True)

    common_tks = sorted(
        tk for tk in (set(free_map) & set(pro_map))
        if (not free_map[tk][1]["fund"]) and (not pro_map[tk][1]["fund"])
    )

    fv_errs: list[float] = []
    exact_bucket = same_qual = same_hlth = same_price = 0
    for tk in common_tks:
        fr_r, fr_e = free_map[tk]
        pr_r, pr_e = pro_map[tk]
        if fr_e["balde"] == pr_e["balde"]:
            exact_bucket += 1
        if fr_e["cal"] == pr_e["cal"]:
            same_qual += 1
        if fr_e["salud"] == pr_e["salud"]:
            same_hlth += 1
        if fr_e["precio"] == pr_e["precio"]:
            same_price += 1
        pfv = pr_r.get("Fair Value")
        ffv = fr_r.get("Fair Value")
        if pfv and ffv and pfv > 0:
            fv_errs.append(abs(ffv - pfv) / pfv * 100.0)

    n = len(common_tks)
    med_fv_err = statistics.median(fv_errs) if fv_errs else None
    bucket_pct = (exact_bucket / n * 100.0) if n else 0.0
    qual_pct = (same_qual / n * 100.0) if n else 0.0
    hlth_pct = (same_hlth / n * 100.0) if n else 0.0
    price_pct = (same_price / n * 100.0) if n else 0.0

    bucket_rank = {"Deep Dive": 0, "Watchlist": 1, "Neutral": 2, "Descartada": 3}
    common_tks.sort(
        key=lambda tk: (
            min(bucket_rank.get(pro_map[tk][1]["balde"], 4), bucket_rank.get(free_map[tk][1]["balde"], 4)),
            0 if pro_map[tk][1]["balde"] != free_map[tk][1]["balde"] else 1,
            -max(pro_map[tk][1]["punt"], free_map[tk][1]["punt"]),
            tk,
        )
    )

    both_dd_cnt = sum(
        1 for tk in common_tks
        if pro_map[tk][1]["balde"] == "Deep Dive" and free_map[tk][1]["balde"] == "Deep Dive"
    )
    dd_either_cnt = sum(
        1 for tk in common_tks
        if pro_map[tk][1]["balde"] == "Deep Dive" or free_map[tk][1]["balde"] == "Deep Dive"
    )
    diff_cnt = sum(1 for tk in common_tks if pro_map[tk][1]["balde"] != free_map[tk][1]["balde"])
    fv_gap_cnt = 0

    rows_html: list[str] = []
    sector_rows_pool: list[dict[str, Any]] = []
    for idx, tk in enumerate(common_tks, start=1):
        fr_r, fr_e = free_map[tk]
        pr_r, pr_e = pro_map[tk]
        nm = str(pr_r.get("Name") or fr_r.get("Name") or tk).strip()
        sector = str(fr_r.get("_sector") or pr_r.get("_sector") or "").strip()
        industry = str(fr_r.get("_industry") or pr_r.get("_industry") or "").strip()
        profile_row = fr_r if fr_r.get("_summary") or fr_r.get("_sector") else pr_r
        sector_rows_pool.append(profile_row)

        p_bkt = BUCKET_EN.get(pr_e["balde"], pr_e["balde"])
        f_bkt = BUCKET_EN.get(fr_e["balde"], fr_e["balde"])
        is_match = pr_e["balde"] == fr_e["balde"]

        price = pr_r.get("Price, Current") or fr_r.get("Price, Current")
        p_fv = pr_r.get("Fair Value")
        f_fv = fr_r.get("Fair Value")
        fv_diff_pct = ((f_fv - p_fv) / p_fv) if (p_fv and f_fv and p_fv > 0) else None
        is_big_fv = fv_diff_pct is not None and abs(fv_diff_pct) >= 0.25
        if is_big_fv:
            fv_gap_cnt += 1
        fv_diff_cls = "num-warn" if is_big_fv else ""

        diff_reasons = []
        if pr_e["cal"] != fr_e["cal"]:
            diff_reasons.append("Quality")
        if pr_e["salud"] != fr_e["salud"]:
            diff_reasons.append("Health")
        if pr_e["precio"] != fr_e["precio"]:
            diff_reasons.append("Price")

        if not is_match:
            reason_txt = f" · {'/'.join(diff_reasons)}" if diff_reasons else ""
            status_pill = f'<span class="pill pill-amber">Diff{_esc(reason_txt)}</span>'
            row_cls = "summary-row row-diff"
            status_sort = "2"
        elif is_big_fv:
            status_pill = '<span class="pill pill-blue">Match · FV Gap</span>'
            row_cls = "summary-row row-fv-diff"
            status_sort = "1"
        else:
            status_pill = '<span class="pill pill-green">Match</span>'
            row_cls = "summary-row"
            status_sort = "0"

        tags = ["match" if is_match else "diff"]
        if pr_e["balde"] == "Deep Dive" and fr_e["balde"] == "Deep Dive":
            tags.append("bothdd")
        if pr_e["balde"] == "Deep Dive" or fr_e["balde"] == "Deep Dive":
            tags.append("dd")
        if is_big_fv:
            tags.append("fvgap")

        metric_rows = []
        for col, label, kind in _COMPARE_METRICS:
            pv = pr_r.get(col)
            fv = fr_r.get(col)
            diff_txt, is_big = _metric_diff_info(col, pv, fv, kind)
            r_cls = ' class="diff-row"' if is_big else ""
            p_cls = _metric_range_class(col, pv, row=pr_r, upside=pr_e.get("upside"))
            f_cls = _metric_range_class(col, fv, row=fr_r, upside=fr_e.get("upside"))
            metric_rows.append(
                f"<tr{r_cls}><td>{_metric_label_html(label)}</td>"
                f'<td class="num {p_cls}">{_esc(_fmt_metric_val(pv, kind))}</td>'
                f'<td class="num {f_cls}">{_esc(_fmt_metric_val(fv, kind))}</td>'
                f'<td class="num">{_esc(diff_txt)}</td></tr>'
            )

        p_q, f_q = QUALITY_EN.get(pr_e["cal"], pr_e["cal"]), QUALITY_EN.get(fr_e["cal"], fr_e["cal"])
        p_h, f_h = HEALTH_EN.get(pr_e["salud"], pr_e["salud"]), HEALTH_EN.get(fr_e["salud"], fr_e["salud"])
        p_p, f_p = PRICE_EN.get(pr_e["precio"], pr_e["precio"]), PRICE_EN.get(fr_e["precio"], fr_e["precio"])
        p_lenses = " / ".join(LENS_EN.get(x, x) for x in pr_e["L"])
        f_lenses = " / ".join(LENS_EN.get(x, x) for x in fr_e["L"])

        ip_url = _investingpro_url(pr_r) or _investingpro_url(fr_r)
        tv_url = _tradingview_url(pr_r if _investingpro_url(pr_r) else fr_r)
        yf_url = f"https://finance.yahoo.com/quote/{tk.replace('.', '-')}"
        edgar_url = _edgar_url(fr_r) or _edgar_url(pr_r)
        links = []
        if ip_url:
            ft_disp = pr_r.get("Full Ticker") or fr_r.get("Full Ticker")
            links.append(
                f'<a class="ext-btn ext-primary" href="{_esc(ip_url)}" target="_blank" rel="noopener noreferrer">'
                f"InvestingPro ({_esc(ft_disp)}) ↗</a>"
            )
        links.append(
            f'<a class="ext-btn" href="{_esc(tv_url)}" target="_blank" rel="noopener noreferrer">TradingView Chart ↗</a>'
        )
        links.append(
            f'<a class="ext-btn" href="{_esc(yf_url)}" target="_blank" rel="noopener noreferrer">Yahoo Finance ↗</a>'
        )
        if edgar_url:
            cik_disp = fr_r.get("_cik") or pr_r.get("_cik")
            links.append(
                f'<a class="ext-btn" href="{_esc(edgar_url)}" target="_blank" rel="noopener noreferrer">'
                f"SEC EDGAR (CIK {_esc(cik_disp)}) ↗</a>"
            )

        p_fv_html = _fv_gauge_html(p_fv, pr_e.get("upside"))
        f_fv_html = _fv_gauge_html(f_fv, fr_e.get("upside"), spread=fr_r.get("_fv_spread"), show_spread=True)
        link_row = pr_r if _investingpro_url(pr_r) else fr_r

        p_alerts = _translate_alerts(pr_r, pr_e)
        f_alerts = _translate_alerts(fr_r, fr_e)
        al_parts = []
        if p_alerts:
            al_parts.append(f"Pro: {' · '.join(p_alerts)}")
        if f_alerts:
            al_parts.append(f"Free: {' · '.join(f_alerts)}")
        cmp_alert_html = (
            f'<div class="alert-bar">⚠️ <strong>Alerts:</strong> {_esc(" | ".join(al_parts))}</div>'
            if al_parts
            else ""
        )
        profile_html = _company_profile_html(profile_row)
        abs_fv_gap = abs(fv_diff_pct) if fv_diff_pct is not None else None
        max_score = max(pr_e["punt"], fr_e["punt"])

        search_txt = f"{tk} {nm} {sector} {industry} {p_bkt} {f_bkt} {' '.join(p_alerts)} {' '.join(f_alerts)}".lower()
        rows_html.append(
            f"""
    <tr class="{row_cls}" data-search="{_esc(search_txt)}" data-sector="{_esc(sector)}" data-filter="{_esc(' '.join(tags))}"
        data-idx="{idx}" data-price="{_sort_val(price)}" data-pfv="{_sort_val(p_fv)}" data-ffv="{_sort_val(f_fv)}"
        data-fvgap="{_sort_val(abs_fv_gap)}" data-score="{max_score}" data-name="{_esc(nm.lower())}"
        tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}">{_ticker_link_html(link_row)}</td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_company_cell_html(nm, sector)}</td>
      <td class="num" data-sort="{max_score}"><strong>{pr_e['punt']} / {fr_e['punt']}</strong></td>
      <td data-sort="{_esc(p_bkt)}"><span class="pill {_bucket_pill_class(pr_e['balde'])}">{_esc(p_bkt)}</span></td>
      <td data-sort="{_esc(f_bkt)}"><span class="pill {_bucket_pill_class(fr_e['balde'])}">{_esc(f_bkt)}</span></td>
      <td data-sort="{status_sort}">{status_pill}</td>
      <td class="num" data-sort="{_sort_val(price)}">{_esc(_fmt_price(price))}</td>
      <td class="col-fv" data-sort="{_sort_val(p_fv)}">{p_fv_html}</td>
      <td class="col-fv" data-sort="{_sort_val(f_fv)}">{f_fv_html}</td>
      <td class="num {fv_diff_cls}" data-sort="{_sort_val(abs_fv_gap)}">{_esc(_fmt_pct(fv_diff_pct, signed=True))}</td>
    </tr>
    <tr class="detail-row" hidden>
      <td colspan="11">
        <div class="detail-card">
          {profile_html}
          {cmp_alert_html}
          <div class="tribunal-grid">
            <div class="tribunal-box">
              <div class="tribunal-hdr"><span>3-Tribunal Verdict Comparison</span>{status_pill}</div>
              <table class="cmp-table">
                <thead><tr><th>Tribunal</th><th>InvestingPro</th><th>Free Screener</th></tr></thead>
                <tbody>
                  <tr{' class="diff-row"' if pr_e['balde'] != fr_e['balde'] else ''}><td><strong>Bucket</strong></td><td><span class="pill {_bucket_pill_class(pr_e['balde'])}">{_esc(p_bkt)}</span> ({pr_e['punt']}/10)</td><td><span class="pill {_bucket_pill_class(fr_e['balde'])}">{_esc(f_bkt)}</span> ({fr_e['punt']}/10)</td></tr>
                  <tr{' class="diff-row"' if pr_e['cal'] != fr_e['cal'] else ''}><td>Quality (G/M/A)</td><td>{_esc(p_q)} ({_esc(p_lenses)})</td><td>{_esc(f_q)} ({_esc(f_lenses)})</td></tr>
                  <tr{' class="diff-row"' if pr_e['salud'] != fr_e['salud'] else ''}><td>Health</td><td><span class="pill {_health_pill_class(p_h)}">{_esc(p_h)}</span></td><td><span class="pill {_health_pill_class(f_h)}">{_esc(f_h)}</span></td></tr>
                  <tr{' class="diff-row"' if pr_e['precio'] != fr_e['precio'] else ''}><td>Valuation</td><td><span class="pill {_price_pill_class(p_p)}">{_esc(p_p)}</span> ({_esc(_fmt_pct(pr_e.get('upside'), signed=True))})</td><td><span class="pill {_price_pill_class(f_p)}">{_esc(f_p)}</span> ({_esc(_fmt_pct(fr_e.get('upside'), signed=True))})</td></tr>
                </tbody>
              </table>
              {_fv_cards_html(fr_r.get('_fv_breakdown'))}
              <div class="detail-links">{' '.join(links)}</div>
            </div>
            <div class="tribunal-box" style="grid-column: span 2;">
              <div class="tribunal-hdr"><span>Metric-by-Metric Comparison</span><span class="meta">Highlighted rows cross an AAI threshold or diverge sharply</span></div>
              <table class="cmp-table">
                <thead><tr><th>Metric</th><th class="num">InvestingPro</th><th class="num">Free Screener</th><th class="num">Diff (Free − Pro)</th></tr></thead>
                <tbody>{''.join(metric_rows)}</tbody>
              </table>
            </div>
          </div>
        </div>
      </td>
    </tr>"""
        )

    free_only = [
        free_map[tk] for tk in sorted(set(free_map) - set(pro_map))
        if (not free_map[tk][1]["fund"]) and free_map[tk][1]["balde"] in ("Deep Dive", "Watchlist")
    ]
    pro_only = [
        pro_map[tk] for tk in sorted(set(pro_map) - set(free_map))
        if (not pro_map[tk][1]["fund"]) and pro_map[tk][1]["balde"] in ("Deep Dive", "Watchlist")
    ]
    free_only.sort(key=lambda p: (0 if p[1]["balde"] == "Deep Dive" else 1, -p[1]["punt"], p[0].get("Ticker", "")))
    pro_only.sort(key=lambda p: (0 if p[1]["balde"] == "Deep Dive" else 1, -p[1]["punt"], p[0].get("Ticker", "")))
    sector_rows_pool.extend([r for r, _ in free_only])
    sector_rows_pool.extend([r for r, _ in pro_only])
    sector_opts = _sector_options_html(sector_rows_pool)

    free_only_body = (
        _build_deep_dive_rows(free_only, source_kind="free")
        if free_only
        else '<tr><td colspan="9" class="empty-msg">All Free Deep Dive &amp; Watchlist companies also appeared in the InvestingPro export (see Side-by-Side tab).</td></tr>'
    )
    pro_only_body = (
        _build_deep_dive_rows(pro_only, source_kind="pro")
        if pro_only
        else '<tr><td colspan="9" class="empty-msg">100% of InvestingPro Deep Dive &amp; Watchlist companies were also evaluated by the Free Screener (see Side-by-Side tab).</td></tr>'
    )

    ts_display = timestamp.replace("_", " ")
    med_err_s = f"{med_fv_err:.1f}%" if med_fv_err is not None else "N/A"
    body_html = "".join(rows_html) if rows_html else '<tr><td colspan="11" class="empty-msg">No overlapping companies found between Free and Pro runs.</td></tr>'

    pro_ups = [pro_map[tk][1]["upside"] for tk in common_tks if pro_map[tk][1].get("upside") is not None]
    free_ups = [free_map[tk][1]["upside"] for tk in common_tks if free_map[tk][1].get("upside") is not None]
    cmp_fv_summary = ""
    if pro_ups and free_ups:
        p_med, f_med = statistics.median(pro_ups), statistics.median(free_ups)
        p_lbl, p_cls, _ = _fv_status(p_med)
        f_lbl, f_cls, _ = _fv_status(f_med)
        cmp_fv_summary = (
            f'<div class="list-fv-summary">'
            f'<span>Median upside ({n} overlap):</span> '
            f'<span class="{p_cls}"><strong class="fv-lbl-inline">Pro {p_lbl} ({_fmt_pct(p_med, signed=True)})</strong></span> · '
            f'<span class="{f_cls}"><strong class="fv-lbl-inline">Free {f_lbl} ({_fmt_pct(f_med, signed=True)})</strong></span>'
            f"</div>"
        )

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>StockLens Free vs. InvestingPro Comparison ({_esc(ts_display)})</title>
<style>{_COMMON_CSS}</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>StockLens — Free vs. InvestingPro Comparison</h1>
      <p class="meta">{_esc(ts_display)} · Canonical AAI 3-Tribunal Motor (v1 r13)</p>
      <p class="meta"><strong>Free:</strong> {_esc(free_label)} · <strong>Pro:</strong> {_esc(pro_label)}</p>
    </div>
    <div class="hdr-actions">
      <button class="btn" id="theme-toggle" type="button">Light / Dark</button>
    </div>
  </header>

  <div class="kpi-grid">
    <div class="kpi"><div class="kpi-label">Overlapping</div><div class="kpi-val">{n}</div></div>
    <div class="kpi"><div class="kpi-label">Bucket Match</div><div class="kpi-val" style="color:var(--green-fg)">{bucket_pct:.1f}%</div></div>
    <div class="kpi"><div class="kpi-label">Quality Match</div><div class="kpi-val">{qual_pct:.1f}%</div></div>
    <div class="kpi"><div class="kpi-label">Health Match</div><div class="kpi-val">{hlth_pct:.1f}%</div></div>
    <div class="kpi"><div class="kpi-label">Price Match</div><div class="kpi-val">{price_pct:.1f}%</div></div>
    <div class="kpi"><div class="kpi-label">Median FV %Err</div><div class="kpi-val" style="color:var(--blue-fg)">{med_err_s}</div></div>
  </div>

  <div class="tabs-bar">
    <button class="tab-btn active" data-tab-btn="cmp" type="button">Side-by-Side <span class="tab-cnt">{n}</span></button>
    <button class="tab-btn" data-tab-btn="freeonly" type="button">Free-Only DD/WL <span class="tab-cnt">{len(free_only)}</span></button>
    <button class="tab-btn" data-tab-btn="proonly" type="button">Pro-Only DD/WL <span class="tab-cnt">{len(pro_only)}</span></button>
    <button class="tab-btn" data-tab-btn="guide" type="button">How to Read &amp; Glossary</button>
  </div>

  <div class="toolbar" id="main-toolbar">
    <input id="search-box" class="search-input" type="search" placeholder="Search ticker, company, sector, bucket, or alert..." />
    <select id="sector-filter" class="select-input" aria-label="Filter by sector">{sector_opts}</select>
    <select id="sort-select" class="select-input" aria-label="Sort rows">
      <option value="idx:asc:num">Sort: Default (Bucket / Diff)</option>
      <option value="price:asc:num">Sort: Price ($ Low → High)</option>
      <option value="price:desc:num">Sort: Price ($ High → Low)</option>
      <option value="pfv:desc:num">Sort: Pro Fair Value ($ High → Low)</option>
      <option value="ffv:desc:num">Sort: Free Fair Value ($ High → Low)</option>
      <option value="fvgap:desc:num">Sort: Biggest FV Gap (%)</option>
      <option value="score:desc:num">Sort: Score (High → Low)</option>
      <option value="name:asc:str">Sort: Company (A → Z)</option>
    </select>
    <label class="toggle-wrap" title="Switch Fair Value columns between $ price and % upside">
      <input type="checkbox" id="fv-pct-toggle" />
      <span>Fair Value (%)</span>
    </label>
    <button class="btn active" data-filter-btn="all" type="button">All ({n})</button>
    <button class="btn" data-filter-btn="bothdd" type="button">Both Deep Dive ({both_dd_cnt})</button>
    <button class="btn" data-filter-btn="dd" type="button">Either Deep Dive ({dd_either_cnt})</button>
    <button class="btn" data-filter-btn="diff" type="button">Bucket Diffs ({diff_cnt})</button>
    <button class="btn" data-filter-btn="fvgap" type="button">FV Gap ≥25% ({fv_gap_cnt})</button>
    <button class="btn" id="expand-all" type="button">Expand</button>
    <button class="btn" id="collapse-all" type="button">Collapse</button>
    <span id="match-counter" class="match-counter"></span>
  </div>

  <section data-tab-panel="cmp" class="card-section">
    <div class="section-hdr">
      <div>
        <h2>Side-by-Side Comparison <span class="count-badge">{n}</span></h2>
        <p class="subtitle">Click any column header (<code>⇅</code>) or use the Sort menu. Click a row to inspect company summary, 3-tribunal verdicts, and all 25 metrics side by side.</p>
      </div>
      {cmp_fv_summary}
    </div>
    <div class="table-wrap">
      <table class="data-table" id="table-compare">
        <thead>
          <tr>
            <th class="num sortable" data-col="0" data-type="num">#</th>
            <th class="sortable" data-col="1" data-type="str">Ticker</th>
            <th class="sortable" data-col="2" data-type="str">Company</th>
            <th class="num sortable" data-col="3" data-type="num">Score (P/F)</th>
            <th class="sortable" data-col="4" data-type="str">Pro Bucket</th>
            <th class="sortable" data-col="5" data-type="str">Free Bucket</th>
            <th class="sortable" data-col="6" data-type="num">Status</th>
            <th class="num sortable" data-col="7" data-type="num">Price</th>
            <th class="num sortable" data-col="8" data-type="num">Pro Fair Value</th>
            <th class="num sortable" data-col="9" data-type="num">Free Fair Value</th>
            <th class="num sortable" data-col="10" data-type="num">FV Diff</th>
          </tr>
        </thead>
        <tbody>{body_html}</tbody>
      </table>
    </div>
  </section>

  <section data-tab-panel="freeonly" class="card-section" hidden>
    <div class="section-hdr">
      <div>
        <h2>Free-Only Deep Dive &amp; Watchlist <span class="count-badge">{len(free_only)}</span></h2>
        <p class="subtitle">Qualified in the Free Screener but not present in the InvestingPro export.</p>
      </div>
      {_list_fv_summary(free_only, 'Free-Only')}
    </div>
    <div class="table-wrap">
      <table class="data-table" id="table-freeonly">
        <thead><tr>
          <th class="num sortable" data-col="0" data-type="num">#</th>
          <th class="sortable" data-col="1" data-type="str">Ticker</th>
          <th class="sortable" data-col="2" data-type="str">Company</th>
          <th class="num sortable" data-col="3" data-type="num">Score</th>
          <th class="num sortable" data-col="4" data-type="num">Price</th>
          <th class="num sortable" data-col="5" data-type="num">Fair Value</th>
          <th class="sortable" data-col="6" data-type="str">Valuation</th>
          <th class="sortable" data-col="7" data-type="str">Health</th>
          <th class="sortable" data-col="8" data-type="str">Alerts</th>
        </tr></thead>
        <tbody>{free_only_body}</tbody>
      </table>
    </div>
  </section>

  <section data-tab-panel="proonly" class="card-section" hidden>
    <div class="section-hdr">
      <div>
        <h2>InvestingPro-Only Deep Dive &amp; Watchlist <span class="count-badge">{len(pro_only)}</span></h2>
        <p class="subtitle">Qualified in InvestingPro but not present in the latest Free Screener run (e.g., filtered out by pre-filter or non-US exchange).</p>
      </div>
      {_list_fv_summary(pro_only, 'Pro-Only')}
    </div>
    <div class="table-wrap">
      <table class="data-table" id="table-proonly">
        <thead><tr>
          <th class="num sortable" data-col="0" data-type="num">#</th>
          <th class="sortable" data-col="1" data-type="str">Ticker</th>
          <th class="sortable" data-col="2" data-type="str">Company</th>
          <th class="num sortable" data-col="3" data-type="num">Score</th>
          <th class="num sortable" data-col="4" data-type="num">Price</th>
          <th class="num sortable" data-col="5" data-type="num">Fair Value</th>
          <th class="sortable" data-col="6" data-type="str">Valuation</th>
          <th class="sortable" data-col="7" data-type="str">Health</th>
          <th class="sortable" data-col="8" data-type="str">Alerts</th>
        </tr></thead>
        <tbody>{pro_only_body}</tbody>
      </table>
    </div>
  </section>

  {_guide_section_html()}

  <footer>
    <p><strong>Fair Value Gauge:</strong> Green = Undervalued (≥ +20% upside) · Amber = Fair (-20% to +20%) · Red = Overvalued (≤ -20%). Click column headers (<code>⇅</code>) or use the <strong>Sort</strong> menu to sort by Price, Fair Value, or Gap.</p>
    <p><strong>Educational Disclaimer:</strong> Quantitative research and comparison tool only—not financial advice or a buy/sell recommendation. <em>Deep Dive</em> means research thoroughly, not buy.</p>
  </footer>
</div>
<script>{_COMMON_JS}</script>
</body>
</html>
"""
    out.write_text(doc, encoding="utf-8")
    summary = {
        "overlap": n,
        "exact_bucket": exact_bucket,
        "bucket_pct": bucket_pct,
        "qual_pct": qual_pct,
        "hlth_pct": hlth_pct,
        "price_pct": price_pct,
        "med_fv_err": med_fv_err,
        "free_only": len(free_only),
        "pro_only": len(pro_only),
    }
    return out, summary
