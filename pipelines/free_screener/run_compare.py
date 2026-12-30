# -*- coding: utf-8 -*-
"""
StockLens Side-by-Side Comparison CLI: combines the latest Free Screener run
and InvestingPro export into a single interactive HTML report:
  ./outputs/compare-<YYYY-MM-DD_HH-MM-SS>.html

Zero file arguments required:
  - Uses cache/latest_free_run.json (or runs Free Screener automatically if absent).
  - Uses SOURCE from .env (Google Sheet or .xlsx) or latest InvestingPro .xlsx in ./data/.
"""
import argparse
import json
import subprocess
import sys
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
from html_report import generate_compare_html_report  # noqa: E402
from run_pro_screener import _load_cached_profiles, load_pro_evaluated, resolve_latest_pro_xlsx  # noqa: E402


def _eval_free_rows(
    rows: list[dict[str, Any]],
    profiles: dict[str, dict[str, str]] | None = None,
) -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    hmap = {col: idx for idx, col in enumerate(CANONICAL_HEADERS)}
    raw, num, pctv = ms._mk_accessors(hmap)
    out: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for item in rows:
        tk = str(item.get("Ticker") or "").strip().upper()
        if not tk:
            continue
        if profiles and tk in profiles:
            prof = profiles[tk]
            if prof.get("sector") and not item.get("_sector"):
                item["_sector"] = prof["sector"]
            if prof.get("industry") and not item.get("_industry"):
                item["_industry"] = prof["industry"]
            if prof.get("summary") and not item.get("_summary"):
                item["_summary"] = prof["summary"]
        row_list = [item.get(col) for col in CANONICAL_HEADERS]
        ev = ms.evaluate(row_list, raw, num, pctv)
        out[tk] = (item, ev)
    return out


def _resolve_pro_path(cfg_source: str | None, datadir: Path, cache_dir: Path, ts: str) -> Path:
    if cfg_source:
        if is_gsheet_url(cfg_source):
            print("Downloading InvestingPro Google Sheet...", flush=True)
            return download_gsheet(cfg_source, datadir=datadir, timestamp=ts)
        p = Path(cfg_source)
        if not p.exists():
            raise SystemExit(f"ERROR: SOURCE not found: {p}")
        return p

    pro_snap = cache_dir / "latest_pro_run.json"
    if pro_snap.exists():
        try:
            meta = json.loads(pro_snap.read_text(encoding="utf-8"))
            p = Path(meta.get("source_path", ""))
            if p.exists():
                return p
        except Exception:
            pass
    return resolve_latest_pro_xlsx(datadir)


def main() -> None:
    cfg = load_config()

    ap = argparse.ArgumentParser(
        description="Combine latest Free Screener and InvestingPro results into one interactive HTML comparison."
    )
    ap.add_argument("--datadir", default="data", help="Folder for InvestingPro .xlsx exports (default: data)")
    ap.add_argument("--outdir", default="outputs", help="Output folder for HTML report (default: outputs)")
    ap.add_argument("--cache-dir", default="cache", help="Cache folder (default: cache)")
    ap.add_argument("--timestamp", default=None, help="Manual timestamp YYYY-MM-DD_HH-MM-SS")
    args = ap.parse_args()

    ts = args.timestamp or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    datadir = Path(args.datadir)
    outdir = Path(args.outdir)
    cache_dir = Path(args.cache_dir)

    free_snap = cache_dir / "latest_free_run.json"
    if not free_snap.exists():
        print("No cached Free Screener run found — running Free Screener first...", flush=True)
        proc = subprocess.run(
            [sys.executable, str(Path(__file__).resolve().parent / "run_free_screener.py"),
             "--datadir", str(datadir), "--outdir", str(outdir), "--cache-dir", str(cache_dir)],
            check=False,
        )
        if proc.returncode != 0 or not free_snap.exists():
            raise SystemExit(proc.returncode or 1)

    profiles = _load_cached_profiles(cache_dir)
    free_meta = json.loads(free_snap.read_text(encoding="utf-8"))
    free_map = _eval_free_rows(free_meta.get("rows", []), profiles=profiles)
    free_label = f"{free_meta.get('mode_label', 'Free Screener')} ({free_meta.get('timestamp', '')})"

    pro_path = _resolve_pro_path(cfg.pro_source, datadir, cache_dir, ts)
    pro_eval, _, _ = load_pro_evaluated(pro_path, cache_dir=cache_dir)
    pro_map = {row["Ticker"]: (row, ev) for row, ev in pro_eval}
    pro_label = pro_path.name

    out_html = outdir / f"compare-{ts}.html"
    _, summary = generate_compare_html_report(
        free_map=free_map,
        pro_map=pro_map,
        outpath=out_html,
        timestamp=ts,
        free_label=free_label,
        pro_label=pro_label,
    )

    med_s = f"{summary['med_fv_err']:.1f}%" if summary["med_fv_err"] is not None else "N/A"
    print(f"Free source:  {free_label} ({len(free_map)} companies)", flush=True)
    print(f"Pro source:   {pro_label} ({len(pro_map)} companies)", flush=True)
    print(
        f"Overlap ({summary['overlap']}): "
        f"Bucket Match {summary['exact_bucket']}/{summary['overlap']} ({summary['bucket_pct']:.1f}%) · "
        f"Quality {summary['qual_pct']:.1f}% · Health {summary['hlth_pct']:.1f}% · "
        f"Price {summary['price_pct']:.1f}% · Median FV %Err {med_s}",
        flush=True,
    )
    print(f"Combined HTML report generated: {out_html}", flush=True)


if __name__ == "__main__":
    main()
