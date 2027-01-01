.PHONY: install format lint types boundaries names test check

install:
	uv sync

format:
	uv run ruff format
	uv run ruff check --fix

lint:
	uv run ruff format --check
	uv run ruff check

types:
	uv run ty check

boundaries:
	uv run lint-imports

names:
	npx --yes @ls-lint/ls-lint@2.3.2

test:
	uv run pytest

check: lint types boundaries names test
