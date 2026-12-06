# CircuitSight - one command per pipeline stage.
# Windows without make: run the same `python -m circuitsight ...` lines shown below.
PY    ?= python
N     ?= 160
SEED  ?= 42
LIMIT ?= 0
PORT  ?= 8000

.PHONY: help all generate validate mutate models evaluate netlist leakcheck report site app demo smoke test clean

help:
	@echo "make generate  N=160 SEED=42   build tasks/ (images, questions, verified answers)"
	@echo "make validate                  schema, determinism, consistency, solver study -> validation/"
	@echo "make mutate                    mutation tests -> validation/mutation_report.md"
	@echo "make models                    probe every model with a key -> results/models_check.json"
	@echo "make evaluate  [LIMIT=30]      query every model with a key set (cached, free tiers) -> results/raw/"
	@echo "make netlist                   text-vs-image control: the 150-task sample as a text netlist"
	@echo "make leakcheck                 same questions WITHOUT images (no-image leak check)"
	@echo "make report                    metrics, CIs, figures, error gallery -> results/, docs/FINDINGS_NUMBERS.md"
	@echo "make site                      static web app -> site/index.html (open it in a browser)"
	@echo "make app       [PORT=8000]     build the site and serve it on http://localhost:PORT"
	@echo "make all                       everything above, in order"
	@echo "make demo                      offline, no keys: regenerate + validate + mutate + report/site from cached answers"
	@echo "make smoke                     tiny end-to-end run in a scratch folder"
	@echo "make test                      unit tests"

generate:
	$(PY) -m circuitsight generate --n $(N) --seed $(SEED)

validate:
	$(PY) -m circuitsight validate --solver-study 500

mutate:
	$(PY) -m circuitsight mutate

models:
	$(PY) -m circuitsight models check

evaluate:
	$(PY) -m circuitsight evaluate --models all --limit $(LIMIT)

netlist:
	$(PY) -m circuitsight evaluate --models all --netlist

leakcheck:
	$(PY) -m circuitsight evaluate --models all --text-only --limit $(LIMIT)

report:
	$(PY) -m circuitsight report
	$(PY) -m circuitsight samples

site:
	$(PY) -m circuitsight site

app: site
	@echo "serving site/ on http://localhost:$(PORT)  (Ctrl+C to stop)"
	$(PY) -m http.server $(PORT) --directory site

all: generate validate mutate models evaluate netlist leakcheck report site

demo: generate validate mutate
	$(PY) -m circuitsight evaluate --models all --offline
	$(PY) -m circuitsight evaluate --models all --offline --netlist
	$(PY) -m circuitsight evaluate --models all --offline --text-only
	$(PY) -m circuitsight report
	$(PY) -m circuitsight site

smoke:
	$(PY) -m circuitsight generate --n 10 --seed $(SEED) --out /tmp/cs_smoke/tasks --report-dir /tmp/cs_smoke/validation
	$(PY) -m circuitsight validate --tasks /tmp/cs_smoke/tasks --out /tmp/cs_smoke/validation --skip-regen
	$(PY) -m circuitsight evaluate --tasks /tmp/cs_smoke/tasks --out /tmp/cs_smoke/results --limit 30
	$(PY) -m circuitsight report --tasks /tmp/cs_smoke/tasks --results /tmp/cs_smoke/results --docs /tmp/cs_smoke/docs
	$(PY) -m circuitsight site --tasks /tmp/cs_smoke/tasks --results /tmp/cs_smoke/results --out /tmp/cs_smoke/site

test:
	$(PY) -m pytest -q tests

clean:
	rm -rf /tmp/cs_smoke .pytest_cache
