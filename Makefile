.PHONY: up down reset install

up:
	docker compose up --build

down:
	docker compose down

reset:
	docker compose down -v

install:
	pip install .
