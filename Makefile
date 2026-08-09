# ProcureGraph — local commands mirror the CI quality gates.
.PHONY: canary demo demo-verify dev eval install lint seed test test-integration

dev:
	docker compose up --build

install:
	cd backend && uv sync

lint:
	cd backend && uv run ruff check src tests ../scripts
	cd backend && uv run ruff format --check src tests ../scripts
	cd backend && uv run mypy
	cd backend && uv run lint-imports

test:
	cd backend && uv run pytest

test-integration:
	cd backend && uv run pytest tests/integration

seed:
	cd backend && uv run python ../scripts/seed_demo.py

demo:
	cd backend && uv run python -m procuregraph.interfaces.cli.demo

demo-verify:
	cd backend && uv run python ../scripts/demo_verify.py

eval:
	@if [ -n "$(ROLE)" ]; then \
		cd backend && uv run python ../scripts/run_evals.py --role "$(ROLE)"; \
	else \
		cd backend && uv run python ../scripts/run_evals.py --all-roles; \
	fi

canary:
	cd backend && set -a && . ../.env && set +a && uv run python ../scripts/canary.py
