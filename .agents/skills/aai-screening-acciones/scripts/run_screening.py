# -*- coding: utf-8 -*-
"""
Execution wrapper for the canonical AAI screening motor (motor_screening.py).

- Accepts:
  1) A local .xlsx export path
  2) A Google Sheets URL (downloads a timestamped copy into ./data/ via fetch_gsheet.py)
  3) No argument: picks the most recently modified .xlsx in ./data/
- Invokes motor_screening.py WITHOUT modifying its scoring logic or thresholds.
- Writes timestamped outputs (YYYY-MM-DD_HH-MM-SS) into --outdir so multiple runs
  on the same day never overwrite each other.

Usage:
  uv run python .agents/skills/aai-screening-acciones/scripts/run_screening.py [export.xlsx | gsheet_url] [--datadir ./data] [--outdir ./outputs]
"""
import argparse
import shutil
import subprocess
import sys
import tempfile
from datetime import datetime
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
MOTOR_SCRIPT = SCRIPT_DIR / "motor_screening.py"

sys.path.insert(0, str(SCRIPT_DIR))
from fetch_gsheet import download_gsheet, is_gsheet_url  # noqa: E402


def resolve_latest_xlsx(datadir: Path) -> Path:
    if not datadir.exists():
        raise SystemExit(f"ERROR: folder {datadir} does not exist. Place an .xlsx export in {datadir} or pass a Google Sheets URL.")
    files = [p for p in datadir.glob("*.xlsx") if not p.name.startswith("~$")]
    if not files:
        raise SystemExit(f"ERROR: no .xlsx files found in {datadir}. Place an export there or pass a Google Sheets URL.")
    return max(files, key=lambda p: p.stat().st_mtime)


def main():
    ap = argparse.ArgumentParser(description="Run the canonical AAI motor on a local .xlsx or Google Sheets URL with timestamped outputs.")
    ap.add_argument("source", nargs="?", default=None, help="Local .xlsx path or Google Sheets URL (default: latest .xlsx in --datadir)")
    ap.add_argument("--datadir", default="data", help="Folder for .xlsx exports (default: data)")
    ap.add_argument("--outdir", default="outputs", help="Output folder for reports (default: outputs)")
    ap.add_argument("--timestamp", default=None, help="Manual timestamp YYYY-MM-DD_HH-MM-SS (optional)")
    args = ap.parse_args()

    ts = args.timestamp or datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    datadir = Path(args.datadir)
    outdir = Path(args.outdir)
    outdir.mkdir(parents=True, exist_ok=True)

    downloaded_from = None
    if args.source is None:
        export_path = resolve_latest_xlsx(datadir)
    elif is_gsheet_url(args.source):
        export_path = download_gsheet(args.source, datadir=datadir, timestamp=ts)
        downloaded_from = args.source
    else:
        export_path = Path(args.source)
        if not export_path.exists():
            raise SystemExit(f"ERROR: file not found: {export_path}")

    with tempfile.TemporaryDirectory(prefix="aai_run_") as tmpdir:
        proc = subprocess.run(
            [sys.executable, str(MOTOR_SCRIPT), str(export_path), "--outdir", tmpdir],
            capture_output=True,
            text=True,
        )
        if proc.returncode != 0:
            if proc.stdout:
                print(proc.stdout, end="")
            if proc.stderr:
                print(proc.stderr, end="", file=sys.stderr)
            raise SystemExit(proc.returncode)

        tmp_path = Path(tmpdir)
        gen_xlsx = next(tmp_path.glob("Screening_AAI_*.xlsx"), None)
        gen_html = next(tmp_path.glob("Dashboard_AAI_*.html"), None)
        if not gen_xlsx or not gen_html:
            raise SystemExit("ERROR: motor exited without generating Screening_AAI_*.xlsx and Dashboard_AAI_*.html.")

        final_xlsx = outdir / f"Screening_AAI_{ts}.xlsx"
        final_html = outdir / f"Dashboard_AAI_{ts}.html"
        shutil.move(str(gen_xlsx), str(final_xlsx))
        shutil.move(str(gen_html), str(final_html))

    if downloaded_from:
        print(f"Downloaded copy from Google Sheets: {export_path}")
    else:
        print(f"Source file used: {export_path}")

    for line in proc.stdout.splitlines():
        if line.startswith("Archivos generados:"):
            print(f"Generated outputs: {final_xlsx} · {final_html}")
        else:
            print(line)


if __name__ == "__main__":
    main()
