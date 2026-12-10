PYTHON ?= python3
VENV := .venv
BIN := $(VENV)/bin

.PHONY: install test evaluate serve demo report architecture clean

install:
	$(PYTHON) -m venv $(VENV)
	$(BIN)/pip install --upgrade pip
	$(BIN)/pip install -e '.[dev]'

test:
	$(BIN)/pytest -q

demo:
	$(BIN)/vericlaim demo

validate:
	$(BIN)/vericlaim validate

evaluate:
	$(BIN)/python scripts/evaluate.py
	$(BIN)/python scripts/evaluate_vision_stress.py

architecture:
	$(BIN)/python scripts/build_architecture.py

report: architecture
	$(BIN)/python scripts/build_report.py

serve:
	$(BIN)/vericlaim serve --port 8000

clean:
	rm -rf $(VENV) vericlaim.egg-info .pytest_cache
