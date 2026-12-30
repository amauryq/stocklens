# -*- coding: utf-8 -*-
"""
Transparent calculation of all 25 canonical screening indicators from:
  1) SEC EDGAR XBRL annual & quarterly filings (5-10y history for 5y averages, CAGR, LTM Piotroski/Beneish, Altman)
  2) yfinance market data & LTM statements (price, Market Cap, EV, Beta, analyst targets, and IFRS fallback)

Includes transparent models replacing InvestingPro's two proprietary metrics:
  - Fair Value: median of 4 auditable models (2-stage FCF DCF + sector/quality-adjusted EV/EBIT + EV/EBITDA + LTM/Forward P/E)
  - Overall Health Label: transparent 0-100 composite (Piotroski + Altman + Profitability + Cash/Debt)
"""
import math
from statistics import median
from typing import Any

# Sector-aware growth & valuation multiple caps:
# (max_5y_growth, max_ev_ebit, max_ev_ebitda, max_pe, is_commodity_cyclical)
_SECTOR_FV_CAPS: dict[str, tuple[float, float, float, float, bool]] = {
    "Energy":                 (0.06, 10.5,  7.5, 12.5, True),
    "Basic Materials":        (0.06, 11.5,  8.5, 13.5, True),
    "Consumer Cyclical":      (0.10, 15.5, 11.5, 17.5, False),
    "Industrials":            (0.11, 18.0, 13.5, 20.5, False),
    "Consumer Defensive":     (0.09, 17.5, 13.5, 20.5, False),
    "Utilities":              (0.06, 14.5, 10.5, 16.5, False),
    "Real Estate":            (0.07, 15.5, 12.0, 17.5, False),
    "Healthcare":             (0.13, 21.5, 16.0, 23.5, False),
    "Communication Services": (0.13, 21.0, 15.5, 23.5, False),
    "Technology":             (0.15, 24.0, 18.5, 26.5, False),
}


def _clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def _safe_div(a: float | None, b: float | None) -> float | None:
    if a is None or b is None or b == 0:
        return None
    return a / b


def _yf_ltm_sum(q_dict: dict[str, dict[str, float]], keys: list[str]) -> float | None:
    """Suma los últimos 4 trimestres válidos de yfinance (ignorando trimestres vacíos/placeholder) para LTM real."""
    if not q_dict:
        return None
    valid_vals: list[float] = []
    for d in sorted(q_dict.keys(), reverse=True):
        row = q_dict[d]
        if not row:
            continue
        for k in keys:
            if k in row and row[k] is not None:
                valid_vals.append(float(row[k]))
                break
        if len(valid_vals) == 4:
            return sum(valid_vals)
    return None


def _yf_latest_val(d_dict: dict[str, dict[str, float]], keys: list[str]) -> float | None:
    if not d_dict:
        return None
    for d in sorted(d_dict.keys(), reverse=True):
        row = d_dict[d]
        for k in keys:
            if k in row:
                return row[k]
    return None


def _yf_annual_series(d_dict: dict[str, dict[str, float]], keys: list[str]) -> dict[str, float]:
    out: dict[str, float] = {}
    for d, row in sorted(d_dict.items()):
        for k in keys:
            if k in row:
                out[d] = row[k]
                break
    return out


def _merge_series(primary: dict[str, float], fallback: dict[str, float]) -> dict[str, float]:
    """Combina serie anual de SEC EDGAR (más años) con yfinance (relleno si falta algún año reciente o si es emisor extranjero)."""
    merged = dict(primary)
    primary_years = {d[:4] for d in primary}
    for d, v in fallback.items():
        if d[:4] not in primary_years:
            merged[d] = v
    return dict(sorted(merged.items()))


def _compute_cagr(series: dict[str, float], target_years: int = 5) -> float | None:
    """CAGR a ~5 años (usa 4-5 años disponibles si hay 5-6 puntos anuales)."""
    pts = [(d, v) for d, v in sorted(series.items()) if v is not None]
    if len(pts) < 3:
        return None
    # Elegir el último punto y el punto `target_years` antes (o el más antiguo disponible dentro de [3, target_years])
    end_d, end_v = pts[-1]
    start_idx = max(0, len(pts) - 1 - target_years)
    start_d, start_v = pts[start_idx]
    span = len(pts) - 1 - start_idx
    if span < 2 or start_v <= 0 or end_v <= 0:
        return None
    return (end_v / start_v) ** (1.0 / span) - 1.0


def _compute_avg_growth_5y(series: dict[str, float], ltm_val: float | None = None) -> float | None:
    """
    Calcula Avg EPS Growth (5y): promedio aritmético de las variaciones YoY de los últimos 5 años
    sobre EPS diluido ajustado por splits (incluyendo LTM si representa un nuevo período en curso).
    """
    pts = [v for _, v in sorted(series.items()) if v is not None]
    if ltm_val is not None:
        if not pts:
            return None
        if abs(ltm_val - pts[-1]) / max(abs(pts[-1]), 0.1) > 0.03:
            pts.append(ltm_val)
    pts = pts[-6:]
    if len(pts) < 3:
        return None
    yoy = []
    for i in range(1, len(pts)):
        prev_v, cur_v = pts[i - 1], pts[i]
        if abs(prev_v) > 0.01:
            g = (cur_v - prev_v) / abs(prev_v)
            yoy.append(_clamp(g, -2.0, 15.0))
    if yoy:
        return sum(yoy) / len(yoy)
    return _compute_cagr(series, target_years=5)


