.DEFAULT_GOAL := help

# ==============================================================================
# StockLens Makefile — Free Way (SEC EDGAR + yfinance) & InvestingPro Way (Excel)
# ==============================================================================

PY            ?= uv run --no-sync python
FREE_SCRIPT   := pipelines/free_screener/run_free_screener.py
BENCH_SCRIPT  := pipelines/free_screener/compare_benchmark.py
AAI_SCRIPT    := .agents/skills/aai-screening-acciones/scripts/run_screening.py
GSHEET_SCRIPT := .agents/skills/aai-screening-acciones/scripts/fetch_gsheet.py

DATADIR    ?= data
OUTDIR     ?= outputs
CACHE_DIR  ?= cache
WORKERS    ?= 4
FORCE      ?= 0
XLSX       ?= 0
MIN_MCAP   ?=
BUCKETS    ?=
LIMIT      ?=
TICKERS    ?=
FILE       ?=
URL        ?=
BENCH      ?=
FREE       ?=
SAMPLE     ?= dd+top20
REPORT_OUT ?=
EXTRA      ?=

FREE_FLAGS := --workers $(WORKERS) --datadir $(DATADIR) --outdir $(OUTDIR) --cache-dir $(CACHE_DIR)
ifneq ($(strip $(MIN_MCAP)),)
FREE_FLAGS += --min-market-cap $(MIN_MCAP)
endif
ifneq ($(strip $(BUCKETS)),)
FREE_FLAGS += --keep-buckets "$(BUCKETS)"
endif
ifneq ($(strip $(LIMIT)),)
FREE_FLAGS += --limit $(LIMIT)
endif
ifeq ($(FORCE),1)
FREE_FLAGS += --force-refresh
endif
ifeq ($(XLSX),1)
FREE_FLAGS += --save-xlsx
endif
ifneq ($(strip $(EXTRA)),)
FREE_FLAGS += $(EXTRA)
endif

##@ Free Way (Autonomous US Scan — SEC EDGAR + yfinance, no subscription)

.PHONY: free
free: ## Default US scan using .env settings (HTML + Markdown)
	$(PY) $(FREE_SCRIPT) $(FREE_FLAGS)

.PHONY: free-deep-dive
free-deep-dive: ## Keep only Deep Dive companies
	$(PY) $(FREE_SCRIPT) --keep-buckets "Deep Dive" $(FREE_FLAGS)

.PHONY: free-smallcap
free-smallcap: ## Broader US scan including small caps (MCap >= $500M)
	$(PY) $(FREE_SCRIPT) --min-market-cap 500000000 $(FREE_FLAGS)

.PHONY: free-largecap
free-largecap: ## Large-cap-only US scan (MCap >= $10B)
	$(PY) $(FREE_SCRIPT) --min-market-cap 10000000000 $(FREE_FLAGS)

.PHONY: free-tickers
free-tickers: ## Custom tickers (TICKERS=AAPL,MSFT,DECK)
	@if [ -z "$(strip $(TICKERS))" ]; then \
		echo "ERROR: TICKERS is required. Example: make free-tickers TICKERS=AAPL,MSFT,DECK"; \
		exit 1; \
	fi
	$(PY) $(FREE_SCRIPT) --tickers "$(TICKERS)" $(FREE_FLAGS)

.PHONY: free-all
free-all: ## All 4 buckets exported to .xlsx + AAI dashboard + HTML/MD
	$(PY) $(FREE_SCRIPT) --keep-all --save-xlsx --with-aai-outputs $(FREE_FLAGS)

##@ InvestingPro Way (Original AAI Workflow — Excel / Google Sheets export)

.PHONY: pro
pro: ## Run on FILE=... (or latest .xlsx in data/)
	@if [ -n "$(strip $(FILE))" ]; then \
		$(PY) $(AAI_SCRIPT) "$(FILE)" --datadir "$(DATADIR)" --outdir "$(OUTDIR)" $(EXTRA); \
	else \
		$(PY) $(AAI_SCRIPT) --datadir "$(DATADIR)" --outdir "$(OUTDIR)" $(EXTRA); \
	fi

.PHONY: pro-gsheet
pro-gsheet: ## Download Google Sheet & run AAI motor (URL=...)
	@if [ -z "$(strip $(URL))" ]; then \
		echo "ERROR: URL is required. Example: make pro-gsheet URL='https://docs.google.com/spreadsheets/d/<ID>/edit'"; \
		exit 1; \
	fi
	$(PY) $(AAI_SCRIPT) "$(URL)" --datadir "$(DATADIR)" --outdir "$(OUTDIR)" $(EXTRA)

.PHONY: pro-fetch
pro-fetch: ## Download Google Sheet to data/ only (URL=...)
	@if [ -z "$(strip $(URL))" ]; then \
		echo "ERROR: URL is required. Example: make pro-fetch URL='https://docs.google.com/spreadsheets/d/<ID>/edit'"; \
		exit 1; \
	fi
	$(PY) $(GSHEET_SCRIPT) "$(URL)" --datadir "$(DATADIR)" $(EXTRA)

##@ Benchmark (Compare Free Way vs. InvestingPro)

