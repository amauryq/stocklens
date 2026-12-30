# -*- coding: utf-8 -*-
"""
StockLens Autonomous Free Screener CLI (SEC EDGAR XBRL + yfinance + transparent models).

Default mode (ZERO arguments and ZERO Excel files required):
  1) Loads settings from .env (MIN_MARKET_CAP, FREE_SCREENER_KEEP_BUCKETS, etc.)
  2) Pre-filters primary US exchanges via yf.screen (~2s)
  3) Fetches & computes all 25 canonical metrics via SEC EDGAR XBRL + yfinance (disk-cached)
  4) Evaluates with the untouched canonical AAI 3-tribunal engine and keeps only
     configured buckets (default: Deep Dive + Watchlist)
  5) Generates a self-contained interactive HTML report in
     ./outputs/free-<YYYY-MM-DD_HH-MM-SS>.html and saves a snapshot in
     ./cache/latest_free_run.json for instant Free vs. Pro comparison.

Optional modes:
  --save-xlsx          Also save an AAI-compatible .xlsx export in ./data/
  --with-aai-outputs   Also generate the legacy AAI Excel + HTML dashboard in ./outputs/
  --tickers AAPL,DECK  Run on an explicit comma-separated ticker list
  --from-benchmark ... Run on a benchmark universe (implies --save-xlsx and --keep-all)
"""
import argparse
import json
import subprocess
import sys
from collections import Counter
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MOTOR_DIR = REPO_ROOT / ".agents" / "skills" / "aai-screening-acciones" / "scripts"
RUN_SCREENING_SCRIPT = MOTOR_DIR / "run_screening.py"

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(MOTOR_DIR))

import motor_screening as ms  # noqa: E402
from config import load_config  # noqa: E402
from exporter import CANONICAL_HEADERS, export_aai_workbook  # noqa: E402
from html_report import generate_html_report  # noqa: E402
from market_data import MarketDataClient  # noqa: E402
from metrics import compute_company_metrics  # noqa: E402
from sec_edgar import SECEdgarClient, extract_edgar_annuals, extract_edgar_ltm_pair  # noqa: E402
from universe import discover_us_candidates  # noqa: E402


def _tickers_from_benchmark(bench_path: Path, sample: str | None, limit: int | None) -> list[tuple[str, str, str]]:
    """Returns list of (ticker, name, full_ticker) from an InvestingPro benchmark export."""
    filas, hmap, _ = ms.leer_export(str(bench_path))
    raw, num, pctv = ms._mk_accessors(hmap)
    all_items: list[tuple[str, str, str, dict]] = []
    for row in filas:
        tk = str(raw(row, "Ticker") or "").strip().upper()
        nm = str(raw(row, "Name") or "").strip()
        ft = str(raw(row, "Full Ticker") or "").strip()
        if not tk:
            continue
        ev = ms.evaluate(row, raw, num, pctv)
        all_items.append((tk, nm, ft, ev))

    if sample == "dd+top20":
        selected: dict[str, tuple[str, str, str]] = {}
        non_fund = [x for x in all_items if not x[3]["fund"]]
        for tk, nm, ft, _ in non_fund[:20]:
            selected[tk] = (tk, nm, ft)
        for tk, nm, ft, ev in non_fund:
            if ev["balde"] == "Deep Dive":
                selected[tk] = (tk, nm, ft)
        return list(selected.values())

    if sample == "dd":
        return [(tk, nm, ft) for tk, nm, ft, ev in all_items if not ev["fund"] and ev["balde"] == "Deep Dive"]

    items = [(tk, nm, ft) for tk, nm, ft, _ in all_items]
    if limit and limit > 0:
        return items[:limit]
    return items


def _evaluate_rows_with_motor(rows: list[dict[str, Any]]) -> list[tuple[dict[str, Any], dict[str, Any]]]:
    """Evaluates rows in memory using the untouched canonical motor_screening.evaluate()."""
    hmap = {col: idx for idx, col in enumerate(CANONICAL_HEADERS)}
    raw, num, pctv = ms._mk_accessors(hmap)
    evaluated = []
    for item in rows:
        row_list = [item.get(col) for col in CANONICAL_HEADERS]
        ev = ms.evaluate(row_list, raw, num, pctv)
        evaluated.append((item, ev))
    return evaluated


def _fmt_mcap(val: float) -> str:
    if val >= 1e9:
        return f"${val / 1e9:.1f}B"
    if val >= 1e6:
        return f"${val / 1e6:.0f}M"
    return f"${val:,.0f}"


