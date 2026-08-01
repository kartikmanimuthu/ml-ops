.PHONY: install lint format typecheck test check clean

install:
	python -m venv venv
	./venv/bin/pip install --upgrade pip
	./venv/bin/pip install -e ".[dev]"
	./venv/bin/pre-commit install

lint:
	ruff check .

format:
	ruff format .

typecheck:
	mypy llm_powerhouse tools

test:
	pytest -q

check: lint typecheck test

clean:
	find . -type d -name __pycache__ -prune -exec rm -rf {} +
	rm -rf .mypy_cache .ruff_cache .pytest_cache
