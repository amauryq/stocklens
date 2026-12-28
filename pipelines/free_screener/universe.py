# -*- coding: utf-8 -*-
"""
Autonomous US equity universe discovery (no InvestingPro export required)
using Yahoo Finance's free cloud screener (yf.screen / EquityQuery) and
pre-applying the canonical AAI sector exclusion list (Financials & Utilities,
while preserving payment platforms).
"""
from pathlib import Path
from typing import Any

import yfinance as yf

REPO_ROOT = Path(__file__).resolve().parents[2]
EXCL_CSV = REPO_ROOT / ".agents" / "skills" / "aai-screening-acciones" / "references" / "sectores_excluidos.csv"

US_PRIMARY_EXCHANGES = ["NMS", "NGM", "NCM", "NYQ", "ASE"]
EXCH_LABEL = {"NMS": "NasdaqGS", "NGM": "NasdaqGM", "NCM": "NasdaqCM", "NYQ": "NYSE", "ASE": "AMEX"}


def load_excluded_tickers(csv_path: Path = EXCL_CSV) -> set[str]:
    excl: set[str] = set()
    if not csv_path.exists():
        return excl
    for line in csv_path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or line.startswith("ticker,"):
            continue
        tk = line.split(",")[0].strip().upper()
        if tk:
            excl.add(tk)
    return excl


def discover_us_candidates(
    min_market_cap: float = 2_000_000_000,
    min_roe: float = 14.5,
    min_rotc: float = 15.0,
) -> tuple[list[tuple[str, str, str]], dict[str, Any]]:
    """
    Pre-filters primary US exchanges in ~1-2 seconds via yf.screen.
    Returns (list of (ticker, name, full_ticker), stats).
    """
    q = yf.EquityQuery(
        "and",
        [
            yf.EquityQuery("eq", ["region", "us"]),
            yf.EquityQuery("is-in", ["exchange", *US_PRIMARY_EXCHANGES]),
            yf.EquityQuery("gte", ["intradaymarketcap", min_market_cap]),
            yf.EquityQuery("gte", ["returnonequity.lasttwelvemonths", min_roe]),
            yf.EquityQuery("gte", ["returnontotalcapital.lasttwelvemonths", min_rotc]),
        ],
    )

    all_quotes: list[dict[str, Any]] = []
    offset = 0
    total = 0
    while True:
        res = yf.screen(q, size=250, offset=offset, sortField="intradaymarketcap", sortAsc=False)
        quotes = res.get("quotes", []) or []
        total = int(res.get("total", len(all_quotes) + len(quotes)))
        all_quotes.extend(quotes)
        offset += len(quotes)
        if not quotes or offset >= total:
            break

    excl = load_excluded_tickers()
    candidates: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    excluded_sector = 0

    for item in all_quotes:
        sym = str(item.get("symbol") or "").strip().upper()
        if not sym or sym in seen:
            continue
        seen.add(sym)
        if sym in excl or sym.replace("-", ".") in excl:
            excluded_sector += 1
            continue
        name = str(item.get("longName") or item.get("shortName") or sym).strip()
        exch = str(item.get("exchange") or "").strip()
        full_tk = f"{EXCH_LABEL.get(exch, exch)}:{sym}" if exch else sym
        candidates.append((sym, name, full_tk))

    stats = {
        "cloud_total": total,
        "cloud_fetched": len(all_quotes),
        "excluded_sector": excluded_sector,
        "candidates": len(candidates),
        "min_market_cap": min_market_cap,
        "min_roe": min_roe,
        "min_rotc": min_rotc,
    }
    return candidates, stats
