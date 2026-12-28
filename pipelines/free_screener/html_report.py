# -*- coding: utf-8 -*-
"""
Self-contained interactive HTML report generator for StockLens Free Screener.

Features:
  - Zero external dependencies (opens offline in any browser).
  - Full company names (no truncation), sortable columns, instant search filter.
  - Inline expandable 3-tribunal breakdown right underneath each company row
    (all 25 canonical metrics + transparent DCF / EV-EBIT / P-E breakdown +
    Yahoo Finance and SEC EDGAR CIK links) so you never lose your place in the table.
"""
import html
from collections import Counter
from pathlib import Path
from typing import Any

from markdown_report import (
    HEALTH_EN,
    LENS_EN,
    PRICE_EN,
    QUALITY_EN,
    _edgar_url,
    _fmt_mcap_b,
    _fmt_num,
    _fmt_pct,
    _fmt_price,
    _translate_alerts,
)


def _esc(val: Any) -> str:
    return html.escape(str(val if val is not None else ""))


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


def _lens_pill(raw_lens: str, label: str) -> str:
    en = LENS_EN.get(raw_lens, raw_lens)
    cls = "pill-green" if en == "Pass" else ("pill-amber" if en == "Mid" else "pill-red")
    return f'<span class="pill {cls}">{_esc(label)}: {_esc(en)}</span>'


def _fv_cards_html(bd: dict[str, float | None] | None) -> str:
    if not bd:
        return '<span class="muted">N/A</span>'
    chunks = []
    for key, lbl in (("dcf", "2-Stage DCF"), ("ev_ebit", "EV/EBIT Multiple"), ("pe_norm", "P/E Multiple")):
        val = bd.get(key)
        val_s = f"${val:,.2f}" if val is not None else "N/A"
        chunks.append(
            f'<div class="fv-chip"><span class="fv-k">{_esc(lbl)}</span>'
            f'<span class="fv-v">{_esc(val_s)}</span></div>'
        )
    return '<div class="fv-grid">' + "".join(chunks) + "</div>"


