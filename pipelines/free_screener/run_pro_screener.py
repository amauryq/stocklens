# -*- coding: utf-8 -*-
"""
StockLens InvestingPro Screener CLI (reads SOURCE from .env or auto-picks latest export in ./data/).

- If SOURCE (or CLI source) is a Google Sheets URL: downloads a timestamped .xlsx copy into ./data/.
- If SOURCE is a local .xlsx path: uses that file.
- If omitted / empty: automatically picks the most recently modified InvestingPro .xlsx in ./data/
  (ignoring temporary ~$* files and Free_Screener* exports).
- Evaluates with the untouched canonical AAI motor (motor_screening.py).
- Writes a self-contained interactive HTML report to ./outputs/<source_stem>.html
  (matching ./data/<Sheet>_<YYYY-MM-DD_HH-MM-SS>.xlsx) and records ./cache/latest_pro_run.json
  for `make compare`.
"""
import argparse
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MOTOR_DIR = REPO_ROOT / ".agents" / "skills" / "aai-screening-acciones" / "scripts"

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(MOTOR_DIR))

import motor_screening as ms  # noqa: E402
from config import load_config  # noqa: E402
from exporter import CANONICAL_HEADERS  # noqa: E402
from fetch_gsheet import download_gsheet, is_gsheet_url  # noqa: E402
from html_report import generate_html_report  # noqa: E402

PCT_COLUMNS = {
    "Total Debt / Total Capital",
    "Revenue CAGR (5y)",
    "Gross Profit Margin",
    "Return on Invested Capital",
    "Buyback Yield",
    "Free Cash Flow Yield",
    "Avg Return on Invested Capital (5y)",
    "Return on Equity",
    "Avg EPS Growth (5y)",
}
STR_COLUMNS = {
    "Name",
    "Full Ticker",
    "Ticker",
    "Fair Value Label (Analyst Targets)",
    "Overall Health Label",
}


def resolve_latest_pro_xlsx(datadir: Path) -> Path:
    if not datadir.exists():
        raise SystemExit(
            f"ERROR: folder {datadir} does not exist. Put an InvestingPro .xlsx export in {datadir}/ "
            "or set SOURCE in .env."
        )
    files = [
        p for p in datadir.glob("*.xlsx")
        if not p.name.startswith(("~$", "Free_Screener"))
    ]
    if not files:
        raise SystemExit(
            f"ERROR: no InvestingPro .xlsx found in {datadir}/ and SOURCE was not provided.\n"
            'Pass SOURCE="https://docs.google.com/spreadsheets/d/<SHEET_ID>/edit" '
            "(or place an InvestingPro .xlsx export in data/)."
        )
    return max(files, key=lambda p: p.stat().st_mtime)


def _load_cached_cik_map(cache_dir: Path) -> dict[str, str]:
    """Loads ticker -> 10-digit CIK map from local SEC EDGAR cache if available (offline, zero network)."""
    p = cache_dir / "sec_edgar" / "company_tickers.json"
    if not p.exists():
        return {}
    try:
        raw_map = json.loads(p.read_text(encoding="utf-8"))
        out: dict[str, str] = {}
        for entry in raw_map.values():
            tk = str(entry.get("ticker") or "").strip().upper()
            cik = entry.get("cik_str")
            if tk and cik is not None:
                out[tk] = str(cik).zfill(10)
        return out
    except Exception:
        return {}


def _load_cached_profiles(cache_dir: Path) -> dict[str, dict[str, str]]:
    """Loads ticker -> {sector, industry, summary} from local cache (offline, zero network)."""
    profiles: dict[str, dict[str, str]] = {}
    prof_path = cache_dir / "company_profiles.json"
    if prof_path.exists():
        try:
            profiles = json.loads(prof_path.read_text(encoding="utf-8"))
        except Exception:
            profiles = {}
    yf_dir = cache_dir / "yfinance"
    if yf_dir.exists():
        for p in yf_dir.glob("*.json"):
            tk = p.stem.upper()
            if tk in profiles and profiles[tk].get("summary"):
                continue
            try:
                info = json.loads(p.read_text(encoding="utf-8")).get("info", {}) or {}
            except Exception:
                continue
            entry = profiles.get(tk, {})
            if info.get("sector") and not entry.get("sector"):
                entry["sector"] = str(info["sector"])
            if info.get("industry") and not entry.get("industry"):
                entry["industry"] = str(info["industry"])
            if info.get("longBusinessSummary") and not entry.get("summary"):
                entry["summary"] = str(info["longBusinessSummary"])
            if entry:
                profiles[tk] = entry
    return profiles