def _score_piotroski_pair(cur: dict[str, float], prv: dict[str, float]) -> float | None:
    """Piotroski F-Score (0-9) dados dos snapshots separados 1 año (LTM actual vs LTM previo, o anual)."""
    ta1, ta0 = cur.get("total_assets"), prv.get("total_assets")
    ni1, ni0 = cur.get("net_income"), prv.get("net_income")
    cfo1 = cur.get("cfo")
    rev1, rev0 = cur.get("revenue"), prv.get("revenue")
    if any(x is None for x in (ta1, ta0, ni1, ni0, cfo1, rev1, rev0)) or ta1 <= 0 or ta0 <= 0:
        return None

    score = 0
    # 1. ROA > 0 (convención Ending Total Assets validada contra InvestingPro)
    roa1 = ni1 / ta1
    roa0 = ni0 / ta0
    if roa1 > 0:
        score += 1
    # 2. CFO > 0
    if cfo1 > 0:
        score += 1
    # 3. Delta ROA > 0
    if roa1 > roa0:
        score += 1
    # 4. Accruals: CFO > Net Income
    if cfo1 > ni1:
        score += 1
    # 5. Delta Leverage < 0 (Long-Term Debt / Total Assets; si ambas son 0, no aumenta apalancamiento)
    ltd1 = cur.get("long_term_debt", 0.0)
    ltd0 = prv.get("long_term_debt", 0.0)
    lev1 = ltd1 / ta1
    lev0 = ltd0 / ta0
    if lev1 < lev0 or (ltd1 == 0.0 and ltd0 == 0.0):
        score += 1
    # 6. Delta Liquidity > 0 (Current Ratio)
    ca1, cl1 = cur.get("current_assets"), cur.get("current_liabilities")
    ca0, cl0 = prv.get("current_assets"), prv.get("current_liabilities")
    if ca1 is not None and cl1 and ca0 is not None and cl0:
        if (ca1 / cl1) > (ca0 / cl0):
            score += 1
    # 7. No dilution (acciones diluidas no crecieron > 0.5%)
    sh1, sh0 = cur.get("shares_diluted"), prv.get("shares_diluted")
    if sh1 is not None and sh0 is not None and sh1 <= sh0 * 1.005:
        score += 1
    # 8. Delta Gross Margin > 0
    gp1, gp0 = cur.get("gross_profit"), prv.get("gross_profit")
    if gp1 is not None and gp0 is not None and rev1 > 0 and rev0 > 0:
        if (gp1 / rev1) > (gp0 / rev0):
            score += 1
    # 9. Delta Asset Turnover > 0
    if (rev1 / ta1) > (rev0 / ta0):
        score += 1

    return float(score)


def _compute_piotroski(
    ann: dict[str, dict[str, float]],
    ltm_pair: tuple[dict[str, float], dict[str, float]] | None = None,
) -> float | None:
    """Piotroski F-Score (0-9): prefiere LTM actual vs LTM previo (10-Q/10-K); respaldo a últimos 2 cierres anuales."""
    if ltm_pair is not None:
        val = _score_piotroski_pair(ltm_pair[0], ltm_pair[1])
        if val is not None:
            return val
    ta_s, ni_s, cfo_s, rev_s = ann["total_assets"], ann["net_income"], ann["cfo"], ann["revenue"]
    common_dts = sorted(set(ta_s) & set(ni_s) & set(cfo_s) & set(rev_s))
    if len(common_dts) < 2:
        return None
    t1, t0 = common_dts[-1], common_dts[-2]
    keys = (
        "total_assets", "net_income", "cfo", "revenue", "long_term_debt",
        "current_assets", "current_liabilities", "shares_diluted", "gross_profit",
    )
    cur = {k: ann[k][t1] for k in keys if t1 in ann[k]}
    prv = {k: ann[k][t0] for k in keys if t0 in ann[k]}
    return _score_piotroski_pair(cur, prv)


def _compute_altman_z(
    ta: float | None,
    ca: float | None,
    cl: float | None,
    re: float | None,
    ebit: float | None,
    mcap: float | None,
    tl: float | None,
    rev: float | None,
) -> float | None:
    """Altman Z-Score clásico (1968)."""
    if not ta or ta <= 0 or not tl or tl <= 0 or mcap is None or ebit is None or rev is None:
        return None
    wc = (ca - cl) if (ca is not None and cl is not None) else 0.0
    re_val = re if re is not None else 0.0
    x1 = wc / ta
    x2 = re_val / ta
    x3 = ebit / ta
    x4 = mcap / tl
    x5 = rev / ta
    return 1.2 * x1 + 1.4 * x2 + 3.3 * x3 + 0.6 * x4 + 1.0 * x5


