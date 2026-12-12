.PHONY: up down reset install test test-api

up: .env
	docker compose up --build

.env:
	python3 -c 'import pathlib, secrets; pathlib.Path(".env").write_text("ADMIN_USERNAME=admin\nJWT_SECRET=%s\n" % secrets.token_urlsafe(32))'

down:
	docker compose down

reset:
	docker compose down -v

install:
	pip install .

test:
	python -m pytest -m "not integration"

test-api:
	python -m pytest -m integration
