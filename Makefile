.PHONY: install lint test run docker

install:
	pip install -r requirements-dev.txt

lint:
	ruff check . && ruff format --check .

test:
	pytest -q

run:
	python -m app.main

docker:
	docker compose up -d --build