def _detail_panel_html(row: dict[str, Any], ev: dict[str, Any], col_count: int) -> str:
    tk = str(row.get("Ticker") or "")
    up_s = _fmt_pct(ev.get("upside"), signed=True)
    pio = f"{int(row['Piotroski Score'])}/9" if row.get("Piotroski Score") is not None else "N/A"
    pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
    hl_lbl = HEALTH_EN.get(ev["salud"], ev["salud"])
    q_lbl = QUALITY_EN.get(ev["cal"], ev["cal"])
    al = _translate_alerts(row, ev)
    lenses_raw = ev.get("L") or ["N/D", "N/D", "N/D"]
    lens_html = " ".join(
        _lens_pill(lenses_raw[i] if i < len(lenses_raw) else "N/D", lbl)
        for i, lbl in enumerate(("Greenblatt", "MSCI", "AQR"))
    )

    yf_url = f"https://finance.yahoo.com/quote/{tk.replace('.', '-')}"
    edgar_url = _edgar_url(row)
    edgar_btn = (
        f'<a class="ext-btn" href="{_esc(edgar_url)}" target="_blank" rel="noopener noreferrer">'
        f'SEC EDGAR (CIK {_esc(row["_cik"])}) ↗</a>'
        if edgar_url
        else ""
    )

    alert_html = ""
    if al != "—":
        alert_html = f'<div class="alert-bar">⚠️ <strong>Alerts:</strong> {_esc(al)}</div>'

    return f"""
    <tr class="detail-row" hidden>
      <td colspan="{col_count}">
        <div class="detail-card">
          {alert_html}
          <div class="tribunal-grid">
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Valuation</span>
                <span class="pill {_price_pill_class(pr_lbl)}">{_esc(pr_lbl)}</span>
              </div>
              <dl class="kv-list">
                <div><dt>Price</dt><dd>{_esc(_fmt_price(row.get('Price, Current')))}</dd></div>
                <div><dt>Fair Value</dt><dd>{_esc(_fmt_price(row.get('Fair Value')))} ({_esc(up_s)})</dd></div>
                <div><dt>Analyst Target</dt><dd>{_esc(_fmt_price(row.get('_analyst_target')))} · {_esc(row.get('Fair Value Label (Analyst Targets)') or 'N/A')}</dd></div>
                <div><dt>EV / EBIT</dt><dd>{_esc(_fmt_num(row.get('EV / EBIT'), 1))}x</dd></div>
                <div><dt>FCF Yield</dt><dd>{_esc(_fmt_pct(row.get('Free Cash Flow Yield')))}</dd></div>
                <div><dt>P/E · PEG Fwd</dt><dd>{_esc(_fmt_num(row.get('P/E Ratio'), 1))}x · {_esc(_fmt_num(row.get('PEG Ratio Fwd'), 2))}</dd></div>
              </dl>
              <div class="sub-label">Fair Value Model Breakdown</div>
              {_fv_cards_html(row.get('_fv_breakdown'))}
            </div>
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Quality</span>
                <span class="pill pill-blue">{_esc(q_lbl)}</span>
              </div>
              <div class="lens-row">{lens_html}</div>
              <dl class="kv-list">
                <div><dt>ROIC (LTM / 5y)</dt><dd>{_esc(_fmt_pct(row.get('Return on Invested Capital')))} / {_esc(_fmt_pct(row.get('Avg Return on Invested Capital (5y)')))}</dd></div>
                <div><dt>ROE</dt><dd>{_esc(_fmt_pct(row.get('Return on Equity')))}</dd></div>
                <div><dt>Gross Margin</dt><dd>{_esc(_fmt_pct(row.get('Gross Profit Margin')))}</dd></div>
                <div><dt>Rev CAGR (5y)</dt><dd>{_esc(_fmt_pct(row.get('Revenue CAGR (5y)')))}</dd></div>
                <div><dt>Avg EPS Growth (5y)</dt><dd>{_esc(_fmt_pct(row.get('Avg EPS Growth (5y)')))}</dd></div>
                <div><dt>FCF / Net Income</dt><dd>{_esc(_fmt_num(row.get('FCF / Net Income'), 2))}</dd></div>
                <div><dt>Buyback Yield</dt><dd>{_esc(_fmt_pct(row.get('Buyback Yield')))}</dd></div>
              </dl>
            </div>
            <div class="tribunal-box">
              <div class="tribunal-hdr">
                <span>Financial Health</span>
                <span class="pill {_health_pill_class(hl_lbl)}">{_esc(hl_lbl)}</span>
              </div>
              <dl class="kv-list">
                <div><dt>Piotroski F-Score</dt><dd>{_esc(pio)}</dd></div>
                <div><dt>Altman Z-Score</dt><dd>{_esc(_fmt_num(row.get('Altman Z-Score'), 2))}</dd></div>
                <div><dt>Beneish M-Score</dt><dd>{_esc(_fmt_num(row.get('Beneish M-Score'), 2))}</dd></div>
                <div><dt>Debt / Capital</dt><dd>{_esc(_fmt_pct(row.get('Total Debt / Total Capital')))}</dd></div>
                <div><dt>Beta (5y)</dt><dd>{_esc(_fmt_num(row.get('Beta (5 Year)'), 2))}</dd></div>
                <div><dt>Health Model</dt><dd>{_esc(row.get('Overall Health Label') or 'N/A')}</dd></div>
                <div><dt>Market Cap</dt><dd>{_esc(_fmt_mcap_b(row.get('Market Cap (Adjusted)')))}</dd></div>
              </dl>
            </div>
          </div>
          <div class="detail-links">
            <a class="ext-btn" href="{_esc(yf_url)}" target="_blank" rel="noopener noreferrer">Yahoo Finance ↗</a>
            {edgar_btn}
          </div>
        </div>
      </td>
    </tr>"""


def _sort_val(v: float | None) -> str:
    return "" if v is None else f"{v:.6f}"


