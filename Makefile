.DEFAULT_GOAL := help

# ==============================================================================
# StockLens Makefile — All configuration lives in .env (see .env.example)
# ==============================================================================

PY := uv run --no-sync python
SOURCE ?=
ifneq ($(strip $(SOURCE)),)
export SOURCE
endif

##@ Reports (generate & open in browser)

.PHONY: free
free: run-free ## Run Free Screener and open outputs/free-<ts>.html
	@LATEST="$$($(PY) -c 'from pathlib import Path; files = list(Path("outputs").glob("free-*.html")); print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	if [ -z "$$LATEST" ]; then echo "No Free report found in outputs/."; exit 1; fi; \
	echo "Opening $$LATEST"; \
	if command -v open >/dev/null 2>&1; then open "$$LATEST"; \
	elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$$LATEST"; \
	else echo "Open manually: $$LATEST"; fi

.PHONY: pro
pro: run-pro ## Run InvestingPro screener (SOURCE="https://..." or latest data/*.xlsx) and open
	@LATEST="$$($(PY) -c 'from pathlib import Path; files = [p for p in Path("outputs").glob("*.html") if not p.name.startswith(("free-", "compare-"))]; print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	if [ -z "$$LATEST" ]; then echo "No Pro report found in outputs/."; exit 1; fi; \
	echo "Opening $$LATEST"; \
	if command -v open >/dev/null 2>&1; then open "$$LATEST"; \
	elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$$LATEST"; \
	else echo "Open manually: $$LATEST"; fi

.PHONY: compare
compare: ## Combine latest Free & Pro runs side by side and open outputs/compare-<ts>.html
	$(PY) pipelines/free_screener/run_compare.py
	@LATEST="$$($(PY) -c 'from pathlib import Path; files = list(Path("outputs").glob("compare-*.html")); print(max(files, key=lambda p: p.stat().st_mtime) if files else "")')"; \
	if [ -z "$$LATEST" ]; then echo "No Compare report found in outputs/."; exit 1; fi; \
	echo "Opening $$LATEST"; \
	if command -v open >/dev/null 2>&1; then open "$$LATEST"; \
	elif command -v xdg-open >/dev/null 2>&1; then xdg-open "$$LATEST"; \
	else echo "Open manually: $$LATEST"; fi

##@ Generate Only (no browser)

.PHONY: run-free
run-free: ## Generate Free Screener HTML -> outputs/free-<ts>.html
	$(PY) pipelines/free_screener/run_free_screener.py

.PHONY: run-pro
run-pro: ## Generate InvestingPro HTML -> outputs/<source>.html
	$(PY) pipelines/free_screener/run_pro_screener.py

##@ Setup & Maintenance

.PHONY: help
help: ## Show this help message
	@echo ""
	@echo "StockLens — Quantitative Stock Screening (configure options in .env)"
	@echo "===================================================================="
	@awk 'BEGIN { FS = ":.*## " } \
		/^##@ / { printf "\n%s:\n", substr($$0, 5); next } \
		/^[a-zA-Z0-9_-]+:.*## / { printf "  make %-10s %s\n", $$1, $$2 }' $(MAKEFILE_LIST)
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
