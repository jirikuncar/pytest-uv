# Run `make help` for the list of targets.

.PHONY: help
help:
	@awk -F':.*## ' '/^# --- /{gsub(/# --- | ---/, ""); printf "\n%s:\n", $$0} /^[a-z0-9-]+:.*## /{printf "  %-18s %s\n", $$1, $$2}' $(MAKEFILE_LIST)

# --- Development ---

.PHONY: sync
sync:  ## Install the project and the dev dependency group
	uv sync

.PHONY: hooks-install
hooks-install:  ## Install the pre-commit git hook
	uv run pre-commit install

.PHONY: lint
lint:  ## Run every pre-commit hook on all files
	uv run pre-commit run --all-files

# --- Testing ---

.PHONY: test
test:  ## Unit tests
	uv run pytest -m "not integration"

.PHONY: test-integration
test-integration:  ## Integration tests; needs uv and Python 3.12 and 3.13 (uv python install 3.12 3.13)
	timeout 600 uv run pytest -m integration -v
	timeout 300 uv run pytest tests/test_smoke_multiversion.py --python-versions=3.12,3.13 -v

.PHONY: test-all
test-all: test test-integration  ## Unit and integration tests

# --- Packaging ---

.PHONY: build
build:  ## Build the sdist and wheel, check their metadata and import the plugin from each
	rm -rf dist
	uv build --no-sources
	uvx twine@7.0.0 check --strict dist/*
	uv run --isolated --no-project --with dist/*.whl pytest --help | grep -q -- --python-versions
	uv run --isolated --no-project --with dist/*.tar.gz pytest --help | grep -q -- --python-versions

# --- Docs ---

.PHONY: docs
docs:  ## Build the docs site, strict via zensical.toml (output: site/)
	uvx --from zensical==0.1.5 zensical build --clean

.PHONY: docs-serve
docs-serve:  ## Serve the docs site with live reload
	uvx --from zensical==0.1.5 zensical serve
