PYTHON ?= python
PIP ?= pip
DIFF_HEAD ?= HEAD

.PHONY: install lint lint-fix format format-check typecheck test coverage diff-coverage quality security health plan-validate quality-gate audit release ci hooks-install hooks-check container-smoke

install:
	$(PIP) install -r requirements-dev.txt

lint:
	ruff check .

lint-fix:
	ruff check --fix .

format:
	ruff format .

format-check:
	ruff format --check .

typecheck:
	mypy src/apps/modular_accounting/application src/apps/api src/apps/extensions src/cli packages/provider-sdk/src/modular_accounting_provider_sdk tests

test:
	pytest --cov=src/apps --cov=src/plugins --cov=src/cli --cov=packages/provider-sdk/src/modular_accounting_provider_sdk --cov-report=term-missing --cov-fail-under=85

coverage: test

diff-coverage:
	test -n "$(BASE)" || (echo "BASE=<commit-or-ref> is required" >&2 && exit 1)
	$(PYTHON) -m pytest -o cache_dir=.pytest_cache_runtime --cov=src/apps --cov=src/plugins --cov=src/cli --cov=packages/provider-sdk/src/modular_accounting_provider_sdk --cov-branch --cov-report=json:coverage.json
	$(PYTHON) -m src.tools.diff_coverage coverage.json --base "$(BASE)" --head "$(DIFF_HEAD)" --config config/diff-coverage.toml --json-output diff-coverage.json --markdown-output diff-coverage.md

security:
	$(PYTHON) -m pip_audit --timeout 60 --require-hashes --disable-pip -r requirements-container.lock
	$(PYTHON) -m pip_audit --timeout 60 -r requirements-dev.txt

quality: lint format-check typecheck test security

ci: lint format-check typecheck test security

health:
	$(PYTHON) -m cli.macli health

quality-gate:
	$(PYTHON) -m src.tools.quality_gate

plan-validate:
	test -n "$(PLAN)" || (echo "PLAN=<path> is required" >&2 && exit 1)
	$(PYTHON) -m cli.macli inspect-plan --plan $(PLAN)

audit:
	$(PYTHON) -m tools.audit_metrics --format markdown --output docs/reports/audit-latest.md

release:
	$(PYTHON) -m tools.release_manager bump --part $${PART:-patch} --message "$${MESSAGE:-TODO: describe release}"

hooks-install:
	pre-commit install --config config/.pre-commit-config.yaml --install-hooks
	pre-commit install --config config/.pre-commit-config.yaml --hook-type commit-msg

hooks-check:
	pre-commit run --config config/.pre-commit-config.yaml --all-files

container-smoke:
	$(PYTHON) scripts/container_smoke.py