def main():
    cfg = load_config()

    ap = argparse.ArgumentParser(
        description="StockLens Autonomous Free Screener (SEC EDGAR + yfinance) with Markdown reports."
    )
    ap.add_argument("--tickers", default=None, help="Comma-separated ticker list (e.g. AAPL,MSFT,DECK)")
    ap.add_argument("--from-benchmark", default=None, help="InvestingPro .xlsx export to source the ticker universe")
    ap.add_argument("--sample", choices=["dd+top20", "dd"], default=None, help="Quick benchmark subset (e.g. dd+top20)")
    ap.add_argument("--limit", type=int, default=None, help="Optional cap on number of candidates processed")
    ap.add_argument("--min-market-cap", type=float, default=None, help="Override MIN_MARKET_CAP (.env) in USD")
    ap.add_argument("--keep-buckets", default=None, help="Override FREE_SCREENER_KEEP_BUCKETS (.env), e.g. 'Deep Dive,Watchlist'")
    ap.add_argument("--keep-all", action="store_true", help="Keep all candidates without bucket filtering (useful for benchmarks)")
    ap.add_argument("--datadir", default="data", help="Destination folder for optional .xlsx export (default: data)")
    ap.add_argument("--outdir", default="outputs", help="Destination folder for Markdown report & optional AAI outputs (default: outputs)")
    ap.add_argument("--cache-dir", default="cache", help="Local disk cache folder (default: cache)")
    ap.add_argument("--workers", type=int, default=4, help="Parallel worker threads for fetching (default: 4)")
    ap.add_argument("--force-refresh", action="store_true", help="Bypass local disk cache and re-download")
    ap.add_argument("--save-xlsx", action="store_true", help="Also save an AAI-compatible .xlsx in --datadir")
    ap.add_argument("--with-aai-outputs", action="store_true", help="Also generate legacy AAI Excel + HTML dashboard in --outdir")
    ap.add_argument("--no-motor", action="store_true", help="Skip legacy AAI Excel/HTML output even if --with-aai-outputs is set")
    ap.add_argument("--timestamp", default=None, help="Manual timestamp YYYY-MM-DD_HH-MM-SS")
    args = ap.parse_args()

    min_mcap = args.min_market_cap if args.min_market_cap is not None else cfg.min_market_cap
    if args.keep_buckets is not None:
        keep_buckets = [b.strip() for b in args.keep_buckets.split(",") if b.strip()]
    else:
        keep_buckets = cfg.keep_buckets

    filter_by_buckets = (not args.keep_all) and (
        (args.from_benchmark is None and args.tickers is None) or (args.keep_buckets is not None)
    )

    cloud_stats = None
    if args.tickers:
        targets = [(tk.strip().upper(), "", "") for tk in args.tickers.split(",") if tk.strip()]
        mode_label = f"Custom list ({len(targets)} tickers)"
    elif args.from_benchmark:
        targets = _tickers_from_benchmark(Path(args.from_benchmark), args.sample, args.limit)
        mode_label = f"Benchmark ({Path(args.from_benchmark).name})"
    else:
        print(
            f"Pre-filtering primary US exchanges (Market Cap >= {_fmt_mcap(min_mcap)}, "
            f"ROE >= {cfg.prefilter_min_roe}%, ROTC >= {cfg.prefilter_min_rotc}%)...",
            flush=True,
        )
        targets, cloud_stats = discover_us_candidates(
            min_market_cap=min_mcap,
            min_roe=cfg.prefilter_min_roe,
            min_rotc=cfg.prefilter_min_rotc,
        )
        if args.limit and args.limit > 0:
            targets = targets[: args.limit]
        print(
            f"  Cloud pre-filter: {cloud_stats['cloud_total']} matches -> "
            f"{cloud_stats['excluded_sector']} Financials/Utilities excluded -> "
            f"{len(targets)} candidates for deep calculation.",
            flush=True,
        )
        mode_label = f"US Auto (Market Cap >= {_fmt_mcap(min_mcap)})"

    if not targets:
        raise SystemExit("ERROR: no candidate companies found.")

    edgar = SECEdgarClient(cache_dir=Path(args.cache_dir) / "sec_edgar", user_agent=cfg.sec_user_agent)
    market = MarketDataClient(cache_dir=Path(args.cache_dir) / "yfinance")
    edgar.load_ticker_map(force_refresh=args.force_refresh)

    print(f"Computing 25 metrics (SEC EDGAR XBRL + yfinance) for {len(targets)} companies...", flush=True)

    def _process_one(item: tuple[str, str, str]) -> tuple[dict[str, Any] | None, bool, str | None]:
        tk, nm, ft = item
        try:
            cik_hit = edgar.get_cik(tk)
            cik = cik_hit[0] if cik_hit else None
            facts = edgar.get_company_facts(tk, force_refresh=args.force_refresh)
            edgar_ann = extract_edgar_annuals(facts)
            edgar_ltm = extract_edgar_ltm_pair(facts)
            yf_data = market.fetch_ticker(tk, force_refresh=args.force_refresh)
            row = compute_company_metrics(
                tk,
                edgar_ann,
                yf_data,
                fallback_name=nm,
                fallback_full_ticker=ft,
                edgar_ltm_pair=edgar_ltm,
                cik=cik,
            )
            return row, (facts is not None), None
        except Exception as exc:
            return None, False, f"{tk}: {exc}"

    rows: list[dict[str, Any]] = []
    edgar_hits = 0
    errors = 0
    done = 0
    workers = max(1, min(args.workers, len(targets)))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futs = [pool.submit(_process_one, t) for t in targets]
        for fut in as_completed(futs):
            done += 1
            row, has_edgar, err = fut.result()
            if err:
                errors += 1
                print(f"  [{done}/{len(targets)}] ERROR {err}", file=sys.stderr, flush=True)
            elif row is not None:
                rows.append(row)
                if has_edgar:
                    edgar_hits += 1
            if done % 25 == 0 or done == len(targets):
                print(f"  [{done}/{len(targets)}] processed (EDGAR XBRL: {edgar_hits}, errors: {errors})", flush=True)

    evaluated = _evaluate_rows_with_motor(rows)
    bucket_counts = Counter(
        ("Excluded" if ev.get("sectx") else "Fund/ETF") if ev["fund"] else ev["balde"]
        for _, ev in evaluated
    )
    print(
        f"Full summary ({len(rows)} evaluated): "
        f"Deep Dive {bucket_counts['Deep Dive']} · Watchlist {bucket_counts['Watchlist']} · "
        f"Neutral {bucket_counts['Neutral']} · Discarded {bucket_counts['Descartada']}",
        flush=True,
    )

    if filter_by_buckets:
        keep_set = set(keep_buckets)
        export_rows = [row for row, ev in evaluated if (not ev["fund"]) and ev["balde"] in keep_set]
        print(
            f"Final filter applied ({', '.join(keep_buckets)}): "
            f"{len(export_rows)} companies retained out of {len(rows)} candidates.",
            flush=True,
        )
    else:
        export_rows = rows

    if not export_rows:
        raise SystemExit(
            f"NOTICE: no companies matched the configured buckets ({', '.join(keep_buckets)}) "
            f"with Market Cap >= {_fmt_mcap(min_mcap)}."
        )

    ts = args.timestamp or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")

    html_path = Path(args.outdir) / f"free-{ts}.html"
    generate_html_report(
        evaluated=evaluated,
        outpath=html_path,
        timestamp=ts,
        mode_label=mode_label,
        keep_buckets=keep_buckets,
        cloud_stats=cloud_stats,
        edgar_hits=edgar_hits,
        errors=errors,
        source_kind="free",
    )
    print(f"HTML report generated: {html_path}", flush=True)

    # Persist latest evaluated Free run snapshot + company profile cache for Pro & Compare enrichment
    snapshot_path = Path(args.cache_dir) / "latest_free_run.json"
    snapshot_path.parent.mkdir(parents=True, exist_ok=True)
    snapshot_path.write_text(
        json.dumps(
            {
                "timestamp": ts,
                "mode_label": mode_label,
                "html_path": str(html_path),
                "rows": rows,
            },
            default=str,
        ),
        encoding="utf-8",
    )

    profiles_path = Path(args.cache_dir) / "company_profiles.json"
    profiles: dict[str, dict[str, str]] = {}
    if profiles_path.exists():
        try:
            profiles = json.loads(profiles_path.read_text(encoding="utf-8"))
        except Exception:
            profiles = {}
    for r in rows:
        tk = str(r.get("Ticker") or "").strip().upper()
        if not tk:
            continue
        entry = profiles.get(tk, {})
        if r.get("_sector"):
            entry["sector"] = str(r["_sector"])
        if r.get("_industry"):
            entry["industry"] = str(r["_industry"])
        if r.get("_summary"):
            entry["summary"] = str(r["_summary"])
        if entry:
            profiles[tk] = entry
    profiles_path.write_text(json.dumps(profiles, indent=2), encoding="utf-8")

    need_xlsx = args.save_xlsx or args.with_aai_outputs or (args.from_benchmark is not None)
    if need_xlsx:
        prefix = "Free_Screener_US" if (args.from_benchmark is None and args.tickers is None) else "Free_Screener"
        outpath = Path(args.datadir) / f"{prefix}_{ts}.xlsx"
        title = f"StockLens Free Screener ({mode_label}) · Filter: {', '.join(keep_buckets) if filter_by_buckets else 'All'}"
        export_aai_workbook(export_rows, outpath, title=title)
        print(f"Excel export saved: {outpath} ({len(export_rows)} companies)", flush=True)

        if args.with_aai_outputs and not args.no_motor:
            print("", flush=True)
            proc = subprocess.run(
                [sys.executable, str(RUN_SCREENING_SCRIPT), str(outpath), "--outdir", args.outdir, "--timestamp", ts],
                check=False,
            )
            if proc.returncode != 0:
                raise SystemExit(proc.returncode)


if __name__ == "__main__":
    main()