def _build_deep_dive_rows(items: list[tuple[dict[str, Any], dict[str, Any]]]) -> str:
    rows_html = []
    for idx, (row, ev) in enumerate(items, start=1):
        tk = str(row.get("Ticker") or "")
        nm = str(row.get("Name") or tk).strip()
        hlth = HEALTH_EN.get(ev["salud"], ev["salud"])
        up = ev.get("upside")
        up_cls = "num-pos" if (up is not None and up > 0) else ("num-neg" if (up is not None and up < 0) else "")
        search_txt = f"{tk} {nm}".lower()
        rows_html.append(
            f"""
    <tr class="summary-row" data-search="{_esc(search_txt)}" tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}"><strong>{_esc(tk)}</strong></td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_esc(nm)}</td>
      <td class="num" data-sort="{ev['punt']}"><strong>{ev['punt']}/10</strong></td>
      <td class="num" data-sort="{_sort_val(row.get('Price, Current'))}">{_esc(_fmt_price(row.get('Price, Current')))}</td>
      <td class="num" data-sort="{_sort_val(row.get('Fair Value'))}">{_esc(_fmt_price(row.get('Fair Value')))}</td>
      <td class="num {up_cls}" data-sort="{_sort_val(up)}"><strong>{_esc(_fmt_pct(up, signed=True))}</strong></td>
      <td data-sort="{_esc(hlth)}"><span class="pill {_health_pill_class(hlth)}">{_esc(hlth)}</span></td>
    </tr>"""
            + _detail_panel_html(row, ev, col_count=8)
        )
    return "\n".join(rows_html)


def _build_watchlist_rows(items: list[tuple[dict[str, Any], dict[str, Any]]]) -> str:
    rows_html = []
    for idx, (row, ev) in enumerate(items, start=1):
        tk = str(row.get("Ticker") or "")
        nm = str(row.get("Name") or tk).strip()
        pr_lbl = PRICE_EN.get(ev["precio"], ev["precio"])
        up = ev.get("upside")
        up_cls = "num-pos" if (up is not None and up > 0) else ("num-neg" if (up is not None and up < 0) else "")
        mcap = row.get("Market Cap (Adjusted)")
        search_txt = f"{tk} {nm}".lower()
        rows_html.append(
            f"""
    <tr class="summary-row" data-search="{_esc(search_txt)}" tabindex="0" role="button" aria-expanded="false">
      <td class="num col-idx" data-sort="{idx}"><span class="chev">▸</span> {idx}</td>
      <td class="col-tk" data-sort="{_esc(tk)}"><strong>{_esc(tk)}</strong></td>
      <td class="col-name" data-sort="{_esc(nm.lower())}">{_esc(nm)}</td>
      <td class="num" data-sort="{_sort_val(mcap)}">{_esc(_fmt_mcap_b(mcap))}</td>
      <td class="num" data-sort="{ev['punt']}">{ev['punt']}/10</td>
      <td class="num" data-sort="{_sort_val(row.get('Price, Current'))}">{_esc(_fmt_price(row.get('Price, Current')))}</td>
      <td class="num" data-sort="{_sort_val(row.get('Fair Value'))}">{_esc(_fmt_price(row.get('Fair Value')))}</td>
      <td class="num {up_cls}" data-sort="{_sort_val(up)}">{_esc(_fmt_pct(up, signed=True))}</td>
      <td data-sort="{_esc(pr_lbl)}"><span class="pill {_price_pill_class(pr_lbl)}">{_esc(pr_lbl)}</span></td>
    </tr>"""
            + _detail_panel_html(row, ev, col_count=9)
        )
    return "\n".join(rows_html)


