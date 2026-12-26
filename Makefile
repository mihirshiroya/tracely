-include .env
export DATABASE_URL = postgresql://postgres:$(PG_PASSWORD)@127.0.0.1:55432/tracely_test
export XDG_CACHE_HOME=$(CURDIR)/.cache
export XDG_DATA_HOME=$(CURDIR)/.cache/data
export XDG_STATE_HOME=$(CURDIR)/.cache/state
export UV_CACHE_DIR=$(CURDIR)/.cache/uv
export PATH := $(CURDIR)/.venv/bin:$(CURDIR)/apps/web/node_modules/.bin:$(PATH)
.PHONY: setup migrate seed dev lint test reset-test-db generate spike
setup:
	@test -e .env || (umask 077 && echo PG_PASSWORD=$$(openssl rand -hex 24) > .env)
	uv sync --frozen
	pnpm install --frozen-lockfile
	docker compose up -d --wait db
migrate:
	python -m packages.db.manage migrate
seed:
	python -m packages.db.manage seed
dev:
	docker compose up -d
	curl -fsS --retry 12 --retry-connrefused http://localhost:8000/ready
	curl -fsS --retry 5 --retry-connrefused http://localhost:5173/
generate:
	python -c 'import json; from apps.api.main import app; print(json.dumps(app.openapi()))' > .cache/schema.json
	openapi-typescript .cache/schema.json -o apps/web/src/schema.ts
lint:
	ruff check apps packages tests
	mypy apps packages tests
	cd apps/web && tsc --noEmit
test:
	python -m pytest tests
	cd apps/web && vitest run && vite build
reset-test-db:
	python -m packages.db.manage reset
spike:
	python -m tests.spike
