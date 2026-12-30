# -*- coding: utf-8 -*-
"""
Market data layer powered by yfinance (prices, Market Cap, EV, Beta, analyst consensus,
and recent quarterly/annual statements for LTM enrichment) with local disk caching.
"""
import json
import math
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pandas as pd
import yfinance as yf


def _clean_val(v: Any) -> Any:
    if v is None:
        return None
    if isinstance(v, float) and (math.isnan(v) or math.isinf(v)):
        return None
    if isinstance(v, (int, float, str, bool)):
        return v
    try:
        f = float(v)
        return None if (math.isnan(f) or math.isinf(f)) else f
    except Exception:
        return str(v)


def _df_to_dict(df: pd.DataFrame | None) -> dict[str, dict[str, float]]:
    """Convierte un DataFrame financiero de yfinance (filas=métricas, cols=fechas) a dict JSON-serializable."""
    if df is None or df.empty:
        return {}
    out: dict[str, dict[str, float]] = {}
    for col in df.columns:
        dt = col.strftime("%Y-%m-%d") if hasattr(col, "strftime") else str(col)[:10]
        col_dict: dict[str, float] = {}
        for idx, val in df[col].items():
            cv = _clean_val(val)
            if isinstance(cv, (int, float)):
                col_dict[str(idx)] = float(cv)
        if col_dict:
            out[dt] = col_dict
    return out


class MarketDataClient:
    def __init__(
        self,
        cache_dir: str | Path = "cache/yfinance",
        cache_ttl_hours: int = 12,
        min_interval: float = 0.2,
    ):
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.cache_ttl = timedelta(hours=cache_ttl_hours)
        self.min_interval = min_interval
        self._last_req = 0.0
        self._lock = threading.Lock()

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

    def fetch_ticker(self, ticker: str, force_refresh: bool = False) -> dict[str, Any]:
        tk_clean = ticker.strip().upper()
        yf_symbol = tk_clean.replace(".", "-")
        cache_file = self.cache_dir / f"{tk_clean.replace('/', '_')}.json"
        if not force_refresh and self._is_fresh(cache_file):
            try:
                return json.loads(cache_file.read_text(encoding="utf-8"))
            except Exception:
                pass

        self._throttle()
        t = yf.Ticker(yf_symbol)
        info_raw: dict[str, Any] = {}
        try:
            info_raw = t.info or {}
        except Exception:
            info_raw = {}

        keep_keys = [
            "shortName",
            "longName",
            "exchange",
            "currency",
            "quoteType",
            "sector",
            "industry",
            "longBusinessSummary",
            "currentPrice",
            "regularMarketPrice",
            "previousClose",
            "marketCap",
            "enterpriseValue",
            "sharesOutstanding",
            "impliedSharesOutstanding",
            "trailingPE",
            "forwardPE",
            "trailingPegRatio",
            "pegRatio",
            "beta",
            "trailingEps",
            "forwardEps",
            "targetMeanPrice",
            "targetMedianPrice",
            "targetHighPrice",
            "targetLowPrice",
            "numberOfAnalystOpinions",
            "recommendationKey",
            "returnOnEquity",
            "returnOnAssets",
            "grossMargins",
            "operatingMargins",
            "profitMargins",
            "totalRevenue",
            "grossProfits",
            "ebitda",
            "operatingCashflow",
            "freeCashflow",
            "totalDebt",
            "totalCash",
            "debtToEquity",
            "currentRatio",
            "earningsGrowth",
            "revenueGrowth",
            "bookValue",
            "priceToBook",
        ]
        info = {k: _clean_val(info_raw.get(k)) for k in keep_keys if info_raw.get(k) is not None}

        try:
            inc_a = _df_to_dict(t.income_stmt)
        except Exception:
            inc_a = {}
        try:
            bal_a = _df_to_dict(t.balance_sheet)
        except Exception:
            bal_a = {}
        try:
            cf_a = _df_to_dict(t.cashflow)
        except Exception:
            cf_a = {}
        try:
            inc_q = _df_to_dict(t.quarterly_income_stmt)
        except Exception:
            inc_q = {}
        try:
            bal_q = _df_to_dict(t.quarterly_balance_sheet)
        except Exception:
            bal_q = {}
        try:
            cf_q = _df_to_dict(t.quarterly_cashflow)
        except Exception:
            cf_q = {}

        payload = {
            "ticker": tk_clean,
            "yf_symbol": yf_symbol,
            "fetched_at": datetime.now().isoformat(timespec="seconds"),
            "info": info,
            "income_annual": inc_a,
            "balance_annual": bal_a,
            "cashflow_annual": cf_a,
            "income_quarterly": inc_q,
            "balance_quarterly": bal_q,
            "cashflow_quarterly": cf_q,
        }
        cache_file.write_text(json.dumps(payload), encoding="utf-8")
        return payload
