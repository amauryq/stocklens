# -*- coding: utf-8 -*-
"""Lightweight .env configuration loader (zero external dependencies)."""
import os
from dataclasses import dataclass
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]


def load_dotenv(env_path: Path | None = None) -> None:
    path = env_path or (REPO_ROOT / ".env")
    if not path.exists():
        return
    for raw_line in path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, val = line.split("=", 1)
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key and key not in os.environ:
            os.environ[key] = val


@dataclass
class ScreenerConfig:
    min_market_cap: float
    keep_buckets: list[str]
    prefilter_min_roe: float
    prefilter_min_rotc: float
    sec_user_agent: str
    pro_source: str | None = None


def load_config(env_path: Path | None = None) -> ScreenerConfig:
    load_dotenv(env_path)
    min_mcap = float(os.environ.get("MIN_MARKET_CAP", "2000000000"))
    raw_buckets = os.environ.get("FREE_SCREENER_KEEP_BUCKETS", "Deep Dive,Watchlist")
    keep_buckets = [b.strip() for b in raw_buckets.split(",") if b.strip()]
    min_roe = float(os.environ.get("PREFILTER_MIN_ROE", "14.5"))
    min_rotc = float(os.environ.get("PREFILTER_MIN_ROTC", "15.0"))
    sec_ua = os.environ.get(
        "SEC_USER_AGENT",
        "stocklens/1.0 (contact: research@stocklens.local)",
    )
    pro_source = os.environ.get("SOURCE", "").strip() or None
    return ScreenerConfig(
        min_market_cap=min_mcap,
        keep_buckets=keep_buckets,
        prefilter_min_roe=min_roe,
        prefilter_min_rotc=min_rotc,
        sec_user_agent=sec_ua,
        pro_source=pro_source,
    )
