# -*- coding: utf-8 -*-
"""
Official SEC EDGAR client (company_tickers.json + XBRL companyfacts)
with local disk caching and polite thread-safe rate limiting (<= 7 req/s).
"""
import json
import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import requests

SEC_TICKERS_URL = "https://www.sec.gov/files/company_tickers.json"
SEC_FACTS_URL = "https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json"

DEFAULT_UA = os.environ.get(
    "SEC_USER_AGENT",
    "stocklens/1.0 (contact: research@stocklens.local)",
)


class SECEdgarClient:
    def __init__(
        self,
        cache_dir: str | Path = "cache/sec_edgar",
        user_agent: str = DEFAULT_UA,
        cache_ttl_days: int = 7,
        min_interval: float = 0.14,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_ttl = timedelta(days=cache_ttl_days)
        self.min_interval = min_interval
        self._last_req = 0.0
        self._lock = threading.Lock()
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": user_agent,
                "Accept-Encoding": "gzip, deflate",
            }
        )
        self._ticker_to_cik: dict[str, tuple[str, str]] | None = None

    def _throttle(self):
        with self._lock:
            elapsed = time.monotonic() - self._last_req
            if elapsed < self.min_interval:
                time.sleep(self.min_interval - elapsed)
            self._last_req = time.monotonic()

    def _is_fresh(self, path: Path) -> bool:
        if not path.exists():
            return False
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
        return (datetime.now() - mtime) < self.cache_ttl

    def load_ticker_map(self, force_refresh: bool = False) -> dict[str, tuple[str, str]]:
        """Devuelve dict {TICKER_UPPER: (cik_10digits, title)}."""
        if self._ticker_to_cik is not None and not force_refresh:
            return self._ticker_to_cik
        cache_file = self.cache_dir / "company_tickers.json"
        if not force_refresh and self._is_fresh(cache_file):
            data = json.loads(cache_file.read_text(encoding="utf-8"))
        else:
            self._throttle()
            resp = self.session.get(SEC_TICKERS_URL, timeout=30)
            resp.raise_for_status()
            data = resp.json()
            cache_file.write_text(json.dumps(data), encoding="utf-8")
        mapping: dict[str, tuple[str, str]] = {}
        for item in data.values():
            tk = str(item.get("ticker", "")).strip().upper()
            cik = str(item.get("cik_str", "")).zfill(10)
            title = str(item.get("title", "")).strip()
            if tk:
                mapping[tk] = (cik, title)
                # También indexar variante con punto/guion (BRK-B <-> BRK.B)
                if "-" in tk:
                    mapping.setdefault(tk.replace("-", "."), (cik, title))
                if "." in tk:
                    mapping.setdefault(tk.replace(".", "-"), (cik, title))
        self._ticker_to_cik = mapping
        return mapping

    def get_cik(self, ticker: str) -> tuple[str, str] | None:
        tmap = self.load_ticker_map()
        tk = ticker.strip().upper()
        return tmap.get(tk) or tmap.get(tk.replace(".", "-")) or tmap.get(tk.replace("-", "."))

    def get_company_facts(self, ticker: str, force_refresh: bool = False) -> dict[str, Any] | None:
        hit = self.get_cik(ticker)
        if not hit:
            return None
        cik, _ = hit
        cache_file = self.cache_dir / f"CIK{cik}.json"
        if not force_refresh and self._is_fresh(cache_file):
            try:
                return json.loads(cache_file.read_text(encoding="utf-8"))
            except Exception:
                pass
        self._throttle()
        resp = self.session.get(SEC_FACTS_URL.format(cik=cik), timeout=30)
        if resp.status_code == 404:
            return None
        resp.raise_for_status()
        data = resp.json()
        cache_file.write_text(json.dumps(data), encoding="utf-8")
        return data


# ───────────────────────── EXTRACCIÓN DE SERIES ANUALES (10-K / 20-F) ─────────────────────────

