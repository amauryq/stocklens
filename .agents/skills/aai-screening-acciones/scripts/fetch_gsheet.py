# -*- coding: utf-8 -*-
"""
Downloads a Google Sheet (e.g. exported from InvestingPro) as .xlsx
and saves a timestamped copy (YYYY-MM-DD_HH-MM-SS) in ./data/.

Usage:
  uv run python .agents/skills/aai-screening-acciones/scripts/fetch_gsheet.py "<URL>" [--datadir ./data]
"""
import argparse
import re
from datetime import datetime
from pathlib import Path
from urllib.parse import unquote

import requests

GSHEET_RE = re.compile(r"docs\.google\.com/spreadsheets/d/([a-zA-Z0-9_-]+)")


def is_gsheet_url(value: str) -> bool:
    return bool(value and GSHEET_RE.search(value))


def extract_sheet_id(url: str) -> str:
    m = GSHEET_RE.search(url)
    if not m:
        raise ValueError(f"Invalid Google Sheets URL: {url}")
    return m.group(1)


def _extract_filename(content_disposition: str, fallback: str) -> str:
    if not content_disposition:
        return fallback
    m_utf8 = re.search(r"filename\*\s*=\s*UTF-8''([^;]+)", content_disposition, flags=re.I)
    if m_utf8:
        name = unquote(m_utf8.group(1)).strip().strip('"')
    else:
        m_plain = re.search(r'filename\s*=\s*"?([^";]+)"?', content_disposition, flags=re.I)
        name = m_plain.group(1).strip() if m_plain else fallback
    stem = Path(name).stem
    stem = re.sub(r"[^\w\s-]", "", stem).strip()
    stem = re.sub(r"\s+", "_", stem)
    return stem or fallback


def download_gsheet(url: str, datadir: str | Path = "data", timestamp: str | None = None) -> Path:
    sheet_id = extract_sheet_id(url)
    export_url = f"https://docs.google.com/spreadsheets/d/{sheet_id}/export?format=xlsx"
    ts = timestamp or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    try:
        resp = requests.get(export_url, allow_redirects=True, timeout=60)
    except requests.RequestException as exc:
        raise SystemExit(f"ERROR downloading Google Sheet: {exc}")

    ctype = (resp.headers.get("Content-Type") or "").lower()
    if resp.status_code != 200 or "spreadsheetml" not in ctype or resp.content[:2] != b"PK":
        raise SystemExit(
            "ERROR: could not export Google Sheet as .xlsx "
            f"(HTTP {resp.status_code}, Content-Type: {ctype or 'unknown'}). "
            "Verify the link is valid and readable via link."
        )

    base = _extract_filename(resp.headers.get("Content-Disposition", ""), f"GSheet_{sheet_id[:8]}")
    out_dir = Path(datadir)
    out_dir.mkdir(parents=True, exist_ok=True)
    out_path = out_dir / f"{base}_{ts}.xlsx"
    out_path.write_bytes(resp.content)
    return out_path


def main():
    ap = argparse.ArgumentParser(description="Download a Google Sheet as a timestamped .xlsx into data/.")
    ap.add_argument("url", help="Google Sheets URL")
    ap.add_argument("--datadir", default="data", help="Destination folder for the timestamped copy (default: data)")
    ap.add_argument("--timestamp", default=None, help="Manual timestamp YYYY-MM-DD_HH-MM-SS (optional)")
    args = ap.parse_args()

    out_path = download_gsheet(args.url, datadir=args.datadir, timestamp=args.timestamp)
    print(out_path)


if __name__ == "__main__":
    main()