def generate_html_report(
    evaluated: list[tuple[dict[str, Any], dict[str, Any]]],
    outpath: str | Path,
    timestamp: str,
    mode_label: str,
    keep_buckets: list[str],
    cloud_stats: dict[str, Any] | None = None,
    edgar_hits: int = 0,
    errors: int = 0,
) -> Path:
    """Writes a self-contained, interactive HTML screening report to outpath."""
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

    ts_display = timestamp.replace("_", " ")
    funnel_note = (
        f"Cloud pre-filter: {cloud_stats['cloud_total']} matches "
        f"(ROE ≥ {cloud_stats['min_roe']}%, ROTC ≥ {cloud_stats['min_rotc']}%) · "
        f"{cloud_stats['excluded_sector']} Financials/Utilities excluded · "
        f"{len(evaluated)} evaluated ({edgar_hits} SEC EDGAR XBRL, {errors} errors)"
        if cloud_stats
        else f"{len(evaluated)} evaluated ({edgar_hits} SEC EDGAR XBRL, {errors} errors)"
    )

    dd_section = ""
    if "Deep Dive" in keep_buckets:
        dd_body = (
            _build_deep_dive_rows(dd_items)
            if dd_items
            else '<tr><td colspan="8" class="empty-msg">No companies qualified for Deep Dive in this run.</td></tr>'
        )
        dd_section = f"""
  <section id="deep-dive" class="card-section">
    <div class="section-hdr">
      <div>
        <h2>Deep Dive <span class="count-badge">{len(dd_items)}</span></h2>
        <p class="subtitle">Excellent business quality (3/3 lenses) + solid financial health + attractive valuation. Click any row to expand all 25 metrics and source links inline.</p>
      </div>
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
            <th class="num sortable" data-col="6" data-type="num">Upside</th>
            <th class="sortable" data-col="7" data-type="str">Health</th>
          </tr>
        </thead>
        <tbody>
          {dd_body}
        </tbody>
      </table>
    </div>
  </section>"""

    wl_section = ""
    if "Watchlist" in keep_buckets:
        wl_body = (
            _build_watchlist_rows(wl_items)
            if wl_items
            else '<tr><td colspan="9" class="empty-msg">No companies qualified for Watchlist in this run.</td></tr>'
        )
        wl_section = f"""
  <section id="watchlist" class="card-section">
    <div class="section-hdr">
      <div>
        <h2>Watchlist <span class="count-badge">{len(wl_items)}</span></h2>
        <p class="subtitle">Excellent business quality + solid financial health, waiting for a better entry price. Sorted by Market Cap. Click any row to expand full metrics inline.</p>
      </div>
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
            <th class="num sortable" data-col="7" data-type="num">Upside</th>
            <th class="sortable" data-col="8" data-type="str">Valuation</th>
          </tr>
        </thead>
        <tbody>
          {wl_body}
        </tbody>
      </table>
    </div>
  </section>"""

    doc = f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8" />