DURATION_TAGS: dict[str, list[str]] = {
    "revenue": [
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "Revenues",
        "SalesRevenueGoodsNet",
        "SalesRevenueServicesNet",
        "OilAndGasSalesRevenue",
        "Revenue",
    ],
    "gross_profit": [
        "GrossProfit",
    ],
    "cost_of_revenue": [
        "CostOfGoodsAndServicesSold",
        "CostOfRevenue",
        "CostOfGoodsSold",
        "CostOfSales",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
    ],
    "ebit": [
        "OperatingIncomeLoss",
        "ProfitLossFromOperatingActivities",
    ],
    "pretax_income": [
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesDomestic",
        "ProfitLossBeforeTax",
    ],
    "tax_expense": [
        "IncomeTaxExpenseBenefit",
        "IncomeTaxExpenseContinuingOperations",
    ],
    "net_income": [
        "NetIncomeLoss",
        "ProfitLoss",
        "ProfitLossAttributableToOwnersOfParent",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
    ],
    "cfo": [
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
        "CashFlowsFromUsedInOperatingActivities",
    ],
    "capex": [
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsToAcquireOilAndGasPropertyAndEquipment",
        "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
        "CapitalExpendituresIncurredButNotYetPaid",
    ],
    "depreciation": [
        "DepreciationDepletionAndAmortization",
        "DepreciationAndAmortization",
        "Depreciation",
    ],
    "sga": [
        "SellingGeneralAndAdministrativeExpense",
        "GeneralAndAdministrativeExpense",
    ],
    "buybacks": [
        "PaymentsForRepurchaseOfCommonStock",
        "PaymentsForRepurchaseOfEquity",
    ],
    "stock_issuance": [
        "ProceedsFromIssuanceOfCommonStock",
        "ProceedsFromStockOptionsExercised",
    ],
    "eps_diluted": [
        "EarningsPerShareDiluted",
        "DilutedEarningsLossPerShare",
    ],
    "shares_diluted": [
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfSharesOutstandingBasic",
    ],
}

INSTANT_TAGS: dict[str, list[str]] = {
    "total_assets": ["Assets"],
    "current_assets": ["AssetsCurrent", "CurrentAssets"],
    "current_liabilities": ["LiabilitiesCurrent", "CurrentLiabilities"],
    "total_liabilities": ["Liabilities"],
    "stockholders_equity": [
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "Equity",
        "EquityAttributableToOwnersOfParent",
    ],
    "retained_earnings": ["RetainedEarningsAccumulatedDeficit"],
    "cash": [
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "Cash",
    ],
    "short_term_investments": [
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ],
    "receivables": [
        "AccountsReceivableNetCurrent",
        "ReceivablesNetCurrent",
        "AccountsReceivableNet",
    ],
    "ppe": [
        "PropertyPlantAndEquipmentNet",
    ],
    "long_term_debt": [
        "LongTermDebtNoncurrent",
        "LongTermDebtAndCapitalLeaseObligations",
        "LongTermDebt",
    ],
    "short_term_debt": [
        "LongTermDebtCurrent",
        "ShortTermBorrowings",
        "DebtCurrent",
        "CommercialPaper",
    ],
    "lease_liab_noncurrent": [
        "OperatingLeaseLiabilityNoncurrent",
    ],
    "lease_liab_current": [
        "OperatingLeaseLiabilityCurrent",
    ],
}

ANNUAL_FORMS = {"10-K", "10-K/A", "20-F", "20-F/A", "40-F"}
QUARTERLY_FORMS = {"10-Q", "10-Q/A"}


def _days_between(start: str | None, end: str | None) -> int | None:
    if not start or not end:
        return None
    try:
        d0 = datetime.strptime(start, "%Y-%m-%d")
        d1 = datetime.strptime(end, "%Y-%m-%d")
        return (d1 - d0).days
    except ValueError:
        return None


