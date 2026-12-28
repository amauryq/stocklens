# -*- coding: utf-8 -*-
"""
Quantitative Benchmark Comparator: StockLens Free Screener (SEC EDGAR + yfinance)
vs. InvestingPro export, evaluating both through the untouched canonical AAI motor.

Usage:
  uv run python pipelines/free_screener/compare_benchmark.py \
      --free data/Free_Screener_<ts>.xlsx \
      --benchmark data/AAI_Screening_<ts>.xlsx
"""
import argparse
import statistics
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[2]
MOTOR_DIR = REPO_ROOT / ".agents" / "skills" / "aai-screening-acciones" / "scripts"
sys.path.insert(0, str(MOTOR_DIR))
import motor_screening as ms  # noqa: E402

NUMERIC_METRICS = [
    ("Price, Current", "num"),
    ("Fair Value", "num"),
    ("EV / EBIT", "num"),
    ("Free Cash Flow Yield", "pct"),
    ("Return on Invested Capital", "pct"),
    ("Avg Return on Invested Capital (5y)", "pct"),
    ("Return on Equity", "pct"),
    ("Gross Profit Margin", "pct"),
    ("Avg EPS Growth (5y)", "pct"),
    ("Revenue CAGR (5y)", "pct"),
    ("FCF / Net Income", "num"),
    ("Buyback Yield", "pct"),
    ("Total Debt / Total Capital", "pct"),
    ("Piotroski Score", "num"),
    ("Altman Z-Score", "num"),
    ("Beneish M-Score", "num"),
]

CATEGORICAL_METRICS = [
    "Fair Value Label (Analyst Targets)",
    "Overall Health Label",
]


def _load_evaluated(xlsx_path: str | Path) -> dict[str, dict[str, Any]]:
    filas, hmap, _ = ms.leer_export(str(xlsx_path))
    raw, num, pctv = ms._mk_accessors(hmap)
    out: dict[str, dict[str, Any]] = {}
    for row in filas:
        tk = str(raw(row, "Ticker") or "").strip().upper()
        if not tk:
            continue
        ev = ms.evaluate(row, raw, num, pctv)
        cols = {}
        for m, kind in NUMERIC_METRICS:
            cols[m] = pctv(row, m) if kind == "pct" else num(row, m)
        for c in CATEGORICAL_METRICS:
            val = raw(row, c)
            cols[c] = str(val).strip() if val is not None else None
        out[tk] = {"eval": ev, "cols": cols}
    return out


