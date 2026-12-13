.PHONY: up down reset install install-dev lock lint format typecheck test test-api test-all coverage smoke loadtest

# --- run -------------------------------------------------------------------
up: .env
	docker compose up --build

.env:
	python3 -c 'import pathlib, secrets; pathlib.Path(".env").write_text("ADMIN_USERNAME=admin\nJWT_SECRET=%s\n" % secrets.token_urlsafe(32))'

down:
	docker compose down

reset:
	docker compose down -v

# --- develop ---------------------------------------------------------------
# Exact, hash-checked versions from the lock files.
install:
	pip install --require-hashes -r requirements.txt

install-dev:
	pip install --require-hashes -r requirements-dev.txt

# Regenerate the lock files after editing dependencies in pyproject.toml. Needs `uv`.
lock:
	uv pip compile pyproject.toml --universal --python-version 3.12 --generate-hashes -o requirements.txt
	uv pip compile pyproject.toml --extra dev --universal --python-version 3.12 --generate-hashes -o requirements-dev.txt

lint:
	ruff check .
	ruff format --check .

format:
	ruff check --fix .
	ruff format .

typecheck:
	mypy

# --- test ------------------------------------------------------------------
test:
	python -m pytest -m "not integration"

test-api:
	python -m pytest -m integration

test-all:
	python -m pytest

# Unit and integration tests with a coverage report: terminal, htmlcov/index.html, coverage.xml.
# Needs Postgres: docker compose up -d db
coverage:
	python -m pytest --cov --cov-report=term-missing --cov-report=html --cov-report=xml

# Needs the stack running: docker compose up -d
smoke:
	scripts/smoke.sh

# Needs the stack running and ADMIN_PASSWORD set to the admin password.
loadtest:
	python scripts/loadtest.py --workers 20 --processes 4 --duration 30