def _score_beneish_pair(cur: dict[str, float], prv: dict[str, float]) -> float | None:
    """Beneish M-Score (1999, modelo de 8 variables) dados dos snapshots separados 1 año."""
    ta1, ta0 = cur.get("total_assets"), prv.get("total_assets")
    rev1, rev0 = cur.get("revenue"), prv.get("revenue")
    ni1, cfo1 = cur.get("net_income"), cur.get("cfo")
    if any(x is None for x in (ta1, ta0, rev1, rev0, ni1, cfo1)) or ta1 <= 0 or ta0 <= 0 or rev1 <= 0 or rev0 <= 0:
        return None

    ar1, ar0 = cur.get("receivables"), prv.get("receivables")
    dsri = ((ar1 / rev1) / (ar0 / rev0)) if (ar1 is not None and ar0 and ar0 > 0) else 1.0

    gp1, gp0 = cur.get("gross_profit"), prv.get("gross_profit")
    gmi = ((gp0 / rev0) / (gp1 / rev1)) if (gp1 and gp0 and gp1 > 0 and gp0 > 0) else 1.0

    ca1, ca0 = cur.get("current_assets"), prv.get("current_assets")
    ppe1, ppe0 = cur.get("ppe"), prv.get("ppe")
    if ca1 is not None and ca0 is not None and ppe1 is not None and ppe0 is not None:
        aq1 = max(0.0, 1.0 - (ca1 + ppe1) / ta1)
        aq0 = max(0.0, 1.0 - (ca0 + ppe0) / ta0)
        aqi = (aq1 / aq0) if aq0 > 1e-6 else 1.0
    else:
        aqi = 1.0

    sgi = rev1 / rev0

    dep1, dep0 = cur.get("depreciation"), prv.get("depreciation")
    if dep1 and dep0 and ppe1 is not None and ppe0 is not None and (dep1 + ppe1) > 0 and (dep0 + ppe0) > 0:
        r1 = dep1 / (dep1 + ppe1)
        r0 = dep0 / (dep0 + ppe0)
        depi = (r0 / r1) if r1 > 1e-6 else 1.0
    else:
        depi = 1.0

    sga1, sga0 = cur.get("sga"), prv.get("sga")
    sgai = ((sga1 / rev1) / (sga0 / rev0)) if (sga1 and sga0 and sga0 > 0) else 1.0

    tl1, tl0 = cur.get("total_liabilities"), prv.get("total_liabilities")
    lvgi = ((tl1 / ta1) / (tl0 / ta0)) if (tl1 is not None and tl0 and tl0 > 0) else 1.0

    tata = (ni1 - cfo1) / ta1

    dsri = _clamp(dsri, 0.2, 4.0)
    gmi = _clamp(gmi, 0.2, 4.0)
    aqi = _clamp(aqi, 0.2, 4.0)
    sgi = _clamp(sgi, 0.2, 4.0)
    depi = _clamp(depi, 0.2, 4.0)
    sgai = _clamp(sgai, 0.2, 4.0)
    lvgi = _clamp(lvgi, 0.2, 4.0)
    tata = _clamp(tata, -0.5, 0.5)

    return (
        -4.84
        + 0.92 * dsri
        + 0.528 * gmi
        + 0.404 * aqi
        + 0.892 * sgi
        + 0.115 * depi
        - 0.172 * sgai
        + 4.679 * tata
        - 0.327 * lvgi
    )


def _compute_beneish_m(
    ann: dict[str, dict[str, float]],
    ltm_pair: tuple[dict[str, float], dict[str, float]] | None = None,
) -> float | None:
    """Beneish M-Score: prefiere LTM actual vs LTM previo (10-Q/10-K); respaldo a cierres anuales."""
    if ltm_pair is not None:
        val = _score_beneish_pair(ltm_pair[0], ltm_pair[1])
        if val is not None:
            return val
    ta_s, rev_s, ni_s, cfo_s = ann["total_assets"], ann["revenue"], ann["net_income"], ann["cfo"]
    common_dts = sorted(set(ta_s) & set(rev_s) & set(ni_s) & set(cfo_s))
    if len(common_dts) < 2:
        return None
    t1, t0 = common_dts[-1], common_dts[-2]
    keys = (
        "total_assets", "revenue", "net_income", "cfo", "receivables",
        "gross_profit", "current_assets", "ppe", "depreciation", "sga", "total_liabilities",
    )
    cur = {k: ann[k][t1] for k in keys if t1 in ann[k]}
    prv = {k: ann[k][t0] for k in keys if t0 in ann[k]}
    return _score_beneish_pair(cur, prv)