def compare(free_path: str | Path, bench_path: str | Path) -> str:
    free_map = _load_evaluated(free_path)
    bench_map = _load_evaluated(bench_path)
    common = sorted(set(free_map) & set(bench_map))
    if not common:
        raise SystemExit("ERROR: no overlapping tickers found between both files.")

    lines: list[str] = []
    lines.append("══ BENCHMARK COMPARISON · Free Screener vs InvestingPro ══")
    lines.append(f"Free:      {Path(free_path).name}")
    lines.append(f"Benchmark: {Path(bench_path).name}")
    lines.append(f"Overlapping tickers: {len(common)}")
    lines.append("")

    lines.append("── 1. Metric-by-Metric Accuracy (Free vs InvestingPro) ──")
    lines.append(f"{'Metric':36s} {'N':>4s} {'Med |Diff|':>11s} {'Med %Err':>10s} {'Med Bias':>11s}")
    lines.append("-" * 78)
    for m, kind in NUMERIC_METRICS:
        diffs = []
        abs_diffs = []
        pct_errs = []
        for tk in common:
            fv = free_map[tk]["cols"][m]
            bv = bench_map[tk]["cols"][m]
            if fv is None or bv is None:
                continue
            d = fv - bv
            diffs.append(d)
            abs_diffs.append(abs(d))
            if abs(bv) > 1e-6:
                pct_errs.append(abs(d) / abs(bv) * 100.0)
        if not diffs:
            lines.append(f"{m:36s} {0:4d} {'N/A':>11s} {'N/A':>10s} {'N/A':>11s}")
            continue
        med_abs = statistics.median(abs_diffs)
        med_bias = statistics.median(diffs)
        med_pe = statistics.median(pct_errs) if pct_errs else None
        unit = "pp" if kind == "pct" else ""
        pe_s = f"{med_pe:8.1f}%" if med_pe is not None else "      N/A"
        lines.append(f"{m:36s} {len(diffs):4d} {med_abs:9.2f}{unit:>2s} {pe_s:>10s} {med_bias:+9.2f}{unit:>2s}")

    lines.append("")
    lines.append("── 2. Categorical Label Agreement (Proprietary / Consensus) ──")
    for c in CATEGORICAL_METRICS:
        pairs = []
        for tk in common:
            fv = free_map[tk]["cols"][c]
            bv = bench_map[tk]["cols"][c]
            if fv and bv:
                pairs.append((fv.lower(), bv.lower()))
        exact = sum(1 for a, b in pairs if a == b)
        if c == "Fair Value Label (Analyst Targets)":
            pos = {"bargain", "undervalued"}
            func = sum(1 for a, b in pairs if (a in pos) == (b in pos))
            note = "(same positive/non-positive price vote)"
        else:
            pos = {"good", "great", "excellent"}
            func = sum(1 for a, b in pairs if (a in pos) == (b in pos))
            note = "(same healthy/non-healthy AQR tie-break)"
        pct_ex = (exact / len(pairs) * 100.0) if pairs else 0.0
        pct_fn = (func / len(pairs) * 100.0) if pairs else 0.0
        lines.append(f"  {c:36s}: exact {exact}/{len(pairs)} ({pct_ex:.1f}%) · functional {func}/{len(pairs)} ({pct_fn:.1f}%) {note}")

    eval_common = [tk for tk in common if not bench_map[tk]["eval"]["fund"] and not free_map[tk]["eval"]["fund"]]
    exact_balde = sum(1 for tk in eval_common if free_map[tk]["eval"]["balde"] == bench_map[tk]["eval"]["balde"])
    same_cal = sum(1 for tk in eval_common if free_map[tk]["eval"]["cal"] == bench_map[tk]["eval"]["cal"])
    same_sal = sum(1 for tk in eval_common if free_map[tk]["eval"]["salud"] == bench_map[tk]["eval"]["salud"])
    same_pre = sum(1 for tk in eval_common if free_map[tk]["eval"]["precio"] == bench_map[tk]["eval"]["precio"])

    lines.append("")
    lines.append(f"── 3. Canonical Motor Verdict Agreement ({len(eval_common)} evaluated companies) ──")
    if eval_common:
        n = len(eval_common)
        lines.append(f"  Exact Bucket (Deep Dive/Watchlist/Neutral/Descartada): {exact_balde}/{n} ({exact_balde/n*100:.1f}%)")
        lines.append(f"  Quality Verdict:          {same_cal}/{n} ({same_cal/n*100:.1f}%)")
        lines.append(f"  Financial Health Verdict: {same_sal}/{n} ({same_sal/n*100:.1f}%)")
        lines.append(f"  Price Verdict:            {same_pre}/{n} ({same_pre/n*100:.1f}%)")

        cm = Counter((bench_map[tk]["eval"]["balde"], free_map[tk]["eval"]["balde"]) for tk in eval_common)
        buckets = ["Deep Dive", "Watchlist", "Neutral", "Descartada"]
        lines.append("")
        lines.append("  Confusion Matrix (Rows = InvestingPro · Cols = Free Screener):")
        lines.append(f"  {'IP \\ Free':14s}" + "".join(f"{b:>12s}" for b in buckets))
        for rb in buckets:
            row_s = f"  {rb:14s}" + "".join(f"{cm[(rb, cb)]:12d}" for cb in buckets)
            lines.append(row_s)

    ip_dd = [tk for tk in eval_common if bench_map[tk]["eval"]["balde"] == "Deep Dive"]
    if ip_dd:
        lines.append("")
        lines.append(f"── 4. InvestingPro Deep Dive Breakdown ({len(ip_dd)} companies) ──")
        lines.append(f"  {'Ticker':6s} {'IP Bucket':10s} {'Free Bkt':11s} {'IP FV':>8s} {'Free FV':>8s} {'IP Hlth':>7s} {'Fr Hlth':>7s} {'Key Difference'}")
        lines.append("  " + "-" * 96)
        for tk in ip_dd:
            be = bench_map[tk]["eval"]
            fe = free_map[tk]["eval"]
            bc = bench_map[tk]["cols"]
            fc = free_map[tk]["cols"]
            ip_fv = f"{bc['Fair Value']:8.1f}" if bc["Fair Value"] is not None else "     N/A"
            fr_fv = f"{fc['Fair Value']:8.1f}" if fc["Fair Value"] is not None else "     N/A"
            ip_h = (bc["Overall Health Label"] or "N/A")[:7]
            fr_h = (fc["Overall Health Label"] or "N/A")[:7]
            reasons = []
            if fe["cal"] != be["cal"]:
                reasons.append(f"Qual:{be['cal']}->{fe['cal']} L={fe['L']}")
            if fe["salud"] != be["salud"]:
                reasons.append(f"Hlth:{be['salud']}->{fe['salud']}")
            if fe["precio"] != be["precio"]:
                reasons.append(f"Prc:{be['precio']}->{fe['precio']}")
            diff_txt = "; ".join(reasons) if reasons else "MATCH"
            lines.append(f"  {tk:6s} {be['balde']:10s} {fe['balde']:11s} {ip_fv} {fr_fv} {ip_h:>7s} {fr_h:>7s} {diff_txt}")

    free_only_dd = [tk for tk in eval_common if free_map[tk]["eval"]["balde"] == "Deep Dive" and bench_map[tk]["eval"]["balde"] != "Deep Dive"]
    if free_only_dd:
        lines.append("")
        lines.append(f"── 5. Deep Dive Only in Free Screener ({len(free_only_dd)} companies) ──")
        for tk in free_only_dd:
            be = bench_map[tk]["eval"]
            fe = free_map[tk]["eval"]
            bc = bench_map[tk]["cols"]
            fc = free_map[tk]["cols"]
            lines.append(
                f"  {tk:6s} IP={be['balde']} ({be['cal']}/{be['salud']}/{be['precio']}, FV={bc['Fair Value']}) "
                f"vs Free=Deep Dive ({fe['cal']}/{fe['salud']}/{fe['precio']}, FV={fc['Fair Value']})"
            )

    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser(description="Compare a Free Screener export against an InvestingPro benchmark.")
    ap.add_argument("--free", required=True, help="Path to Free Screener .xlsx")
    ap.add_argument("--benchmark", required=True, help="Path to InvestingPro benchmark .xlsx")
    ap.add_argument("--report-out", default=None, help="Optional text/markdown file to save the report")
    args = ap.parse_args()

    report = compare(args.free, args.benchmark)
    print(report)
    if args.report_out:
        outp = Path(args.report_out)
        outp.parent.mkdir(parents=True, exist_ok=True)
        outp.write_text(report + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
