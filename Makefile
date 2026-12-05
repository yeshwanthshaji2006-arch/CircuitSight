# CircuitSight - one command per pipeline stage.
# Windows without make: run the same `python -m circuitsight ...` lines shown below.
PY   ?= python
N    ?= 150
SEED ?= 42
LIMIT ?= 0

.PHONY: help all generate validate mutate evaluate leakcheck report samples demo smoke test clean

help:
	@echo "make generate  N=150 SEED=42   build tasks/ (images, questions, verified answers)"
	@echo "make validate                  schema, determinism, consistency, solver study -> validation/"
	@echo "make mutate                    mutation tests -> validation/mutation_report.md"
	@echo "make evaluate  [LIMIT=30]      query every model with a key set (cached) -> results/raw/"
	@echo "make leakcheck                 same questions WITHOUT images (text-only leak check)"
	@echo "make report                    metrics, CIs, figures, error gallery -> results/, docs/FINDINGS_NUMBERS.md"
	@echo "make all                       everything above"
	@echo "make demo                      offline: regenerate + validate + rebuild the report from cached answers (no keys)"
	@echo "make smoke                     30-task end-to-end run in a scratch folder"
	@echo "make test                      unit tests"

generate:
	$(PY) -m circuitsight generate --n $(N) --seed $(SEED)

validate:
	$(PY) -m circuitsight validate --solver-study 500

mutate:
	$(PY) -m circuitsight mutate

evaluate:
	$(PY) -m circuitsight evaluate --models all --limit $(LIMIT)

leakcheck:
	$(PY) -m circuitsight evaluate --models all --text-only --limit $(LIMIT)

report:
	$(PY) -m circuitsight report
	$(PY) -m circuitsight samples

all: generate validate mutate evaluate leakcheck report

demo: generate validate mutate
	$(PY) -m circuitsight evaluate --models all --offline
	$(PY) -m circuitsight evaluate --models all --offline --text-only
	$(PY) -m circuitsight report

smoke:
	$(PY) -m circuitsight generate --n 10 --seed $(SEED) --out /tmp/cs_smoke/tasks --report-dir /tmp/cs_smoke/validation
	$(PY) -m circuitsight validate --tasks /tmp/cs_smoke/tasks --out /tmp/cs_smoke/validation --skip-regen
	$(PY) -m circuitsight evaluate --tasks /tmp/cs_smoke/tasks --out /tmp/cs_smoke/results --limit 30
	$(PY) -m circuitsight report --tasks /tmp/cs_smoke/tasks --results /tmp/cs_smoke/results --docs /tmp/cs_smoke/docs

test:
	$(PY) -m pytest -q tests

clean:
	rm -rf /tmp/cs_smoke .pytest_cache