def _pick_units(concept_obj: dict[str, Any], preferred: tuple[str, ...]) -> list[dict[str, Any]]:
    units = concept_obj.get("units", {})
    for u in preferred:
        if u in units:
            return units[u]
    # Fallback: cualquier unidad en USD o shares
    for k, vals in units.items():
        if any(p.lower() in k.lower() for p in preferred):
            return vals
    return []


def _extract_annual_series(
    facts: dict[str, Any],
    tags: list[str],
    is_instant: bool,
    preferred_units: tuple[str, ...],
) -> dict[str, float]:
    """
    Devuelve {end_date_YYYY_MM_DD: value} combinando tags en orden de prioridad.
    Para una misma fecha de cierre fiscal, gana el tag de mayor prioridad y el filing más reciente.
    """
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    ifrs = facts.get("facts", {}).get("ifrs-full", {})
    result: dict[str, tuple[int, str, float]] = {}  # end_date -> (tag_prio, filed, val)

    for prio, tag in enumerate(tags):
        concept = us_gaap.get(tag) or ifrs.get(tag)
        if not concept:
            continue
        entries = _pick_units(concept, preferred_units)
        for e in entries:
            form = e.get("form", "")
            if form not in ANNUAL_FORMS:
                continue
            val = e.get("val")
            end = e.get("end")
            filed = e.get("filed", "")
            if val is None or not end:
                continue
            if not is_instant:
                days = _days_between(e.get("start"), end)
                # Solo períodos anuales completos (~330-390 días)
                if days is None or days < 300 or days > 410:
                    continue
            # Agrupar fechas cercanas dentro del mismo año fiscal por fecha exacta de cierre
            prev = result.get(end)
            if prev is None:
                result[end] = (prio, filed, float(val))
            else:
                prev_prio, prev_filed, _ = prev
                # Si es mismo tag, preferir filing más reciente (corrige restatements)
                if prio == prev_prio and filed >= prev_filed:
                    result[end] = (prio, filed, float(val))
                # Si es tag de mayor prioridad (prio < prev_prio), ya fue procesado antes

    # Consolidar por año fiscal (evitar duplicados si un mismo FY aparece con fechas a +/- 7 días)
    by_year: dict[int, tuple[str, int, float]] = {}
    for end, (prio, _filed, val) in sorted(result.items()):
        yr = int(end[:4])
        # Si termina en enero/febrero (ej. retail FY ending Jan 2026), sigue distinguiéndose por año calendario del cierre
        prev = by_year.get(yr)
        if prev is None or prio < prev[1] or (prio == prev[1] and end > prev[0]):
            by_year[yr] = (end, prio, val)

    return {end: val for end, _prio, val in sorted(by_year.values(), key=lambda x: x[0])}


