# -*- coding: utf-8 -*-
"""
Self-contained interactive HTML report generator for StockLens.

Generates three consistent, zero-dependency offline HTML reports:
  1) outputs/free-<YYYY-MM-DD_HH-MM-SS>.html     — Autonomous Free Screener (SEC EDGAR + yfinance)
  2) outputs/pro-<YYYY-MM-DD_HH-MM-SS>.html      — InvestingPro export / Google Sheet via canonical AAI motor
  3) outputs/compare-<YYYY-MM-DD_HH-MM-SS>.html  — Side-by-side Free vs. InvestingPro comparison
"""
import html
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


def _ticker_link_html(row: dict[str, Any], source_kind: str = "free") -> str:
    tk = str(row.get("Ticker") or "")
    ip_url = _investingpro_url(row)
    yf_url = f"https://finance.yahoo.com/quote/{tk.replace('.', '-')}"
    if source_kind == "pro" and ip_url:
        return (
            f'<a class="tk-link" href="{_esc(ip_url)}" target="_blank" rel="noopener noreferrer" '
            f'title="Open {_esc(tk)} on InvestingPro"><strong>{_esc(tk)}</strong></a>'
        )
    if ip_url:
        return (
            f'<a class="tk-link" href="{_esc(ip_url)}" target="_blank" rel="noopener noreferrer" '
            f'title="Open {_esc(tk)} on InvestingPro"><strong>{_esc(tk)}</strong></a>'
        )
    return (
        f'<a class="tk-link" href="{_esc(yf_url)}" target="_blank" rel="noopener noreferrer" '
        f'title="Open {_esc(tk)} on Yahoo Finance"><strong>{_esc(tk)}</strong></a>'
    )


def _fv_status(upside: float | None) -> tuple[str, str, float]:
    """
    InvestingPro-style Fair Value classification & gauge position (0..100, left=Undervalued green, right=Overvalued red):
      - upside >= +20%  -> Undervalued (green)
      - upside <= -20%  -> Overvalued (red)
      - otherwise       -> Fair (amber)
    """
    if upside is None:
        return "N/A", "fv-na", 50.0
    if upside >= 0.20:
        label, cls = "Undervalued", "fv-under"
    elif upside <= -0.20:
        label, cls = "Overvalued", "fv-over"
    else:
        label, cls = "Fair", "fv-fair"
    # Map upside [+0.50 .. -0.50] -> [5% .. 95%] along green -> amber -> red bar
    pos = max(5.0, min(95.0, 50.0 - (upside * 90.0)))
    return label, cls, pos


def _fv_gauge_html(
    fv: float | None,
    upside: float | None,
    spread: float | None = None,
    show_spread: bool = False,
) -> str:
    """Renders an InvestingPro-style Fair Value cell with $/%, status label, and gradient gauge bar."""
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


