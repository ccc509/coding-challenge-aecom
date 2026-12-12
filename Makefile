.PHONY: up down reset install test test-api

up:
	docker compose up --build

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