def _extract_split_adjusted_series(
    facts: dict[str, Any],
    tags: list[str],
    preferred_units: tuple[str, ...],
) -> dict[str, float]:
    """
    Extrae series per-share / shares (EPS diluido, acciones diluidas) encadenando
    los 10-K/20-F desde el más reciente hacia atrás para ajustar automáticamente
    cualquier stock split (ej. 6-for-1 de DECK o 10-for-1 de NFLX).
    """
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    ifrs = facts.get("facts", {}).get("ifrs-full", {})

    for tag in tags:
        concept = us_gaap.get(tag) or ifrs.get(tag)
        if not concept:
            continue
        entries = _pick_units(concept, preferred_units)
        filings: dict[str, dict[str, Any]] = {}
        for e in entries:
            if e.get("form") not in ANNUAL_FORMS:
                continue
            days = _days_between(e.get("start"), e.get("end"))
            if days is None or days < 300 or days > 410:
                continue
            val = e.get("val")
            end = e.get("end")
            accn = e.get("accn")
            filed = e.get("filed", "")
            if val is None or not end or not accn:
                continue
            filings.setdefault(accn, {"filed": filed, "pts": {}})["pts"][int(end[:4])] = (end, float(val))
        if not filings:
            continue

        ordered = sorted(filings.values(), key=lambda x: x["filed"], reverse=True)
        adj: dict[int, tuple[str, float]] = {}
        for f in ordered:
            pts = f["pts"]
            ratios = []
            for yr, (_end, val) in pts.items():
                if yr in adj and abs(val) > 0.05 and abs(adj[yr][1]) > 0.05:
                    r = adj[yr][1] / val
                    if 0.02 < r < 50.0:
                        ratios.append(r)
            factor = 1.0
            if ratios:
                med_r = sorted(ratios)[len(ratios) // 2]
                if abs(med_r - 1.0) > 0.15:
                    factor = med_r
            for yr, (end, val) in pts.items():
                if yr not in adj:
                    adj[yr] = (end, val * factor)
        if adj:
            return {end: val for end, val in sorted(adj.values(), key=lambda x: x[0])}
    return {}


def extract_edgar_annuals(facts: dict[str, Any] | None) -> dict[str, dict[str, float]]:
    """Extrae todas las series anuales relevantes desde companyfacts XBRL."""
    if not facts:
        return {}
    series: dict[str, dict[str, float]] = {}
    for name, tags in DURATION_TAGS.items():
        if name == "eps_diluted":
            series[name] = _extract_split_adjusted_series(facts, tags, ("USD/shares", "USD / shares", "shares"))
        elif name == "shares_diluted":
            series[name] = _extract_split_adjusted_series(facts, tags, ("shares",))
        else:
            series[name] = _extract_annual_series(facts, tags, is_instant=False, preferred_units=("USD",))

    for name, tags in INSTANT_TAGS.items():
        series[name] = _extract_annual_series(facts, tags, is_instant=True, preferred_units=("USD",))

    # Derivar gross_profit = revenue - cost_of_revenue donde falte
    gp = dict(series["gross_profit"])
    for dt, rev in series["revenue"].items():
        if dt not in gp and dt in series["cost_of_revenue"]:
            gp[dt] = rev - series["cost_of_revenue"][dt]
    series["gross_profit"] = gp

    # Derivar total_liabilities = total_assets - stockholders_equity donde falte
    tl = dict(series["total_liabilities"])
    for dt, ta in series["total_assets"].items():
        if dt not in tl and dt in series["stockholders_equity"]:
            tl[dt] = ta - series["stockholders_equity"][dt]
    series["total_liabilities"] = tl

    # Derivar cash_and_st = cash + short_term_investments
    cst: dict[str, float] = {}
    all_cash_dts = set(series["cash"]) | set(series["short_term_investments"])
    for dt in sorted(all_cash_dts):
        cst[dt] = series["cash"].get(dt, 0.0) + series["short_term_investments"].get(dt, 0.0)
    series["cash_and_st"] = cst

    # Derivar total_debt = long_term_debt + short_term_debt + leases (si existen)
    tdebt: dict[str, float] = {}
    all_debt_dts = (
        set(series["long_term_debt"])
        | set(series["short_term_debt"])
        | set(series["total_assets"])
    )
    for dt in sorted(all_debt_dts):
        ltd = series["long_term_debt"].get(dt)
        std = series["short_term_debt"].get(dt)
        if ltd is not None or std is not None:
            tdebt[dt] = (ltd or 0.0) + (std or 0.0)
    series["total_debt"] = tdebt

    # Derivar FCF = cfo - abs(capex)
    fcf: dict[str, float] = {}
    for dt, cfo_v in series["cfo"].items():
        capex_v = series["capex"].get(dt, 0.0)
        fcf[dt] = cfo_v - abs(capex_v)
    series["fcf"] = fcf

    return series


# ───────────────────────── EXTRACCIÓN LTM ACTUAL vs LTM PREVIO (10-Q + 10-K) ─────────────────────────

ALL_PERIODIC_FORMS = ANNUAL_FORMS | QUARTERLY_FORMS


def _closest_date(dates: Any, target_str: str, max_days: int = 20) -> str | None:
    td = datetime.strptime(target_str, "%Y-%m-%d")
    best = None
    best_diff = 999
    for d in dates:
        diff = abs((datetime.strptime(d, "%Y-%m-%d") - td).days)
        if diff <= max_days and diff < best_diff:
            best_diff = diff
            best = d
    return best


def _all_duration_entries(
    facts: dict[str, Any],
    tags: list[str],
    preferred_units: tuple[str, ...] = ("USD",),
) -> list[tuple[str, str, int, str, float]]:
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    ifrs = facts.get("facts", {}).get("ifrs-full", {})
    best: dict[tuple[str, str], tuple[int, str, float, int, str]] = {}
    for prio, tag in enumerate(tags):
        concept = us_gaap.get(tag) or ifrs.get(tag)
        if not concept:
            continue
        for e in _pick_units(concept, preferred_units):
            form = e.get("form", "")
            if form not in ALL_PERIODIC_FORMS:
                continue
            s, en, val, filed = e.get("start"), e.get("end"), e.get("val"), e.get("filed", "")
            days = _days_between(s, en)
            if not s or not en or val is None or days is None:
                continue
            key = (s, en)
            prev = best.get(key)
            if prev is None or (prio == prev[0] and filed >= prev[1]):
                best[key] = (prio, filed, float(val), days, form)
    return [(s, en, v[3], v[4], v[2]) for (s, en), v in best.items()]


def _all_instant_map(facts: dict[str, Any], tags: list[str]) -> dict[str, float]:
    us_gaap = facts.get("facts", {}).get("us-gaap", {})
    ifrs = facts.get("facts", {}).get("ifrs-full", {})
    best: dict[str, tuple[int, str, float]] = {}
    for prio, tag in enumerate(tags):
        concept = us_gaap.get(tag) or ifrs.get(tag)
        if not concept:
            continue
        for e in _pick_units(concept, ("USD",)):
            form = e.get("form", "")
            if form not in ALL_PERIODIC_FORMS:
                continue
            en, val, filed = e.get("end"), e.get("val"), e.get("filed", "")
            if not en or val is None:
                continue
            prev = best.get(en)
            if prev is None or (prio == prev[0] and filed >= prev[1]):
                best[en] = (prio, filed, float(val))
    return {en: v[2] for en, v in best.items()}


def _ltm_flow_at(entries: list[tuple[str, str, int, str, float]], ref_end: str) -> float | None:
    """
    Calcula el flujo acumulado de 12 meses (LTM) terminado en ref_end:
      - Si hay período anual directo (~300-410 días) terminando en ref_end, lo usa.
      - Si es cierre trimestral (Q1/Q2/Q3), calcula YTD_actual + FY_anterior - YTD_año_anterior.
    """
    by_end: dict[str, list[tuple[str, int, str, float]]] = {}
    for s, en, days, form, val in entries:
        by_end.setdefault(en, []).append((s, days, form, val))
    d_cur = _closest_date(by_end.keys(), ref_end, max_days=15)
    if not d_cur:
        return None
    for _s, days, _form, val in by_end[d_cur]:
        if 300 <= days <= 410:
            return val
    ytds = [(s, days, val) for s, days, _form, val in by_end[d_cur] if 60 <= days <= 300]
    if not ytds:
        return None
    ytds.sort(key=lambda x: x[1], reverse=True)
    s_cur, days_cur, val_ytd_cur = ytds[0]
    s_dt = datetime.strptime(s_cur, "%Y-%m-%d")

    fy_val = None
    for _s, en, days, _form, val in entries:
        if 300 <= days <= 410:
            diff = (s_dt - datetime.strptime(en, "%Y-%m-%d")).days
            if -5 <= diff <= 15:
                fy_val = val
                break
    if fy_val is None:
        return None

    prev_target = datetime.fromordinal(datetime.strptime(d_cur, "%Y-%m-%d").toordinal() - 365).strftime("%Y-%m-%d")
    d_prev = _closest_date(by_end.keys(), prev_target, max_days=18)
    if not d_prev:
        return None
    for _s, days, _form, val in by_end[d_prev]:
        if abs(days - days_cur) <= 18:
            return val_ytd_cur + fy_val - val
    return None


def _quarter_shares_at(entries: list[tuple[str, str, int, str, float]], ref_end: str) -> float | None:
    """Devuelve las acciones diluidas del período más corto (3m o anual) terminando cerca de ref_end."""
    ref_dt = datetime.strptime(ref_end, "%Y-%m-%d")
    cands = [
        (days, val)
        for _s, en, days, _form, val in entries
        if abs((datetime.strptime(en, "%Y-%m-%d") - ref_dt).days) <= 15
    ]
    if not cands:
        return None
    cands.sort(key=lambda x: x[0])
    return cands[0][1]


def extract_edgar_ltm_pair(facts: dict[str, Any] | None) -> tuple[dict[str, float], dict[str, float]] | None:
    """
    Extrae (ltm_actual, ltm_previo_1y) desde los 10-Q/10-K más recientes en SEC EDGAR
    para calcular Piotroski F-Score y Beneish M-Score sobre base LTM real.
    """
    if not facts:
        return None
    ta_map = _all_instant_map(facts, INSTANT_TAGS["total_assets"])
    if not ta_map:
        return None
    d1 = max(ta_map.keys())
    d0_target = datetime.fromordinal(datetime.strptime(d1, "%Y-%m-%d").toordinal() - 365).strftime("%Y-%m-%d")
    d0 = _closest_date(ta_map.keys(), d0_target, max_days=18)
    if not d0:
        return None

    cur: dict[str, float] = {"total_assets": ta_map[d1]}
    prv: dict[str, float] = {"total_assets": ta_map[d0]}

    # Instant balance sheet snapshots en d1 y d0
    for key in (
        "current_assets",
        "current_liabilities",
        "total_liabilities",
        "stockholders_equity",
        "retained_earnings",
        "long_term_debt",
        "short_term_debt",
        "receivables",
        "ppe",
        "cash",
        "short_term_investments",
    ):
        mp = _all_instant_map(facts, INSTANT_TAGS[key])
        k1 = _closest_date(mp.keys(), d1, max_days=15)
        k0 = _closest_date(mp.keys(), d0, max_days=18)
        if k1:
            cur[key] = mp[k1]
        if k0:
            prv[key] = mp[k0]

    for snap in (cur, prv):
        if "total_liabilities" not in snap and "stockholders_equity" in snap:
            snap["total_liabilities"] = snap["total_assets"] - snap["stockholders_equity"]
        if "long_term_debt" in snap or "short_term_debt" in snap:
            snap["total_debt"] = snap.get("long_term_debt", 0.0) + snap.get("short_term_debt", 0.0)

    # Flujos LTM en d1 y d0
    for key in ("revenue", "gross_profit", "cost_of_revenue", "ebit", "net_income", "cfo", "depreciation", "sga"):
        ents = _all_duration_entries(facts, DURATION_TAGS[key], ("USD",))
        v1 = _ltm_flow_at(ents, d1)
        v0 = _ltm_flow_at(ents, d0)
        if v1 is not None:
            cur[key] = v1
        if v0 is not None:
            prv[key] = v0

    for snap in (cur, prv):
        if "gross_profit" not in snap and "revenue" in snap and "cost_of_revenue" in snap:
            snap["gross_profit"] = snap["revenue"] - snap["cost_of_revenue"]

    sh_ents = _all_duration_entries(facts, DURATION_TAGS["shares_diluted"], ("shares",))
    sh1 = _quarter_shares_at(sh_ents, d1)
    sh0 = _quarter_shares_at(sh_ents, d0)
    if sh1 is not None:
        cur["shares_diluted"] = sh1
    if sh0 is not None:
        prv["shares_diluted"] = sh0

    req = ("total_assets", "revenue", "net_income", "cfo")
    if all(k in cur and k in prv for k in req):
        return cur, prv
    return None