def _compute_fair_value(
    price: float | None,
    shares: float | None,
    fcf_ltm: float | None,
    fcf_3y_med: float | None,
    ebit_ltm: float | None,
    ebit_3y_med: float | None,
    ebitda_ltm: float | None,
    net_income_ltm: float | None,
    trailing_eps: float | None,
    forward_eps: float | None,
    cash: float,
    total_debt: float,
    rev_cagr: float | None,
    eps_growth: float | None,
    roic: float | None,
    gross_margin: float | None,
    beta: float | None,
    sector: str | None = None,
) -> tuple[float | None, dict[str, float | None]]:
    """
    Transparent 4-model Fair Value (per share), sector-aware and forward-earnings calibrated:
      1) 2-stage FCF DCF (5y growth + terminal growth, CAPM WACC)
      2) Sector/quality-adjusted EV/EBIT multiple
      3) Sector/quality-adjusted EV/EBITDA multiple (resilient to M&A intangible amortization)
      4) Normalized P/E multiple on LTM/Forward EPS blend
    Returns (composite_fair_value, model_breakdown_dict).
    """
    details: dict[str, float | None] = {
        "dcf": None,
        "ev_ebit": None,
        "ev_ebitda": None,
        "pe_norm": None,
    }
    if not shares or shares <= 0:
        return None, details

    max_g, max_ev_ebit, max_ev_ebitda, max_pe, is_commodity = _SECTOR_FV_CAPS.get(
        sector or "", (0.12, 19.0, 14.0, 21.0, False)
    )

    eps_ltm = (net_income_ltm / shares) if (net_income_ltm is not None and net_income_ltm > 0) else trailing_eps
    fwd_ratio = (
        (forward_eps / eps_ltm)
        if (eps_ltm is not None and eps_ltm > 0 and forward_eps is not None and forward_eps > 0)
        else None
    )
    pe_ltm = (price / eps_ltm) if (price and eps_ltm is not None and eps_ltm > 0) else None

    # Historical growth anchor, tempered by forward EPS trajectory and capped by sector economics
    if rev_cagr is not None and eps_growth is not None:
        g_hist = 0.65 * _clamp(rev_cagr, -0.05, 0.18) + 0.35 * _clamp(eps_growth, -0.05, 0.18)
    elif rev_cagr is not None:
        g_hist = _clamp(rev_cagr, -0.05, 0.18)
    elif eps_growth is not None:
        g_hist = _clamp(eps_growth, -0.05, 0.18)
    else:
        g_hist = 0.05

    if fwd_ratio is not None:
        fwd_g = _clamp(fwd_ratio - 1.0, -0.15, 0.25)
        if fwd_ratio < 0.98:
            g_proj = _clamp(min(g_hist, 0.50 * g_hist + 0.50 * fwd_g), 0.01, max_g)
        else:
            g_proj = _clamp(0.65 * g_hist + 0.35 * fwd_g, 0.02, max_g)
    else:
        g_proj = _clamp(g_hist, 0.02, max_g)

    # Structural margin quality bonus (excluded for commodity cyclicals like Oil & Gas)
    gm_adj = 0.0
    if gross_margin is not None and not is_commodity:
        if gross_margin >= 0.60:
            gm_adj = 2.5
        elif gross_margin >= 0.45:
            gm_adj = 1.0
        elif gross_margin < 0.32:
            gm_adj = -2.0

    b = beta if beta is not None else 1.0
    wacc = _clamp(0.043 + b * 0.048, 0.078, 0.115)
    g_term = 0.025 if is_commodity else 0.0275

    # Smooth peak-cycle LTM spikes (commodity sectors, low-margin cyclicals, or low-P/E cycle peaks like memory semis)
    is_cyclical = is_commodity or (gross_margin is not None and gross_margin < 0.40) or (pe_ltm is not None and pe_ltm < 12.0)
    fcf_base = fcf_ltm
    if is_cyclical and fcf_ltm is not None and fcf_ltm > 0 and fcf_3y_med is not None and fcf_3y_med > 0 and fcf_ltm > 1.4 * fcf_3y_med:
        fcf_base = 0.55 * fcf_ltm + 0.45 * fcf_3y_med
    ebit_base = ebit_ltm
    if is_cyclical and ebit_ltm is not None and ebit_ltm > 0 and ebit_3y_med is not None and ebit_3y_med > 0 and ebit_ltm > 1.4 * ebit_3y_med:
        ebit_base = 0.55 * ebit_ltm + 0.45 * ebit_3y_med
    ebitda_base = ebitda_ltm
    if is_cyclical and ebitda_base is not None and ebit_ltm is not None and ebit_base is not None and ebit_ltm > 0 and ebit_base < ebit_ltm:
        ebitda_base *= ebit_base / ebit_ltm

    # Bounded forward run-rate adjustment when forward EPS diverges sharply from trailing GAAP
    # (captures M&A amortization / AI inflection like AVGO, TER and forward rollovers like CF, GOOGL)
    fwd_scale = 1.0
    if fwd_ratio is not None:
        if fwd_ratio < 0.95:
            fwd_scale = _clamp(math.sqrt(fwd_ratio), 0.72, 1.0)
        elif fwd_ratio > 1.15 and not is_commodity and (pe_ltm is None or pe_ltm > 14.0):
            fwd_scale = _clamp(math.sqrt(fwd_ratio), 1.0, 1.95)
    if fcf_base is not None and fcf_base > 0:
        fcf_base *= fwd_scale
    if ebit_base is not None and ebit_base > 0:
        ebit_base *= fwd_scale
    if ebitda_base is not None and ebitda_base > 0:
        ebitda_base *= fwd_scale

    models: list[float] = []

    # 1. 2-stage FCF DCF
    if fcf_base is not None and fcf_base > 0:
        pv = 0.0
        fcf_yr = fcf_base
        for yr in range(1, 6):
            g_yr = g_proj if yr <= 3 else (g_proj + g_term) / 2.0
            fcf_yr *= 1.0 + g_yr
            pv += fcf_yr / ((1.0 + wacc) ** yr)
        tv = fcf_yr * (1.0 + g_term) / (wacc - g_term)
        pv_tv = tv / ((1.0 + wacc) ** 5)
        eq_val = pv + pv_tv + cash - total_debt
        if eq_val > 0:
            v = eq_val / shares
            details["dcf"] = round(v, 2)
            models.append(v)

    # 2. EV / EBIT normalized by sector, growth, ROIC, and Gross Margin
    if ebit_base is not None and ebit_base > 0:
        qual_bonus = 2.0 if (roic is not None and roic >= 0.20) else (0.5 if (roic is not None and roic >= 0.12) else 0.0)
        target_mult = _clamp(10.0 + 55.0 * max(0.0, g_proj) + qual_bonus + gm_adj, 7.0, max_ev_ebit)
        eq_val = ebit_base * target_mult + cash - total_debt
        if eq_val > 0:
            v = eq_val / shares
            details["ev_ebit"] = round(v, 2)
            models.append(v)

    # 3. EV / EBITDA normalized (immune to heavy M&A intangible amortization)
    if ebitda_base is not None and ebitda_base > 0:
        qual_bonus = 1.5 if (roic is not None and roic >= 0.20) else (0.5 if (roic is not None and roic >= 0.12) else 0.0)
        target_ebitda_mult = _clamp(7.5 + 42.0 * max(0.0, g_proj) + qual_bonus + 0.7 * gm_adj, 5.5, max_ev_ebitda)
        eq_val = ebitda_base * target_ebitda_mult + cash - total_debt
        if eq_val > 0:
            v = eq_val / shares
            details["ev_ebitda"] = round(v, 2)
            models.append(v)

    # 4. Earnings power (normalized P/E on LTM/Forward EPS blend)
    if eps_ltm is not None and eps_ltm > 0 and forward_eps is not None and forward_eps > 0:
        eps_base = (0.60 * eps_ltm + 0.40 * forward_eps) if is_cyclical else (0.40 * eps_ltm + 0.60 * forward_eps)
    else:
        eps_base = eps_ltm if (eps_ltm is not None and eps_ltm > 0) else (forward_eps if (forward_eps and forward_eps > 0) else None)
    if eps_base and eps_base > 0:
        qual_bonus = 2.0 if (roic is not None and roic >= 0.20) else 0.0
        target_pe = _clamp(11.5 + 60.0 * max(0.0, g_proj) + qual_bonus + gm_adj, 9.0, max_pe)
        v = eps_base * target_pe
        if v > 0:
            details["pe_norm"] = round(v, 2)
            models.append(v)

    if not models:
        return None, details

    fv = float(median(models))
    if price and price > 0 and (fv > price * 4.5 or fv < price * 0.05):
        return None, details
    return round(fv, 4), details