def _metric_dd_cls(ev: dict[str, Any], col_name: str, extra_amb: bool = False) -> str:
    reds = ev.get("reds") or set()
    amb = ev.get("amb") or set()
    if col_name in reds:
        return " class=\"num-neg\""
    if col_name in amb or extra_amb:
        return " class=\"num-warn\""
    return ""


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
    yf_url = f"https://finance.yahoo.com/quote/{tk.replace('.', '-')}"
    edgar_url = _edgar_url(row)

    links = []
    if ip_url:
        links.append(
            f'<a class="ext-btn ext-primary" href="{_esc(ip_url)}" target="_blank" rel="noopener noreferrer">'
            f"InvestingPro ({_esc(row.get('Full Ticker'))}) ↗</a>"
        )
    links.append(
        f'<a class="ext-btn" href="{_esc(yf_url)}" target="_blank" rel="noopener noreferrer">Yahoo Finance ↗</a>'
    )
    if edgar_url:
        links.append(
            f'<a class="ext-btn" href="{_esc(edgar_url)}" target="_blank" rel="noopener noreferrer">'
            f'SEC EDGAR (CIK {_esc(row["_cik"])}) ↗</a>'
        )

    alert_html = ""
    if alerts:
        alert_html = f'<div class="alert-bar">⚠️ <strong>Alerts:</strong> {_esc(" · ".join(alerts))}</div>'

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

    n_cal = ev.get("n_cal", 0)
    n_sal = ev.get("n_sal", 0)
    n_val = ev.get("n_val", 0)
    v_c = ev.get("v_c", 0)

    return f"""
    <tr class="detail-row" hidden>
      <td colspan="{col_count}">
        <div class="detail-card">
          {alert_html}
          <div class="tribunal-grid">
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Valuation · {n_val} for / {v_c} against</span>
                <span class="pill {_price_pill_class(pr_lbl)}">{_esc(pr_lbl)}</span>
              </div>
              <dl class="kv-list">
                <div><dt>Price</dt><dd>{_esc(_fmt_price(row.get('Price, Current')))}</dd></div>
                <div><dt>Fair Value</dt><dd{' class="num-neg"' if ev.get('up_red') else ''}>{_esc(_fmt_price(row.get('Fair Value')))} ({_esc(up_s)})</dd></div>
                <div><dt>Analyst Targets</dt><dd>{_esc(analyst_val)}</dd></div>
                <div><dt>EV / EBIT</dt><dd{_metric_dd_cls(ev, 'EV / EBIT')}>{_esc(_fmt_num(row.get('EV / EBIT'), 1))}x</dd></div>
                <div><dt>FCF Yield</dt><dd{_metric_dd_cls(ev, 'Free Cash Flow Yield')}>{_esc(_fmt_pct(row.get('Free Cash Flow Yield')))}</dd></div>
                <div><dt>P/E · PEG Fwd</dt><dd>{_esc(_fmt_num(row.get('P/E Ratio'), 1))}x · {_esc(_fmt_num(row.get('PEG Ratio Fwd'), 2))}</dd></div>
              </dl>
              {fv_breakdown_html}
            </div>
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Quality · {n_cal}/3 lenses</span>
                <span class="pill pill-blue">{_esc(q_lbl)}</span>
              </div>
              <div class="lens-row">{lens_html}</div>
              {moat_badge}
              <dl class="kv-list">
                <div><dt>ROIC (LTM / 5y)</dt><dd{_metric_dd_cls(ev, 'Return on Invested Capital', extra_amb=roic_erosion)}>{_esc(_fmt_pct(r_now))} / {_esc(_fmt_pct(r_5y))}</dd></div>
                <div><dt>ROE</dt><dd{_metric_dd_cls(ev, 'Return on Equity')}>{_esc(_fmt_pct(row.get('Return on Equity')))}</dd></div>
                <div><dt>Gross Margin</dt><dd>{_esc(_fmt_pct(row.get('Gross Profit Margin')))}</dd></div>
                <div><dt>Rev CAGR (5y)</dt><dd{_metric_dd_cls(ev, 'Revenue CAGR (5y)')}>{_esc(_fmt_pct(row.get('Revenue CAGR (5y)')))}</dd></div>
                <div><dt>Avg EPS Growth (5y)</dt><dd{_metric_dd_cls(ev, 'Avg EPS Growth (5y)')}>{_esc(_fmt_pct(row.get('Avg EPS Growth (5y)')))}</dd></div>
                <div><dt>FCF / Net Income</dt><dd{_metric_dd_cls(ev, 'FCF / Net Income')}>{_esc(_fmt_num(row.get('FCF / Net Income'), 2))}</dd></div>
                <div><dt>Buyback Yield</dt><dd{_metric_dd_cls(ev, 'Buyback Yield')}>{_esc(_fmt_pct(row.get('Buyback Yield')))}</dd></div>
              </dl>
            </div>
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Financial Health · {n_sal}/3 signals</span>
                <span class="pill {_health_pill_class(hl_lbl)}">{_esc(hl_lbl)}</span>
              </div>
              <dl class="kv-list">
                <div><dt>Piotroski F-Score</dt><dd{_metric_dd_cls(ev, 'Piotroski Score')}>{_esc(pio)}</dd></div>
                <div><dt>Altman Z-Score</dt><dd{_metric_dd_cls(ev, 'Altman Z-Score')}>{_esc(_fmt_num(row.get('Altman Z-Score'), 2))}</dd></div>
                <div><dt>Beneish M-Score</dt><dd{_metric_dd_cls(ev, 'Beneish M-Score')}>{_esc(_fmt_num(row.get('Beneish M-Score'), 2))}</dd></div>
                <div><dt>Debt / Capital</dt><dd{_metric_dd_cls(ev, 'Total Debt / Total Capital')}>{_esc(_fmt_pct(row.get('Total Debt / Total Capital')))}</dd></div>
                <div><dt>Beta (5y)</dt><dd>{_esc(_fmt_num(row.get('Beta (5 Year)'), 2))}</dd></div>
                <div><dt>Health Label</dt><dd>{_esc(row.get('Overall Health Label') or 'N/A')}</dd></div>
                <div><dt>Market Cap</dt><dd>{_esc(_fmt_mcap_b(row.get('Market Cap (Adjusted)')))}</dd></div>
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


def _build_deep_dive_rows(items: list[tuple[dict[str, Any], dict[str, Any]]], source_kind: str = "free") -> str:
    rows_html = []
    for idx, (row, ev) in enumerate(items, start=1):
        tk = str(row.get("Ticker") or "")
        nm = str(row.get("Name") or tk).strip()
        hlth = HEALTH_EN.get(ev["salud"], ev["salud"])
        pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
        up = ev.get("upside")
        alerts = _translate_alerts(row, ev)
        fv_html = _fv_gauge_html(
            row.get("Fair Value"),
            up,
            spread=row.get("_fv_spread"),
            show_spread=(source_kind == "free"),
        )
        search_txt = f"{tk} {nm} {' '.join(alerts)}".lower()
        rows_html.append(
            f"""
    <tr class="summary-row" data-search="{_esc(search_txt)}" tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}">{_ticker_link_html(row, source_kind=source_kind)}</td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_esc(nm)}</td>
      <td class="num" data-sort="{ev['punt']}"><strong>{ev['punt']}/10</strong></td>
      <td class="num" data-sort="{_sort_val(row.get('Price, Current'))}">{_esc(_fmt_price(row.get('Price, Current')))}</td>
      <td class="col-fv" data-sort="{_sort_val(up)}">{fv_html}</td>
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
        pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
        hlth = HEALTH_EN.get(ev["salud"], ev["salud"])
        up = ev.get("upside")
        mcap = row.get("Market Cap (Adjusted)")
        fv_html = _fv_gauge_html(
            row.get("Fair Value"),
            up,
            spread=row.get("_fv_spread"),
            show_spread=(source_kind == "free"),
        )
        search_txt = f"{tk} {nm}".lower()
        rows_html.append(
            f"""
    <tr class="summary-row" data-search="{_esc(search_txt)}" tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}">{_ticker_link_html(row, source_kind=source_kind)}</td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_esc(nm)}</td>
      <td class="num" data-sort="{_sort_val(mcap)}">{_esc(_fmt_mcap_b(mcap))}</td>
      <td class="num" data-sort="{ev['punt']}">{ev['punt']}/10</td>
      <td class="num" data-sort="{_sort_val(row.get('Price, Current'))}">{_esc(_fmt_price(row.get('Price, Current')))}</td>
      <td class="col-fv" data-sort="{_sort_val(up)}">{fv_html}</td>
      <td data-sort="{_esc(pr_lbl)}"><span class="pill {_price_pill_class(pr_lbl)}">{_esc(pr_lbl)}</span></td>
      <td data-sort="{_esc(hlth)}"><span class="pill {_health_pill_class(hlth)}">{_esc(hlth)}</span></td>
    </tr>"""
            + _detail_panel_html(row, ev, col_count=9, source_kind=source_kind)
        )
    return "\n".join(rows_html)