<meta name="viewport" content="width=device-width, initial-scale=1" />
<title>StockLens Screening Report ({_esc(ts_display)})</title>
<style>
  :root {{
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
  }}
  body.light {{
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
  }}
  * {{ box-sizing: border-box; }}
  html {{ scroll-behavior: smooth; }}
  body {{
    margin: 0;
    background: var(--bg);
    color: var(--text);
    font-family: -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, Helvetica, Arial, sans-serif;
    line-height: 1.5;
  }}
  .container {{
    max-width: 1220px;
    margin: 0 auto;
    padding: 24px 20px 64px;
  }}
  header {{
    display: flex;
    flex-wrap: wrap;
    justify-content: space-between;
    align-items: flex-start;
    gap: 16px;
    margin-bottom: 20px;
    border-bottom: 1px solid var(--border);
    padding-bottom: 16px;
  }}
  h1 {{ margin: 0 0 6px; font-size: 1.55rem; }}
  .meta {{ color: var(--muted); font-size: 0.9rem; margin: 0; }}
  .kpi-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(160px, 1fr));
    gap: 12px;
    margin-bottom: 18px;
  }}
  .kpi {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 10px;
    padding: 12px 14px;
  }}
  .kpi-label {{ color: var(--muted); font-size: 0.78rem; text-transform: uppercase; letter-spacing: 0.04em; }}
  .kpi-val {{ font-size: 1.35rem; font-weight: 700; margin-top: 2px; }}
  .toolbar {{
    position: sticky;
    top: 0;
    z-index: 20;
    background: var(--bg);
    padding: 10px 0 14px;
    display: flex;
    flex-wrap: wrap;
    align-items: center;
    gap: 10px;
    border-bottom: 1px solid var(--border);
    margin-bottom: 24px;
  }}
  .search-input {{
    flex: 1 1 240px;
    padding: 8px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.92rem;
  }}
  .search-input:focus {{ outline: 2px solid var(--accent); border-color: transparent; }}
  .btn {{
    padding: 7px 12px;
    border-radius: 8px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--text);
    font-size: 0.85rem;
    cursor: pointer;
    text-decoration: none;
    display: inline-flex;
    align-items: center;
    gap: 6px;
  }}
  .btn:hover {{ background: var(--surface-2); border-color: var(--accent); }}
  .card-section {{ margin-bottom: 36px; scroll-margin-top: 68px; }}
  h2 {{ margin: 0 0 4px; font-size: 1.25rem; display: flex; align-items: center; gap: 8px; }}
  .count-badge {{
    font-size: 0.82rem;
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 999px;
    padding: 1px 9px;
    color: var(--muted);
  }}
  .subtitle {{ margin: 0 0 12px; color: var(--muted); font-size: 0.88rem; }}
  .table-wrap {{
    overflow-x: auto;
    border: 1px solid var(--border);
    border-radius: 10px;
    background: var(--surface);
  }}
  table.data-table {{
    width: 100%;
    border-collapse: collapse;
    font-size: 0.9rem;
  }}
  table.data-table th, table.data-table td {{
    padding: 10px 12px;
    border-bottom: 1px solid var(--border);
    text-align: left;
    white-space: nowrap;
  }}
  table.data-table td.col-name {{ white-space: normal; min-width: 210px; }}
  table.data-table thead th {{
    background: var(--surface-2);
    color: var(--muted);
    font-weight: 600;
    font-size: 0.8rem;
    text-transform: uppercase;
    letter-spacing: 0.03em;
    user-select: none;
  }}
  table.data-table thead th.sortable {{ cursor: pointer; }}
  table.data-table thead th.sortable:hover {{ color: var(--text); }}
  table.data-table thead th.sort-asc::after {{ content: " ▲"; font-size: 0.7rem; }}
  table.data-table thead th.sort-desc::after {{ content: " ▼"; font-size: 0.7rem; }}
  .num {{ text-align: right !important; font-variant-numeric: tabular-nums; }}
  .num-pos {{ color: var(--green-fg); }}
  .num-neg {{ color: var(--red-fg); }}
  tr.summary-row {{ cursor: pointer; transition: background 0.12s; }}
  tr.summary-row:hover {{ background: var(--hover); }}
  tr.summary-row.expanded {{ background: var(--surface-2); }}
  .col-tk strong {{ color: var(--accent); }}
  .chev {{ display: inline-block; width: 12px; color: var(--muted); transition: transform 0.15s; }}
  tr.summary-row.expanded .chev {{ transform: rotate(90deg); color: var(--accent); }}
  tr.detail-row > td {{ padding: 0; background: var(--bg); }}
  .detail-card {{
    padding: 16px 18px;
    border-bottom: 1px solid var(--border);
  }}
  .alert-bar {{
    background: var(--amber-bg);
    color: var(--amber-fg);
    border-radius: 8px;
    padding: 8px 12px;
    margin-bottom: 12px;
    font-size: 0.86rem;
  }}
  .tribunal-grid {{
    display: grid;
    grid-template-columns: repeat(auto-fit, minmax(290px, 1fr));
    gap: 14px;
  }}
  .tribunal-box {{
    background: var(--surface);
    border: 1px solid var(--border);
    border-radius: 8px;
    padding: 12px 14px;
  }}
  .tribunal-hdr {{
    display: flex;
    justify-content: space-between;
    align-items: center;
    font-weight: 700;
    font-size: 0.9rem;
    margin-bottom: 10px;
    padding-bottom: 6px;
    border-bottom: 1px solid var(--border);
  }}
  .lens-row {{ display: flex; flex-wrap: wrap; gap: 6px; margin-bottom: 10px; }}
  .kv-list {{ margin: 0; display: grid; gap: 5px; font-size: 0.84rem; }}
  .kv-list > div {{ display: flex; justify-content: space-between; gap: 12px; }}
  .kv-list dt {{ color: var(--muted); }}
  .kv-list dd {{ margin: 0; font-weight: 600; text-align: right; font-variant-numeric: tabular-nums; }}
  .sub-label {{ margin: 10px 0 6px; font-size: 0.78rem; color: var(--muted); text-transform: uppercase; letter-spacing: 0.03em; }}
  .fv-grid {{ display: grid; grid-template-columns: repeat(3, 1fr); gap: 6px; }}
  .fv-chip {{
    background: var(--surface-2);
    border: 1px solid var(--border);
    border-radius: 6px;
    padding: 6px 8px;
    text-align: center;
  }}
  .fv-k {{ display: block; font-size: 0.72rem; color: var(--muted); }}
  .fv-v {{ display: block; font-size: 0.84rem; font-weight: 700; margin-top: 2px; font-variant-numeric: tabular-nums; }}
  .detail-links {{ display: flex; flex-wrap: wrap; gap: 8px; margin-top: 12px; }}
  .ext-btn {{
    padding: 6px 11px;
    border-radius: 6px;
    border: 1px solid var(--border);
    background: var(--surface);
    color: var(--accent);
    text-decoration: none;
    font-size: 0.82rem;
    font-weight: 600;
  }}
  .ext-btn:hover {{ background: var(--surface-2); border-color: var(--accent); }}
  .pill {{
    display: inline-block;
    padding: 2px 8px;
    border-radius: 999px;
    font-size: 0.76rem;
    font-weight: 600;
  }}
  .pill-green {{ background: var(--green-bg); color: var(--green-fg); }}
  .pill-amber {{ background: var(--amber-bg); color: var(--amber-fg); }}
  .pill-red {{ background: var(--red-bg); color: var(--red-fg); }}
  .pill-blue {{ background: var(--blue-bg); color: var(--blue-fg); }}
  .empty-msg {{ text-align: center; color: var(--muted); padding: 24px !important; }}
  footer {{
    border-top: 1px solid var(--border);
    padding-top: 16px;
    color: var(--muted);
    font-size: 0.84rem;
  }}
  footer ul {{ margin: 8px 0 12px; padding-left: 18px; }}