def _compute_analyst_label(price: float | None, target_mean: float | None) -> str | None:
    if not price or price <= 0 or not target_mean or target_mean <= 0:
        return None
    upside = (target_mean - price) / price
    if upside >= 0.50:
        return "Bargain"
    if upside >= 0.18:
        return "Undervalued"
    if upside <= -0.10:
        return "Overvalued"
    return "Fair"


def _compute_health_label(
    pio: float | None,
    alt: float | None,
    roic: float | None,
    gm: float | None,
    fcf_ni: float | None,
    debt_cap: float | None,
) -> str | None:
    """
    Modelo transparente propio de Overall Health Label (0-100):
      - Piotroski (35 pts)
      - Altman Z (25 pts)
      - Rentabilidad: ROIC + Gross Margin (20 pts)
      - Caja y Deuda: FCF/NI + Debt/Capital (20 pts)
    """
    pts = 0.0
    max_pts = 0.0
    if pio is not None:
        max_pts += 35.0
        pts += 35.0 * _clamp(pio / 9.0, 0.0, 1.0)
    if alt is not None:
        max_pts += 25.0
        if alt >= 3.0:
            pts += 25.0
        elif alt >= 1.81:
            pts += 15.0 * ((alt - 1.81) / (3.0 - 1.81)) + 8.0
        else:
            pts += 4.0 * _clamp(alt / 1.81, 0.0, 1.0)
    if roic is not None:
        max_pts += 12.0
        pts += 12.0 * _clamp(roic / 0.25, 0.0, 1.0)
    if gm is not None:
        max_pts += 8.0
        pts += 8.0 * _clamp(gm / 0.50, 0.0, 1.0)
    if fcf_ni is not None:
        max_pts += 10.0
        pts += 10.0 * _clamp(fcf_ni / 1.0, 0.0, 1.0)
    if debt_cap is not None:
        max_pts += 10.0
        pts += 10.0 * _clamp(1.0 - (debt_cap / 0.60), 0.0, 1.0)

    if max_pts < 40.0:
        return None
    norm = (pts / max_pts) * 100.0
    if norm >= 78.0:
        return "Great"
    if norm >= 60.0:
        return "Good"
    if norm >= 42.0:
        return "Fair"
    return "Weak"