_GUIDE_SECTION_HTML = """
  <section id="tab-guide" class="guide-wrap" hidden>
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
  .container { max-width: 1320px; margin: 0 auto; padding: 24px 20px 64px; }
  header {
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    margin-bottom: 18px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 16px;
  }
  .hdr-actions { display: flex; flex-wrap: wrap; gap: 8px; align-items: center; }
  h1 { margin: 0 0 6px; font-size: 1.55rem; }
  .meta { color: var(--muted); font-size: 0.9rem; margin: 0; }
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
    margin-bottom: 14px;
  }
  .funnel-stage {
    flex: 1 1 180px;
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 16px;
  }
  .funnel-stage.hl { border-color: var(--green-fg); background: var(--green-bg); }
  .funnel-stage .fn-n { font-size: 1.65rem; font-weight: 800; line-height: 1.1; }
  .funnel-stage.hl .fn-n { color: var(--green-fg); }
  .funnel-stage .fn-l { font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.04em; margin-top: 4px; }
  .funnel-arrow { align-self: center; color: var(--muted); font-size: 1.3rem; font-weight: 700; }
  .kpi-grid {
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(150px, 1fr));
    gap: 10px;
    margin-bottom: 18px;
  }
  .kpi {
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 10px 14px;
  }
  .kpi-label { color: var(--muted); font-size: 0.74rem; text-transform: uppercase; letter-spacing: 0.04em; }
  .kpi-val { font-size: 1.25rem; font-weight: 700; margin-top: 2px; }
  .kpi-sub { font-size: 0.74rem; color: var(--muted); margin-top: 2px; }
  .toolbar {
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--bg);
    padding: 10px 0 14px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 8px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 22px;
  }
  .search-input {
    flex: 1 1 220px;
    padding: 8px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.9rem;
  }
  .search-input:focus { outline: 2px solid var(--accent); border-color: transparent; }
  .btn {
    padding: 7px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.84rem;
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
    gap: 7px;
    padding: 5px 10px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    font-size: 0.82rem;
    cursor: pointer;
    user-select: none;
  }
  .toggle-wrap input { accent-color: var(--accent); cursor: pointer; }
  .card-section { margin-bottom: 36px; scroll-margin-top: 68px; }
  .section-hdr { display: flex; flex-wrap: wrap; justify-content: space-between; align-items: flex-end; gap: 10px; margin-bottom: 10px; }
  h2 { margin: 0 0 4px; font-size: 1.22rem; display: flex; align-items: center; gap: 8px; }
  .count-badge {
    font-size: 0.8rem;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 1px 9px;
    color: var(--muted);
  }
  .subtitle { margin: 0; color: var(--muted); font-size: 0.86rem; }
  .list-fv-summary {
    padding: 6px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    font-size: 0.84rem;
  }
  .list-fv-summary.fv-under .fv-lbl-inline { color: var(--green-fg); }
  .list-fv-summary.fv-fair .fv-lbl-inline { color: var(--amber-fg); }
  .list-fv-summary.fv-over .fv-lbl-inline { color: var(--red-fg); }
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
  table.data-table td.col-name { white-space: normal; min-width: 185px; }
  table.data-table td.col-notes { white-space: normal; min-width: 150px; }
  table.data-table thead th {
    background: var(--surface-2);
    color: var(--muted);
    font-weight: 600;
    font-size: 0.76rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    user-select: none;
  }
  table.data-table thead th.sortable { cursor: pointer; }
  table.data-table thead th.sortable:hover { color: var(--text); }
  table.data-table thead th.sort-asc::after { content: " ▲"; font-size: 0.68rem; }
  table.data-table thead th.sort-desc::after { content: " ▼"; font-size: 0.68rem; }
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
  .kv-list > div { display: flex; justify-content: space-between; gap: 12px; }
  .kv-list dt { color: var(--muted); }
  .kv-list dd { margin: 0; font-weight: 600; text-align: right; font-variant-numeric: tabular-nums; }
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
  .empty-msg { text-align: center; color: var(--muted); padding: 24px !important; }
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
      if (e.target.closest("a")) return;
      toggleRow(row);
    });
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") {
        e.preventDefault();
        toggleRow(row);
      }
    });
  });

  document.getElementById("expand-all")?.addEventListener("click", () => {
    document.querySelectorAll("tr.summary-row").forEach((row) => {
      if (!row.hidden) toggleRow(row, true);
    });
  });

  document.getElementById("collapse-all")?.addEventListener("click", () => {
    document.querySelectorAll("tr.summary-row").forEach((row) => toggleRow(row, false));
  });

  document.getElementById("theme-toggle")?.addEventListener("click", () => {
    document.body.classList.toggle("light");
  });

  document.getElementById("fv-pct-toggle")?.addEventListener("change", (e) => {
    document.body.classList.toggle("fv-pct-mode", e.target.checked);
  });

  document.querySelectorAll("[data-tab-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      const target = btn.dataset.tabBtn;
      document.querySelectorAll("[data-tab-btn]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const mainSec = document.getElementById("tab-report");
      const guideSec = document.getElementById("tab-guide");
      if (mainSec) mainSec.hidden = target !== "report";
      if (guideSec) guideSec.hidden = target !== "guide";
    });
  });

  let activeFilter = "all";
  const applyFilters = () => {
    const q = (document.getElementById("search-box")?.value || "").trim().toLowerCase();
    document.querySelectorAll("tr.summary-row").forEach((row) => {
      const textMatch = !q || (row.dataset.search || "").includes(q);
      const tags = (row.dataset.filter || "").split(" ");
      const catMatch = activeFilter === "all" || !row.dataset.filter || tags.includes(activeFilter);
      const show = textMatch && catMatch;
      row.hidden = !show;
      const detail = row.nextElementSibling;
      if (detail && detail.classList.contains("detail-row") && !show) {
        detail.hidden = true;
        row.classList.remove("expanded");
        row.setAttribute("aria-expanded", "false");
      }
    });
  };

  document.getElementById("search-box")?.addEventListener("input", applyFilters);
  document.querySelectorAll("[data-filter-btn]").forEach((btn) => {
    btn.addEventListener("click", () => {
      activeFilter = btn.dataset.filterBtn || "all";
      document.querySelectorAll("[data-filter-btn]").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      applyFilters();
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
    """Writes a self-contained, interactive HTML screening report (Free or InvestingPro)."""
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
            f"{_esc(' · '.join(missing_cols))} — add these exact column names in InvestingPro and re-export for a complete classification.</div>"
        )
    if suspicious_pct_cols:
        warn_banners.append(
            f'<div class="warn-banner">⚠️ <strong>Percentage format warning:</strong> '
            f"{_esc(', '.join(suspicious_pct_cols))} do not appear to be in decimal format; verify thresholds before relying on results.</div>"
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

    dd_section = ""
    if "Deep Dive" in keep_buckets:
        dd_body = (
            _build_deep_dive_rows(dd_items, source_kind=source_kind)
            if dd_items
            else '<tr><td colspan="9" class="empty-msg">No companies qualified for Deep Dive in this run.</td></tr>'
        )
        dd_section = f"""
  <section id="deep-dive" class="card-section">
    <div class="section-hdr">
      <div>
        <h2>Deep Dive <span class="count-badge">{len(dd_items)}</span></h2>
        <p class="subtitle">Excellent quality (3/3 lenses) + solid health + attractive valuation. Click ticker for InvestingPro; click row to expand all 25 metrics.</p>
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
    if "Watchlist" in keep_buckets:
        wl_body = (
            _build_watchlist_rows(wl_items, source_kind=source_kind)
            if wl_items
            else '<tr><td colspan="9" class="empty-msg">No companies qualified for Watchlist in this run.</td></tr>'
        )
        wl_section = f"""
  <section id="watchlist" class="card-section">
    <div class="section-hdr">
      <div>
        <h2>Watchlist <span class="count-badge">{len(wl_items)}</span></h2>
        <p class="subtitle">Excellent quality + solid health, waiting for a better entry price (sorted by Market Cap). Click ticker for InvestingPro; click row to expand.</p>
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
      <button class="btn active" data-tab-btn="report" type="button">Summary</button>
      <button class="btn" data-tab-btn="guide" type="button">How to Read &amp; Checklist</button>
      <button class="btn" id="theme-toggle" type="button">Light / Dark</button>
    </div>
  </header>

  {''.join(warn_banners)}

  <div id="tab-report">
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

    <div class="toolbar">
      <input id="search-box" class="search-input" type="search" placeholder="Filter by ticker, company name, or alert..." />
      <label class="toggle-wrap" title="Switch Fair Value column between $ price and % upside">
        <input type="checkbox" id="fv-pct-toggle" />
        <span>Fair Value (%)</span>
      </label>
      <a class="btn" href="#deep-dive">Deep Dive ({len(dd_items)})</a>
      <a class="btn" href="#watchlist">Watchlist ({len(wl_items)})</a>
      <button class="btn" id="expand-all" type="button">Expand All</button>
      <button class="btn" id="collapse-all" type="button">Collapse All</button>
    </div>

    {dd_section}
    {wl_section}
  </div>

  {_GUIDE_SECTION_HTML}

  <footer id="methodology">
    <strong>Methodology Notes</strong>
    <ul>
      <li>{fv_note}</li>
      <li><strong>Fair Value Gauge:</strong> Green = Undervalued (≥ +20% upside) · Amber = Fair (-20% to +20%) · Red = Overvalued (≤ -20%). Use the <code>Fair Value (%)</code> switch to toggle primary display between dollar value and % upside.</li>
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


def _metric_diff_info(pro_v: Any, free_v: Any, kind: str) -> tuple[str, bool]:
    if pro_v is None or free_v is None:
        return "—", False
    if kind == "str":
        same = str(pro_v).strip().lower() == str(free_v).strip().lower()
        return ("Match" if same else "Diff"), (not same)
    diff = free_v - pro_v
    if kind == "pct":
        pp = diff * 100.0
        return f"{pp:+.1f} pp", abs(pp) >= 5.0
    if kind == "price":
        pct = (diff / abs(pro_v) * 100.0) if abs(pro_v) > 1e-6 else 0.0
        return f"{pct:+.1f}%", abs(pct) >= 20.0
    if kind == "int":
        d = int(round(diff))
        return f"{d:+d}", abs(d) >= 2
    if kind == "mult":
        return f"{diff:+.1f}x", (abs(diff) >= 4.0)
    return f"{diff:+.2f}", (abs(diff) >= 0.5)


def generate_compare_html_report(
    free_map: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    pro_map: dict[str, tuple[dict[str, Any], dict[str, Any]]],
    outpath: str | Path,
    timestamp: str,
    free_label: str,
    pro_label: str,
) -> tuple[Path, dict[str, Any]]:
    """Writes a self-contained side-by-side Free vs. InvestingPro interactive HTML report."""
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

    dd_either_cnt = sum(
        1 for tk in common_tks
        if pro_map[tk][1]["balde"] == "Deep Dive" or free_map[tk][1]["balde"] == "Deep Dive"
    )
    diff_cnt = sum(1 for tk in common_tks if pro_map[tk][1]["balde"] != free_map[tk][1]["balde"])

    rows_html: list[str] = []
    for idx, tk in enumerate(common_tks, start=1):
        fr_r, fr_e = free_map[tk]
        pr_r, pr_e = pro_map[tk]
        nm = str(pr_r.get("Name") or fr_r.get("Name") or tk).strip()
        p_bkt = BUCKET_EN.get(pr_e["balde"], pr_e["balde"])
        f_bkt = BUCKET_EN.get(fr_e["balde"], fr_e["balde"])
        is_match = pr_e["balde"] == fr_e["balde"]

        price = pr_r.get("Price, Current") or fr_r.get("Price, Current")
        p_fv = pr_r.get("Fair Value")
        f_fv = fr_r.get("Fair Value")
        fv_diff_pct = ((f_fv - p_fv) / p_fv) if (p_fv and f_fv and p_fv > 0) else None
        is_big_fv = fv_diff_pct is not None and abs(fv_diff_pct) >= 0.25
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
        if pr_e["balde"] == "Deep Dive" or fr_e["balde"] == "Deep Dive":
            tags.append("dd")
        if pr_e["balde"] == "Watchlist" or fr_e["balde"] == "Watchlist":
            tags.append("wl")

        metric_rows = []
        for col, label, kind in _COMPARE_METRICS:
            pv = pr_r.get(col)
            fv = fr_r.get(col)
            diff_txt, is_big = _metric_diff_info(pv, fv, kind)
            r_cls = ' class="diff-row"' if is_big else ""
            metric_rows.append(
                f"<tr{r_cls}><td>{_esc(label)}</td>"
                f'<td class="num">{_esc(_fmt_metric_val(pv, kind))}</td>'
                f'<td class="num">{_esc(_fmt_metric_val(fv, kind))}</td>'
                f'<td class="num">{_esc(diff_txt)}</td></tr>'
            )

        p_q, f_q = QUALITY_EN.get(pr_e["cal"], pr_e["cal"]), QUALITY_EN.get(fr_e["cal"], fr_e["cal"])
        p_h, f_h = HEALTH_EN.get(pr_e["salud"], pr_e["salud"]), HEALTH_EN.get(fr_e["salud"], fr_e["salud"])
        p_p, f_p = PRICE_EN.get(pr_e["precio"], pr_e["precio"]), PRICE_EN.get(fr_e["precio"], fr_e["precio"])
        p_lenses = " / ".join(LENS_EN.get(x, x) for x in pr_e["L"])
        f_lenses = " / ".join(LENS_EN.get(x, x) for x in fr_e["L"])

        ip_url = _investingpro_url(pr_r) or _investingpro_url(fr_r)
        yf_url = f"https://finance.yahoo.com/quote/{tk.replace('.', '-')}"
        edgar_url = _edgar_url(fr_r)
        links = []
        if ip_url:
            ft_disp = pr_r.get("Full Ticker") or fr_r.get("Full Ticker")
            links.append(
                f'<a class="ext-btn ext-primary" href="{_esc(ip_url)}" target="_blank" rel="noopener noreferrer">'
                f"InvestingPro ({_esc(ft_disp)}) ↗</a>"
            )
        links.append(
            f'<a class="ext-btn" href="{_esc(yf_url)}" target="_blank" rel="noopener noreferrer">Yahoo Finance ↗</a>'
        )
        if edgar_url:
            links.append(
                f'<a class="ext-btn" href="{_esc(edgar_url)}" target="_blank" rel="noopener noreferrer">'
                f'SEC EDGAR (CIK {_esc(fr_r["_cik"])}) ↗</a>'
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

        search_txt = f"{tk} {nm} {p_bkt} {f_bkt} {' '.join(p_alerts)} {' '.join(f_alerts)}".lower()
        rows_html.append(
            f"""
    <tr class="{row_cls}" data-search="{_esc(search_txt)}" data-filter="{_esc(' '.join(tags))}" tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}">{_ticker_link_html(link_row, source_kind='pro')}</td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_esc(nm)}</td>
      <td data-sort="{_esc(p_bkt)}"><span class="pill {_bucket_pill_class(pr_e['balde'])}">{_esc(p_bkt)}</span></td>
      <td data-sort="{_esc(f_bkt)}"><span class="pill {_bucket_pill_class(fr_e['balde'])}">{_esc(f_bkt)}</span></td>
      <td data-sort="{status_sort}">{status_pill}</td>
      <td class="num" data-sort="{_sort_val(price)}">{_esc(_fmt_price(price))}</td>
      <td class="col-fv" data-sort="{_sort_val(pr_e.get('upside'))}">{p_fv_html}</td>
      <td class="col-fv" data-sort="{_sort_val(fr_e.get('upside'))}">{f_fv_html}</td>
      <td class="num {fv_diff_cls}" data-sort="{_sort_val(abs(fv_diff_pct) if fv_diff_pct is not None else None)}">{_esc(_fmt_pct(fv_diff_pct, signed=True))}</td>
      <td class="num" data-sort="{max(pr_e['punt'], fr_e['punt'])}">{pr_e['punt']} / {fr_e['punt']}</td>
    </tr>
    <tr class="detail-row" hidden>
      <td colspan="11">
        <div class="detail-card">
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
              <div class="tribunal-hdr"><span>Metric-by-Metric Comparison</span><span class="meta">Highlighted rows show large differences</span></div>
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

    only_sections = ""
    if free_only:
        free_only.sort(key=lambda p: (0 if p[1]["balde"] == "Deep Dive" else 1, -p[1]["punt"], p[0].get("Ticker", "")))
        only_sections += f"""
  <section id="free-only" class="card-section">
    <div class="section-hdr">
      <div>
        <h2>Free-Only Deep Dive &amp; Watchlist <span class="count-badge">{len(free_only)}</span></h2>
        <p class="subtitle">Qualified in the Free Screener but not present in the InvestingPro export.</p>
      </div>
      {_list_fv_summary(free_only, 'Free-Only')}
    </div>
    <div class="table-wrap">
      <table class="data-table">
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
        <tbody>{_build_deep_dive_rows(free_only, source_kind='free')}</tbody>
      </table>
    </div>
  </section>"""

    if pro_only:
        pro_only.sort(key=lambda p: (0 if p[1]["balde"] == "Deep Dive" else 1, -p[1]["punt"], p[0].get("Ticker", "")))
        only_sections += f"""
  <section id="pro-only" class="card-section">
    <div class="section-hdr">
      <div>
        <h2>InvestingPro-Only Deep Dive &amp; Watchlist <span class="count-badge">{len(pro_only)}</span></h2>
        <p class="subtitle">Qualified in InvestingPro but not present in the latest Free Screener run (e.g., filtered out by pre-filter or non-US exchange).</p>
      </div>
      {_list_fv_summary(pro_only, 'Pro-Only')}
    </div>
    <div class="table-wrap">
      <table class="data-table">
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
        <tbody>{_build_deep_dive_rows(pro_only, source_kind='pro')}</tbody>
      </table>
    </div>
  </section>"""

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
      <button class="btn active" data-tab-btn="report" type="button">Comparison</button>
      <button class="btn" data-tab-btn="guide" type="button">How to Read &amp; Checklist</button>
      <button class="btn" id="theme-toggle" type="button">Light / Dark</button>
    </div>
  </header>

  <div id="tab-report">
    <div class="kpi-grid">
      <div class="kpi"><div class="kpi-label">Overlapping</div><div class="kpi-val">{n}</div></div>
      <div class="kpi"><div class="kpi-label">Bucket Match</div><div class="kpi-val" style="color:var(--green-fg)">{bucket_pct:.1f}%</div></div>
      <div class="kpi"><div class="kpi-label">Quality Match</div><div class="kpi-val">{qual_pct:.1f}%</div></div>
      <div class="kpi"><div class="kpi-label">Health Match</div><div class="kpi-val">{hlth_pct:.1f}%</div></div>
      <div class="kpi"><div class="kpi-label">Price Match</div><div class="kpi-val">{price_pct:.1f}%</div></div>
      <div class="kpi"><div class="kpi-label">Median FV %Err</div><div class="kpi-val" style="color:var(--blue-fg)">{med_err_s}</div></div>
    </div>

    <div class="toolbar">
      <input id="search-box" class="search-input" type="search" placeholder="Filter by ticker, company, bucket, or alert..." />
      <label class="toggle-wrap" title="Switch Fair Value columns between $ price and % upside">
        <input type="checkbox" id="fv-pct-toggle" />
        <span>Fair Value (%)</span>
      </label>
      <button class="btn active" data-filter-btn="all" type="button">All ({n})</button>
      <button class="btn" data-filter-btn="dd" type="button">Deep Dive ({dd_either_cnt})</button>
      <button class="btn" data-filter-btn="diff" type="button">Disagreements ({diff_cnt})</button>
      <button class="btn" data-filter-btn="match" type="button">Matches ({exact_bucket})</button>
      <button class="btn" id="expand-all" type="button">Expand All</button>
      <button class="btn" id="collapse-all" type="button">Collapse All</button>
    </div>

    <section id="comparison" class="card-section">
      <div class="section-hdr">
        <div>
          <h2>Side-by-Side Comparison <span class="count-badge">{n}</span></h2>
          <p class="subtitle">Click ticker to open InvestingPro; click any row to inspect all 25 indicators, 3-tribunal verdicts, and the 4-model Fair Value breakdown side by side.</p>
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
              <th class="sortable" data-col="3" data-type="str">Pro Bucket</th>
              <th class="sortable" data-col="4" data-type="str">Free Bucket</th>
              <th class="sortable" data-col="5" data-type="num">Status</th>
              <th class="num sortable" data-col="6" data-type="num">Price</th>
              <th class="num sortable" data-col="7" data-type="num">Pro Fair Value</th>
              <th class="num sortable" data-col="8" data-type="num">Free Fair Value</th>
              <th class="num sortable" data-col="9" data-type="num">FV Diff</th>
              <th class="num sortable" data-col="10" data-type="num">Score (P/F)</th>
            </tr>
          </thead>
          <tbody>{body_html}</tbody>
        </table>
      </div>
    </section>

    {only_sections}
  </div>

  {_GUIDE_SECTION_HTML}

  <footer>
    <p><strong>Fair Value Gauge:</strong> Green = Undervalued (≥ +20% upside) · Amber = Fair (-20% to +20%) · Red = Overvalued (≤ -20%). Use the <code>Fair Value (%)</code> switch to toggle between dollar value and % upside.</p>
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