</style>
</head>
<body>
<div class="container">
  <header>
    <div>
      <h1>StockLens Screening Report</h1>
      <p class="meta">{_esc(ts_display)} · {_esc(mode_label)} · SEC EDGAR XBRL + yfinance + Canonical AAI Motor (v1 r13)</p>
      <p class="meta">{_esc(funnel_note)}</p>
    </div>
    <button class="btn" id="theme-toggle" type="button">Toggle Light / Dark</button>
  </header>

  <div class="kpi-grid">
    <div class="kpi"><div class="kpi-label">Evaluated</div><div class="kpi-val">{len(evaluated)}</div></div>
    <div class="kpi"><div class="kpi-label">Deep Dive</div><div class="kpi-val" style="color:var(--green-fg)">{counts['Deep Dive']}</div></div>
    <div class="kpi"><div class="kpi-label">Watchlist</div><div class="kpi-val" style="color:var(--blue-fg)">{counts['Watchlist']}</div></div>
    <div class="kpi"><div class="kpi-label">Filtered Out</div><div class="kpi-val">{counts['Neutral'] + counts['Descartada']}</div></div>
    <div class="kpi"><div class="kpi-label">SEC EDGAR XBRL</div><div class="kpi-val">{edgar_hits}</div></div>
  </div>

  <div class="toolbar">
    <input id="search-box" class="search-input" type="search" placeholder="Filter by ticker or company name..." />
    <a class="btn" href="#deep-dive">Deep Dive ({len(dd_items)})</a>
    <a class="btn" href="#watchlist">Watchlist ({len(wl_items)})</a>
    <button class="btn" id="expand-all" type="button">Expand All</button>
    <button class="btn" id="collapse-all" type="button">Collapse All</button>
  </div>

  {dd_section}
  {wl_section}

  <footer id="methodology">
    <strong>Methodology Notes</strong>
    <ul>
      <li><strong>Transparent Fair Value:</strong> Median of 3 models — 2-stage FCF DCF (CAPM WACC, 2.75% terminal growth), quality-adjusted EV/EBIT multiple, and LTM/Forward P/E multiple.</li>
      <li><strong>LTM Financial Health:</strong> Piotroski F-Score and Beneish M-Score computed on trailing 12-month SEC EDGAR (<code>10-Q</code> + <code>10-K</code>) snapshots, plus Altman Z-Score.</li>
      <li><strong>3-Tribunal Scoring:</strong> Quality (Greenblatt + MSCI + AQR) → Health (Piotroski ≥ 7, Altman ≥ 3, Beneish ≤ -1.78) → Valuation (EV/EBIT ≤ 10, Upside ≥ 20%, FCF Yield ≥ 4%, Analyst Consensus).</li>
    </ul>
    <p><strong>Educational Disclaimer:</strong> Quantitative research and screening tool only—not financial advice or a buy/sell recommendation. <em>Deep Dive</em> means research thoroughly, not buy.</p>
  </footer>