def load_pro_evaluated(
    xlsx_path: Path,
    cache_dir: Path | None = None,
) -> tuple[list[tuple[dict[str, Any], dict[str, Any]]], list[str], list[str]]:
    """Loads an InvestingPro .xlsx export and evaluates every row via untouched motor_screening.evaluate()."""
    filas, hmap, _ = ms.leer_export(str(xlsx_path))
    missing_cols = [c for c in ms.COLS_NUCLEO + ms.COLS_OPCIONALES if c not in hmap]
    suspicious_pct = ms.verificar_convencion(filas, hmap)
    cik_map = _load_cached_cik_map(cache_dir) if cache_dir else {}
    profiles = _load_cached_profiles(cache_dir) if cache_dir else {}
    raw, num, pctv = ms._mk_accessors(hmap)
    evaluated: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for row in filas:
        tk = str(raw(row, "Ticker") or "").strip().upper()
        if not tk:
            continue
        ev = ms.evaluate(row, raw, num, pctv)
        item: dict[str, Any] = {}
        for col in CANONICAL_HEADERS:
            if col in STR_COLUMNS:
                val = raw(row, col)
                item[col] = str(val).strip() if val is not None else None
            elif col in PCT_COLUMNS:
                v = pctv(row, col)
                item[col] = (v / 100.0) if v is not None else None
            else:
                item[col] = num(row, col)
        item["Ticker"] = tk
        if tk in cik_map:
            item["_cik"] = cik_map[tk]
        if tk in profiles:
            prof = profiles[tk]
            if prof.get("sector"):
                item["_sector"] = prof["sector"]
            if prof.get("industry"):
                item["_industry"] = prof["industry"]
            if prof.get("summary"):
                item["_summary"] = prof["summary"]
        evaluated.append((item, ev))
    return evaluated, missing_cols, suspicious_pct


def main() -> None:
    cfg = load_config()

    ap = argparse.ArgumentParser(
        description="StockLens InvestingPro Screener CLI (HTML report + canonical AAI motor)."
    )
    ap.add_argument("source", nargs="?", default=None, help="Optional .xlsx path or Google Sheets URL (overrides SOURCE in .env)")
    ap.add_argument("--datadir", default="data", help="Folder for .xlsx exports (default: data)")
    ap.add_argument("--outdir", default="outputs", help="Output folder for HTML report (default: outputs)")
    ap.add_argument("--cache-dir", default="cache", help="Cache folder (default: cache)")
    ap.add_argument("--keep-buckets", default=None, help="Override FREE_SCREENER_KEEP_BUCKETS (.env)")
    ap.add_argument("--timestamp", default=None, help="Manual timestamp YYYY-MM-DD_HH-MM-SS")
    args = ap.parse_args()

    ts = args.timestamp or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    datadir = Path(args.datadir)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    keep_buckets = (
        [b.strip() for b in args.keep_buckets.split(",") if b.strip()]
        if args.keep_buckets is not None
        else cfg.keep_buckets
    )

    src = args.source or cfg.pro_source
    downloaded_from = None
    if not src:
        export_path = resolve_latest_pro_xlsx(datadir)
    elif is_gsheet_url(src):
        print("Downloading InvestingPro Google Sheet...", flush=True)
        export_path = download_gsheet(src, datadir=datadir, timestamp=ts)
        downloaded_from = src
    else:
        export_path = Path(src)
        if not export_path.exists():
            raise SystemExit(f"ERROR: InvestingPro export not found: {export_path}")

    if downloaded_from:
        print(f"Downloaded copy from Google Sheets: {export_path}", flush=True)
    else:
        print(f"Source file used: {export_path}", flush=True)

    evaluated, missing_cols, suspicious_pct = load_pro_evaluated(export_path, cache_dir=Path(args.cache_dir))
    if missing_cols:
        print(f"WARNING — missing columns in export: {', '.join(missing_cols)}", flush=True)
    if suspicious_pct:
        print(f"WARNING — columns may not be in decimal format: {', '.join(suspicious_pct)}", flush=True)
    counts = Counter(
        ("Excluded" if ev.get("sectx") else "Fund/ETF") if ev["fund"] else ev["balde"]
        for _, ev in evaluated
    )
    print(
        f"Full summary ({len(evaluated)} rows): "
        f"Deep Dive {counts['Deep Dive']} · Watchlist {counts['Watchlist']} · "
        f"Neutral {counts['Neutral']} · Discarded {counts['Descartada']} "
        f"(Excluded/ETFs: {counts['Excluded'] + counts['Fund/ETF']})",
        flush=True,
    )

    html_path = outdir / f"{export_path.stem}.html"
    generate_html_report(
        evaluated=evaluated,
        outpath=html_path,
        timestamp=ts,
        mode_label=f"Source: {export_path.name}",
        keep_buckets=keep_buckets,
        source_kind="pro",
        missing_cols=missing_cols,
        suspicious_pct_cols=suspicious_pct,
    )
    print(f"HTML report generated: {html_path}", flush=True)

    snapshot_path = Path(args.cache_dir) / "latest_pro_run.json"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "timestamp": ts,
                "source_path": str(export_path),
                "html_path": str(html_path),
            }
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    main()
