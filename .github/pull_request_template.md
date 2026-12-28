## Summary
<!-- Briefly describe what this PR changes and why -->

## Checklist
- [ ] Validated syntax with `uv run --no-sync python -m py_compile pipelines/free_screener/*.py .agents/skills/aai-screening-acciones/scripts/*.py scripts/market-fetch.py`
- [ ] Did not alter canonical scoring logic or thresholds in `.agents/skills/aai-screening-acciones/scripts/motor_screening.py`
- [ ] No sensitive files, local caches (`cache/`), or private data exports (`data/`, `outputs/`) committed