.PHONY: bench
bench: ## Run Free scan on InvestingPro export tickers, then compare
	@BENCH_FILE="$(BENCH)"; \
	if [ -z "$$BENCH_FILE" ]; then \
		BENCH_FILE="$$($(PY) -c 'from pathlib import Path; files = [p for p in Path("$(DATADIR)").glob("*.xlsx") if not p.name.startswith(("~\x24", "Free_Screener"))]; print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	fi; \
	if [ -z "$$BENCH_FILE" ]; then \
		echo "ERROR: No InvestingPro benchmark .xlsx found in $(DATADIR)/. Pass BENCH=path/to/export.xlsx"; \
		exit 1; \
	fi; \
	echo "Benchmark universe: $$BENCH_FILE"; \
	SAMPLE_FLAG=""; \
	if [ -n "$(strip $(SAMPLE))" ]; then SAMPLE_FLAG="--sample $(SAMPLE)"; fi; \
	$(PY) $(FREE_SCRIPT) --from-benchmark "$$BENCH_FILE" $$SAMPLE_FLAG --keep-all --no-motor $(FREE_FLAGS)
	@$(MAKE) --no-print-directory bench-compare BENCH="$(BENCH)" REPORT_OUT="$(REPORT_OUT)"

.PHONY: bench-compare
bench-compare: ## Compare existing FREE=... vs BENCH=... (auto-picks latest)
	@BENCH_FILE="$(BENCH)"; \
	if [ -z "$$BENCH_FILE" ]; then \
		BENCH_FILE="$$($(PY) -c 'from pathlib import Path; files = [p for p in Path("$(DATADIR)").glob("*.xlsx") if not p.name.startswith(("~\x24", "Free_Screener"))]; print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	fi; \
	FREE_FILE="$(FREE)"; \
	if [ -z "$$FREE_FILE" ]; then \
		FREE_FILE="$$($(PY) -c 'from pathlib import Path; files = [p for p in Path("$(DATADIR)").glob("Free_Screener_*.xlsx") if not p.name.startswith("~\x24")]; print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	fi; \
	if [ -z "$$BENCH_FILE" ] || [ -z "$$FREE_FILE" ]; then \
		echo "ERROR: Need both FREE and BENCH .xlsx files. Found FREE='$$FREE_FILE', BENCH='$$BENCH_FILE'"; \
		exit 1; \
	fi; \
	if [ -n "$(strip $(REPORT_OUT))" ]; then \
		$(PY) $(BENCH_SCRIPT) --free "$$FREE_FILE" --benchmark "$$BENCH_FILE" --report-out "$(REPORT_OUT)"; \
	else \
		$(PY) $(BENCH_SCRIPT) --free "$$FREE_FILE" --benchmark "$$BENCH_FILE"; \
	fi

##@ Setup & Utilities

.PHONY: help
help: ## Show this help message
	@echo ""
	@echo "StockLens — Quantitative Stock Screening"
	@echo "========================================"
	@awk 'BEGIN { FS = ":.*## " } \
		/^##@ / { printf "\n%s:\n", substr($$0, 5); next } \
		/^##  / { printf "%s\n", substr($$0, 3); next } \
		/^[a-zA-Z0-9_-]+:.*## / { printf "  make %-18s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo ""

.PHONY: setup
setup: ## Install uv dependencies and create .env from .env.example
	uv sync
	@if [ ! -f .env ]; then cp .env.example .env && echo "Created .env from .env.example"; else echo ".env already exists (kept as-is)"; fi

.PHONY: check
check: ## Run CI syntax check (py_compile) & verify AAI motor
	$(PY) -m py_compile \
		pipelines/free_screener/*.py \
		.agents/skills/aai-screening-acciones/scripts/*.py
	$(PY) -c "import sys; sys.path.insert(0, '.agents/skills/aai-screening-acciones/scripts'); import motor_screening; assert hasattr(motor_screening, 'evaluate'); print('All Python modules compiled and canonical AAI motor verified.')"

.PHONY: open
open: ## Open the latest HTML report in your browser
	@LATEST="$$($(PY) -c 'from pathlib import Path; files = list(Path("$(OUTDIR)").glob("*.html")); print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	if [ -z "$$LATEST" ]; then echo "No HTML reports found in $(OUTDIR)/. Run 'make free' first."; exit 1; fi; \
	echo "Opening $$LATEST"; \
	if command -v open >/dev/null 2>&1; then open "$$LATEST"; \
	elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$$LATEST"; \
	else echo "Open manually: $$LATEST"; fi

.PHONY: clean-cache
clean-cache: ## Clear local SEC EDGAR / yfinance cache (cache/)
	rm -rf "$(CACHE_DIR)"
	@echo "Cleared $(CACHE_DIR)/"

.PHONY: clean-outputs
clean-outputs: ## Clear generated reports in outputs/ (keeps .gitkeep)
	find "$(OUTDIR)" -mindepth 1 ! -name '.gitkeep' -delete
	@echo "Cleared $(OUTDIR)/"

##@ Optional Flags (combine with any free* / bench target)
##  FORCE=1                 Bypass local cache (--force-refresh)
##  XLSX=1                  Also save an AAI-compatible .xlsx into data/
##  MIN_MCAP=500000000      Override minimum market cap (USD)
##  BUCKETS='Deep Dive'     Override kept buckets
##  LIMIT=25                Cap number of companies processed
##  WORKERS=8               Parallel fetch threads (default: 4)
##  SAMPLE=dd|dd+top20|''   Benchmark subset (empty = full universe)
##  REPORT_OUT=path         Save benchmark comparison to a file
##  EXTRA='...'             Pass extra CLI flags directly