</div>

<script>
(() => {{
  const toggleRow = (row, forceState) => {{
    const detail = row.nextElementSibling;
    if (!detail || !detail.classList.contains("detail-row")) return;
    const expand = forceState !== undefined ? forceState : detail.hidden;
    detail.hidden = !expand;
    row.classList.toggle("expanded", expand);
    row.setAttribute("aria-expanded", String(expand));
  }};

  document.querySelectorAll("tr.summary-row").forEach((row) => {{
    row.addEventListener("click", () => toggleRow(row));
    row.addEventListener("keydown", (e) => {{
      if (e.key === "Enter" || e.key === " ") {{
        e.preventDefault();
        toggleRow(row);
      }}
    }});
  }});

  document.getElementById("expand-all")?.addEventListener("click", () => {{
    document.querySelectorAll("tr.summary-row").forEach((row) => {{
      if (!row.hidden) toggleRow(row, true);
    }});
  }});

  document.getElementById("collapse-all")?.addEventListener("click", () => {{
    document.querySelectorAll("tr.summary-row").forEach((row) => toggleRow(row, false));
  }});

  document.getElementById("theme-toggle")?.addEventListener("click", () => {{
    document.body.classList.toggle("light");
  }});

  const searchBox = document.getElementById("search-box");
  searchBox?.addEventListener("input", () => {{
    const q = searchBox.value.trim().toLowerCase();
    document.querySelectorAll("tr.summary-row").forEach((row) => {{
      const match = !q || (row.dataset.search || "").includes(q);
      row.hidden = !match;
      const detail = row.nextElementSibling;
      if (detail && detail.classList.contains("detail-row") && !match) {{
        detail.hidden = true;
        row.classList.remove("expanded");
        row.setAttribute("aria-expanded", "false");
      }}
    }});
  }});

  document.querySelectorAll("table.data-table").forEach((table) => {{
    const tbody = table.querySelector("tbody");
    const headers = table.querySelectorAll("thead th.sortable");
    headers.forEach((th) => {{
      th.addEventListener("click", () => {{
        const colIdx = Number(th.dataset.col);
        const type = th.dataset.type || "str";
        const asc = !th.classList.contains("sort-asc");
        headers.forEach((h) => h.classList.remove("sort-asc", "sort-desc"));
        th.classList.add(asc ? "sort-asc" : "sort-desc");

        const pairs = [];
        const rows = Array.from(tbody.children);
        for (let i = 0; i < rows.length; i++) {{
          if (rows[i].classList.contains("summary-row")) {{
            const next = rows[i + 1]?.classList.contains("detail-row") ? rows[i + 1] : null;
            pairs.push([rows[i], next]);
          }}
        }}

        pairs.sort((a, b) => {{
          const av = a[0].children[colIdx]?.dataset.sort ?? "";
          const bv = b[0].children[colIdx]?.dataset.sort ?? "";
          if (type === "num") {{
            const an = av === "" ? -Infinity : Number(av);
            const bn = bv === "" ? -Infinity : Number(bv);
            return asc ? an - bn : bn - an;
          }}
          return asc ? av.localeCompare(bv) : bv.localeCompare(av);
        }});

        pairs.forEach(([summary, detail]) => {{
          tbody.appendChild(summary);
          if (detail) tbody.appendChild(detail);
        }});
      }});
    }});
  }});
}})();
</script>
</body>
</html>
"""
    out.write_text(doc, encoding="utf-8")
    return out
