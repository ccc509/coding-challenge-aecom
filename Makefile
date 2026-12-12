.PHONY: up down reset install test

up:
	docker compose up --build

down:
	docker compose down

reset:
	docker compose down -v

install:
	pip install .

test:
	python -m pytest
