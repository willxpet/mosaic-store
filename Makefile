.PHONY: check lint types imports test

check: lint types imports test

lint:
	uv run ruff check .

types:
	uv run mypy --strict src/

imports:
	uv run lint-imports

test:
	uv run pytest
