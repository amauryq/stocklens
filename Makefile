.DEFAULT_GOAL := help

# ==============================================================================
# StockLens Makefile — All configuration lives in .env (see .env.example)
# ==============================================================================

PY := uv run --no-sync python
SOURCE ?=
ifneq ($(strip $(SOURCE)),)
export SOURCE
endif

##@ Reports (HTML outputs in ./outputs/)

.PHONY: free
free: ## Run autonomous Free Screener (SEC EDGAR + yfinance) -> outputs/free-<ts>.html
	$(PY) pipelines/free_screener/run_free_screener.py

.PHONY: pro
pro: ## Run InvestingPro screener (SOURCE="https://..." or latest data/*.xlsx) -> outputs/<source>.html
	$(PY) pipelines/free_screener/run_pro_screener.py

.PHONY: compare
compare: ## Combine latest Free & Pro runs side by side -> outputs/compare-<ts>.html
	$(PY) pipelines/free_screener/run_compare.py

.PHONY: open
open: ## Open the latest generated HTML report in your browser
	@LATEST="$$($(PY) -c 'from pathlib import Path; files = list(Path("outputs").glob("*.html")); print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	if [ -z "$$LATEST" ]; then echo "No HTML reports in outputs/. Run 'make free' or 'make pro' first."; exit 1; fi; \
	echo "Opening $$LATEST"; \
	if command -v open >/dev/null 2>&1; then open "$$LATEST"; \
	elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$$LATEST"; \
	else echo "Open manually: $$LATEST"; fi

##@ Setup & Maintenance

.PHONY: help
help: ## Show this help message
	@echo ""
	@echo "StockLens — Quantitative Stock Screening (configure options in .env)"
	@echo "===================================================================="
	@awk 'BEGIN { FS = ":.*## " } \
		/^##@ / { printf "\n%s:\n", substr($$0, 5); next } \
		/^[a-zA-Z0-9_-]+:.*## / { printf "  make %-12s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
	@echo ""

.PHONY: setup
setup: ## Install uv dependencies and create .env from .env.example if missing
	uv sync
	@if [ ! -f .env ]; then cp .env.example .env && echo "Created .env from .env.example"; else echo ".env already exists (kept as-is)"; fi

.PHONY: check
check: ## Run CI syntax check (py_compile) and verify canonical AAI motor
	$(PY) -m py_compile \
		pipelines/free_screener/*.py \
		.agents/skills/aai-screening-acciones/scripts/*.py
	$(PY) -c "import sys; sys.path.insert(0, '.agents/skills/aai-screening-acciones/scripts'); import motor_screening; assert hasattr(motor_screening, 'evaluate'); print('All Python modules compiled and canonical AAI motor verified.')"

.PHONY: clean
clean: ## Clear cache/, generated reports in outputs/, and exports in data/ (keeps .gitkeep)
	rm -rf cache
	find outputs -mindepth 1 ! -name '.gitkeep' -delete
	find data -mindepth 1 ! -name '.gitkeep' -delete
	@echo "Cleared cache/, outputs/, and data/"
