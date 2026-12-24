# Local workflow: make setup (once), then make check before every push.
VENV ?= .venv
PY   := $(VENV)/bin/python

.PHONY: setup build serve test check clean

setup:            ## create .venv and install build + dev dependencies
	python3 -m venv $(VENV)
	$(PY) -m pip install --quiet --upgrade pip
	$(PY) -m pip install --quiet -r requirements-dev.txt

build:            ## render the site into dist/
	$(PY) build.py

serve: build      ## build, then preview at http://localhost:8000
	$(PY) serve.py

test:             ## build into a temp dir and run the checks in tests/
	$(PY) -m pytest

check: test build ## what CI runs: tests, then a real build into dist/

clean:
	rm -rf dist .pytest_cache