def compute_company_metrics(
    ticker: str,
    edgar_annuals: dict[str, dict[str, float]],
    yf_data: dict[str, Any],
    fallback_name: str = "",
    fallback_full_ticker: str = "",
    edgar_ltm_pair: tuple[dict[str, float], dict[str, float]] | None = None,
    cik: str | None = None,
) -> dict[str, Any]:
    """Combina EDGAR + yfinance y produce la fila exacta con los 25 encabezados canónicos del motor AAI."""
    info = yf_data.get("info", {}) or {}
    inc_a = yf_data.get("income_annual", {}) or {}
    bal_a = yf_data.get("balance_annual", {}) or {}
    cf_a = yf_data.get("cashflow_annual", {}) or {}
    inc_q = yf_data.get("income_quarterly", {}) or {}
    bal_q = yf_data.get("balance_quarterly", {}) or {}
    cf_q = yf_data.get("cashflow_quarterly", {}) or {}

    # 1) Unificar series anuales (EDGAR primario por historial >= 5y; yfinance como complemento)
    ann: dict[str, dict[str, float]] = {
        "revenue": _merge_series(edgar_annuals.get("revenue", {}), _yf_annual_series(inc_a, ["Total Revenue", "Operating Revenue"])),
        "gross_profit": _merge_series(edgar_annuals.get("gross_profit", {}), _yf_annual_series(inc_a, ["Gross Profit"])),
        "ebit": _merge_series(edgar_annuals.get("ebit", {}), _yf_annual_series(inc_a, ["Operating Income", "EBIT"])),
        "pretax_income": _merge_series(edgar_annuals.get("pretax_income", {}), _yf_annual_series(inc_a, ["Pretax Income"])),
        "tax_expense": _merge_series(edgar_annuals.get("tax_expense", {}), _yf_annual_series(inc_a, ["Tax Provision"])),
        "net_income": _merge_series(edgar_annuals.get("net_income", {}), _yf_annual_series(inc_a, ["Net Income", "Net Income Common Stockholders"])),
        "cfo": _merge_series(edgar_annuals.get("cfo", {}), _yf_annual_series(cf_a, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"])),
        "capex": _merge_series(edgar_annuals.get("capex", {}), {k: abs(v) for k, v in _yf_annual_series(cf_a, ["Capital Expenditure"]).items()}),
        "fcf": _merge_series(edgar_annuals.get("fcf", {}), _yf_annual_series(cf_a, ["Free Cash Flow"])),
        "depreciation": _merge_series(edgar_annuals.get("depreciation", {}), _yf_annual_series(cf_a, ["Depreciation And Amortization", "Depreciation Amortization Depletion"])),
        "sga": _merge_series(edgar_annuals.get("sga", {}), _yf_annual_series(inc_a, ["Selling General And Administration"])),
        "buybacks": _merge_series(edgar_annuals.get("buybacks", {}), {k: abs(v) for k, v in _yf_annual_series(cf_a, ["Repurchase Of Capital Stock"]).items()}),
        "stock_issuance": _merge_series(edgar_annuals.get("stock_issuance", {}), _yf_annual_series(cf_a, ["Issuance Of Capital Stock"])),
        "eps_diluted": _merge_series(edgar_annuals.get("eps_diluted", {}), _yf_annual_series(inc_a, ["Diluted EPS"])),
        "shares_diluted": _merge_series(edgar_annuals.get("shares_diluted", {}), _yf_annual_series(inc_a, ["Diluted Average Shares", "Basic Average Shares"])),
        "total_assets": _merge_series(edgar_annuals.get("total_assets", {}), _yf_annual_series(bal_a, ["Total Assets"])),
        "current_assets": _merge_series(edgar_annuals.get("current_assets", {}), _yf_annual_series(bal_a, ["Current Assets"])),
        "current_liabilities": _merge_series(edgar_annuals.get("current_liabilities", {}), _yf_annual_series(bal_a, ["Current Liabilities"])),
        "total_liabilities": _merge_series(edgar_annuals.get("total_liabilities", {}), _yf_annual_series(bal_a, ["Total Liabilities Net Minority Interest"])),
        "stockholders_equity": _merge_series(edgar_annuals.get("stockholders_equity", {}), _yf_annual_series(bal_a, ["Stockholders Equity", "Common Stock Equity"])),
        "retained_earnings": _merge_series(edgar_annuals.get("retained_earnings", {}), _yf_annual_series(bal_a, ["Retained Earnings"])),
        "cash_and_st": _merge_series(edgar_annuals.get("cash_and_st", {}), _yf_annual_series(bal_a, ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"])),
        "receivables": _merge_series(edgar_annuals.get("receivables", {}), _yf_annual_series(bal_a, ["Accounts Receivable", "Receivables"])),
        "ppe": _merge_series(edgar_annuals.get("ppe", {}), _yf_annual_series(bal_a, ["Net PPE"])),
        "long_term_debt": _merge_series(edgar_annuals.get("long_term_debt", {}), _yf_annual_series(bal_a, ["Long Term Debt", "Long Term Debt And Capital Lease Obligation"])),
        "total_debt": _merge_series(edgar_annuals.get("total_debt", {}), _yf_annual_series(bal_a, ["Total Debt"])),
    }

    # 2) Valores de mercado y LTM (preferimos LTM trimestral de yfinance; respaldo al último cierre anual)
    name = info.get("longName") or info.get("shortName") or fallback_name or ticker
    exch = info.get("exchange", "")
    exch_map = {"NMS": "NasdaqGS", "NGM": "NasdaqGM", "NCM": "NasdaqCM", "NYQ": "NYSE", "ASE": "AMEX"}
    full_ticker = fallback_full_ticker or (f"{exch_map.get(exch, exch)}:{ticker}" if exch else ticker)

    price = info.get("currentPrice") or info.get("regularMarketPrice") or info.get("previousClose")
    mcap = info.get("marketCap")
    ev = info.get("enterpriseValue")
    beta = info.get("beta")
    pe = info.get("trailingPE")
    peg_fwd = info.get("trailingPegRatio") or info.get("pegRatio")
    shares = info.get("sharesOutstanding") or info.get("impliedSharesOutstanding")
    if not shares and mcap and price and price > 0:
        shares = mcap / price

    def _latest(series_name: str) -> float | None:
        s = ann[series_name]
        return s[sorted(s.keys())[-1]] if s else None

    rev_ltm = _yf_ltm_sum(inc_q, ["Total Revenue", "Operating Revenue"]) or info.get("totalRevenue") or _latest("revenue")
    gp_ltm = _yf_ltm_sum(inc_q, ["Gross Profit"]) or info.get("grossProfits") or _latest("gross_profit")
    ebit_ltm = _yf_ltm_sum(inc_q, ["Operating Income", "EBIT"]) or _latest("ebit")
    ni_ltm = _yf_ltm_sum(inc_q, ["Net Income", "Net Income Common Stockholders"]) or _latest("net_income")
    cfo_ltm = _yf_ltm_sum(cf_q, ["Operating Cash Flow", "Cash Flow From Continuing Operating Activities"]) or info.get("operatingCashflow") or _latest("cfo")
    capex_ltm = _yf_ltm_sum(cf_q, ["Capital Expenditure"])
    if cfo_ltm is not None and capex_ltm is not None:
        fcf_ltm = cfo_ltm - abs(capex_ltm)
    else:
        fcf_ltm = _yf_ltm_sum(cf_q, ["Free Cash Flow"]) or info.get("freeCashflow") or _latest("fcf")

    ta_q = _yf_latest_val(bal_q, ["Total Assets"]) or _latest("total_assets")
    ca_q = _yf_latest_val(bal_q, ["Current Assets"]) or _latest("current_assets")
    cl_q = _yf_latest_val(bal_q, ["Current Liabilities"]) or _latest("current_liabilities")
    tl_q = _yf_latest_val(bal_q, ["Total Liabilities Net Minority Interest"]) or _latest("total_liabilities")
    eq_q = _yf_latest_val(bal_q, ["Stockholders Equity", "Common Stock Equity"]) or _latest("stockholders_equity")
    re_q = _yf_latest_val(bal_q, ["Retained Earnings"]) or _latest("retained_earnings")
    cash_q = info.get("totalCash")
    if cash_q is None:
        cash_q = _yf_latest_val(bal_q, ["Cash Cash Equivalents And Short Term Investments", "Cash And Cash Equivalents"]) or _latest("cash_and_st") or 0.0
    debt_q = info.get("totalDebt")
    if debt_q is None:
        debt_q = _yf_latest_val(bal_q, ["Total Debt"]) or _latest("total_debt") or 0.0

    # Si EV falta, derivarlo: EV = Market Cap + Total Debt - Cash
    if ev is None and mcap is not None:
        ev = mcap + debt_q - cash_q

    # 3) ROIC anual y promedio 5y (NOPAT / Invested Capital)
    # Convención validada contra InvestingPro / S&P Capital IQ:
    # Invested Capital = Total Debt + Stockholders Equity (sin restar el 100% de la caja,
    # lo cual distorsionaba o anulaba el denominador en empresas ricas en efectivo como AAPL o YOU).
    ic_yf_ann = _yf_annual_series(bal_a, ["Invested Capital"])
    roic_by_yr: dict[str, float] = {}
    ebit_dts = sorted(ann["ebit"].keys())
    for i, dt in enumerate(ebit_dts):
        eb = ann["ebit"].get(dt)
        if eb is None:
            continue
        eq = ann["stockholders_equity"].get(dt)
        dt_debt = ann["total_debt"].get(dt, 0.0)
        ic_end = ic_yf_ann.get(dt) or ((eq + dt_debt) if eq is not None else None)
        if ic_end is None:
            continue
        if i > 0:
            prev_dt = ebit_dts[i - 1]
            p_eq = ann["stockholders_equity"].get(prev_dt)
            ic_beg = ic_yf_ann.get(prev_dt) or ((p_eq + ann["total_debt"].get(prev_dt, 0.0)) if p_eq is not None else None)
            ic = (ic_end + ic_beg) / 2.0 if ic_beg is not None else ic_end
        else:
            ic = ic_end
        if ic <= 0:
            continue
        ebt = ann["pretax_income"].get(dt)
        tax = ann["tax_expense"].get(dt)
        if ebt and ebt > 0 and tax is not None:
            tax_rate = _clamp(tax / ebt, 0.0, 0.40)
        else:
            tax_rate = 0.21
        roic_by_yr[dt] = (eb * (1.0 - tax_rate)) / ic

    # ROIC actual LTM (usando promedio de Invested Capital actual y hace 1 año si existe, convención Capital IQ)
    roic_ltm: float | None = None
    ic_q = _yf_latest_val(bal_q, ["Invested Capital"]) or _yf_latest_val(bal_a, ["Invested Capital"])
    if ic_q is None and eq_q is not None:
        ic_q = eq_q + debt_q
    ic_prev_q = None
    if edgar_ltm_pair is not None:
        prv_s = edgar_ltm_pair[1]
        if "stockholders_equity" in prv_s:
            ic_prev_q = prv_s["stockholders_equity"] + prv_s.get("total_debt", 0.0)
    ic_ltm_eff = ((ic_q + ic_prev_q) / 2.0) if (ic_q and ic_prev_q and ic_prev_q > 0) else ic_q
    if ebit_ltm is not None and ic_ltm_eff is not None and ic_ltm_eff > 0:
        ebt_ltm = _yf_ltm_sum(inc_q, ["Pretax Income"]) or _latest("pretax_income")
        tax_ltm = _yf_ltm_sum(inc_q, ["Tax Provision"]) or _latest("tax_expense")
        tax_r = _clamp(tax_ltm / ebt_ltm, 0.0, 0.40) if (ebt_ltm and ebt_ltm > 0 and tax_ltm is not None) else 0.21
        roic_ltm = (ebit_ltm * (1.0 - tax_r)) / ic_ltm_eff
    if roic_ltm is None and roic_by_yr:
        roic_ltm = roic_by_yr[sorted(roic_by_yr.keys())[-1]]

    last_5_roic = [roic_by_yr[d] for d in sorted(roic_by_yr.keys())[-5:]]
    roic_5y = (sum(last_5_roic) / len(last_5_roic)) if len(last_5_roic) >= 2 else roic_ltm

    # 4) ROE, Gross Margin, EV/EBIT, FCF Yield, FCF/NI, Debt/Capital, Buyback Yield
    roe = info.get("returnOnEquity")
    if roe is None and ni_ltm is not None and eq_q and eq_q > 0:
        roe = ni_ltm / eq_q

    gross_margin = info.get("grossMargins")
    if gross_margin is None and gp_ltm is not None and rev_ltm and rev_ltm > 0:
        gross_margin = gp_ltm / rev_ltm

    ev_ebit = _safe_div(ev, ebit_ltm)
    fcf_yield = _safe_div(fcf_ltm, mcap)
    fcf_ni = _safe_div(fcf_ltm, ni_ltm) if (ni_ltm is not None and ni_ltm > 0) else None

    # Nota: validado contra InvestingPro, Total Debt / Total Capital usa capitalización de mercado:
    # Total Debt / (Total Debt + Market Cap).
    debt_cap = _safe_div(debt_q, debt_q + mcap) if (mcap is not None and (debt_q + mcap) > 0) else None

    # Buyback Yield (recompras netas LTM / Market Cap; respaldo variación anual de acciones)
    bb_ltm = _yf_ltm_sum(cf_q, ["Repurchase Of Capital Stock"])
    iss_ltm = _yf_ltm_sum(cf_q, ["Issuance Of Capital Stock"])
    if bb_ltm is not None and mcap and mcap > 0:
        net_bb = abs(bb_ltm) - max(0.0, iss_ltm or 0.0)
        buyback_yield = net_bb / mcap
    else:
        bb_a = _latest("buybacks")
        iss_a = _latest("stock_issuance") or 0.0
        if bb_a is not None and mcap and mcap > 0:
            buyback_yield = (abs(bb_a) - max(0.0, iss_a)) / mcap
        else:
            sh_dts = sorted(ann["shares_diluted"].keys())
            if len(sh_dts) >= 2 and ann["shares_diluted"][sh_dts[-2]] > 0:
                buyback_yield = -(ann["shares_diluted"][sh_dts[-1]] - ann["shares_diluted"][sh_dts[-2]]) / ann["shares_diluted"][sh_dts[-2]]
            else:
                buyback_yield = 0.0

    # 5) Crecimiento a 5 años
    rev_cagr_5y = _compute_cagr(ann["revenue"], target_years=5)
    eps_growth_5y = _compute_avg_growth_5y(ann["eps_diluted"], ltm_val=info.get("trailingEps"))

    # 6) Scores académicos de salud financiera (LTM real desde 10-Q/10-K cuando disponible)
    piotroski = _compute_piotroski(ann, ltm_pair=edgar_ltm_pair)
    altman_z = _compute_altman_z(ta_q, ca_q, cl_q, re_q, ebit_ltm, mcap, tl_q, rev_ltm)
    beneish_m = _compute_beneish_m(ann, ltm_pair=edgar_ltm_pair)

    # 7) Modelos propios transparentes para las columnas propietarias de InvestingPro
    fcf_hist = [v for _, v in sorted(ann["fcf"].items())[-3:] if v is not None and v > 0]
    ebit_hist = [v for _, v in sorted(ann["ebit"].items())[-3:] if v is not None and v > 0]
    fcf_3y_med = float(median(fcf_hist)) if len(fcf_hist) >= 2 else None
    ebit_3y_med = float(median(ebit_hist)) if len(ebit_hist) >= 2 else None

    fair_value, fv_breakdown = _compute_fair_value(
        price=price,
        shares=shares,
        fcf_ltm=fcf_ltm,
        fcf_3y_med=fcf_3y_med,
        ebit_ltm=ebit_ltm,
        ebit_3y_med=ebit_3y_med,
        ebitda_ltm=info.get("ebitda"),
        net_income_ltm=ni_ltm,
        trailing_eps=info.get("trailingEps"),
        forward_eps=info.get("forwardEps"),
        cash=cash_q,
        total_debt=debt_q,
        rev_cagr=rev_cagr_5y,
        eps_growth=eps_growth_5y,
        roic=roic_ltm,
        gross_margin=gross_margin,
        beta=beta,
        sector=info.get("sector"),
    )
    fv_vals = [v for v in fv_breakdown.values() if v is not None and v > 0]
    fv_spread = round(max(fv_vals) / min(fv_vals), 2) if len(fv_vals) >= 2 else None
    analyst_label = _compute_analyst_label(price, info.get("targetMeanPrice"))
    health_label = _compute_health_label(piotroski, altman_z, roic_ltm, gross_margin, fcf_ni, debt_cap)

    return {
        "Name": name,
        "Full Ticker": full_ticker,
        "Ticker": ticker.strip().upper(),
        "Price, Current": price,
        "Altman Z-Score": altman_z,
        "Beneish M-Score": beneish_m,
        "Beta (5 Year)": beta,
        "Total Debt / Total Capital": debt_cap,
        "Revenue CAGR (5y)": rev_cagr_5y,
        "Gross Profit Margin": gross_margin,
        "Piotroski Score": piotroski,
        "Return on Invested Capital": roic_ltm,
        "Buyback Yield": buyback_yield,
        "Free Cash Flow Yield": fcf_yield,
        "Market Cap (Adjusted)": mcap,
        "P/E Ratio": pe,
        "Fair Value": fair_value,
        "Fair Value Label (Analyst Targets)": analyst_label,
        "Overall Health Label": health_label,
        "EV / EBIT": ev_ebit,
        "Avg Return on Invested Capital (5y)": roic_5y,
        "Return on Equity": roe,
        "Avg EPS Growth (5y)": eps_growth_5y,
        "FCF / Net Income": fcf_ni,
        "PEG Ratio Fwd": peg_fwd,
        "_fv_breakdown": fv_breakdown,
        "_fv_spread": fv_spread,
        "_analyst_target": info.get("targetMeanPrice"),
        "_cik": cik,
        "_sector": info.get("sector"),
        "_industry": info.get("industry"),
        "_summary": info.get("longBusinessSummary"),
    }
