# CircuitSight

**Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic.**

CircuitSight is a seeded factory of schematic questions with proven answers. It draws electronics schematics, from a two-resistor loop to a 30-part board with transistors, an op-amp, a 7805 regulator and an ESP32, in four styles (clean, KiCad-like, hand-drawn, scanned). It asks engineering questions about them and proves every reference answer with two independent circuit solvers (ngspice as a third). Then it measures where multimodal models fail: **reading** the drawing (perception), **computing** from it (reasoning), or **reviewing** it for design faults.

Innodata AI Hackathon, Track 2: Visual Problem & Model Evaluation.

![An L5 board: 7805, transistor LED switches, ESP32 GPIO divider, test points across crossing wires](validation/samples/c0014-L0-D5.png)

*An L5 board (KiCad-like style). "The ESP32 GPIO pin tolerates at most 3.3 V. With the switches exactly as drawn, does the voltage at that pin exceed 3.3 V?" To answer it the model has to find the divider that feeds the pin, notice that it hangs off the regulator's +5V rail rather than the 9 V battery, and read two resistor values. The signal wire crosses other columns without a junction dot, which means "not connected".*

## Why it matters
AI tutors grade electronics homework, and engineers paste schematics into chatbots for review. A misread value, a reversed LED, a crossing read as a junction or a missed open switch means burned parts, a fried microcontroller pin and students learning the wrong thing. Schematics are dense line drawings where topology, tiny labels (`4k7`) and near-identical symbols decide the answer.

## What's in a task
Each `tasks/<task_id>/` holds `image.png` and `task.json`. The JSON has the question (which states every assumption), the reference answer and its tolerance, the full netlist, the layout and style, the solver evidence and the label-visibility evidence: everything needed to re-check the answer offline. The schema is [`task_schema.json`](task_schema.json).

- **15 skills in 3 categories:**
  - **Perception:** count parts, read a value, series/parallel, and **connectivity across crossing wires** (are test points TP1 and TP2 on the same net? a dot means a junction, no dot means no connection).
  - **Reasoning:** equivalent resistance, a current, which LEDs are lit, reversed LEDs, the **output voltage** of an op-amp or regulator, whether a **transistor switch** lights its LED.
  - **Design review:** an LED without its own resistor, an LED over 20 mA, a resistor over 0.25 W, a short across the battery, an **ESP32 GPIO pin above 3.3 V**.
- **5 tiers:** L1 2-3 parts → L4 9-12 parts → **L5 20-30-part boards** with rails drawn as net labels (9V / 12V / +5V / GND), crossings and mixed passive and active parts. Every tier appears in every drawing style.
- **Layout twins:** the same circuit redrawn (mirrored, columns permuted). The answer must not change.
- **Minimal pairs:** one switch, one value, one LED or **one junction dot** changed. The answer must change.
- **Official set:** seed 42, 160 circuits → **636 tasks** (233 perception, 241 reasoning, 162 design review), 278 distinct drawings, 90 twin groups, 58 minimal pairs (13 of them one-dot pairs). L3-L5 make up 63 % of tasks; 55 % of design-review answers are "no fault".

## Quick start (Docker)

```bash
docker build -t circuitsight .
docker run --rm circuitsight                                   # make demo: no API keys, no network needed
docker run --rm -p 8000:8000 circuitsight make app             # web app on http://localhost:8000
docker run --rm --env-file .env circuitsight make all          # full run with your own (free-tier) keys
```

`make demo` regenerates every task from the seed and checks that the regeneration is byte-identical. It runs all validation and mutation tests, then rebuilds the report and the web app from the **cached** model answers in `results/cache/`. It needs no API keys.

## Without Docker (Windows / macOS / Linux)

```bash
python -m venv .venv && .venv/Scripts/activate        # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m circuitsight generate --n 160 --seed 42     # tasks/
python -m circuitsight validate --solver-study 500    # validation/validation_report.md
python -m circuitsight mutate                         # validation/mutation_report.md
python -m circuitsight models check                   # probe every model with a key -> results/models_check.json
python -m circuitsight evaluate --models all          # throttled, cached, resumable; quota-limited models use samples
python -m circuitsight evaluate --models all --netlist    # text-vs-image control (150 tasks as a text netlist)
python -m circuitsight evaluate --models all --text-only  # no-image leak check (100 tasks)
python -m circuitsight report                         # results/ + docs/FINDINGS_NUMBERS.md
python -m circuitsight site                           # web app -> site/index.html (open in a browser)
python -m pytest -q tests                             # unit tests
```

Keys go in `.env`, which is gitignored; [`.env.example`](.env.example) lists the variable names. A model whose key is missing is skipped and logged.

## The web app
`python -m circuitsight site` (or `make app`) builds a static multi-page site that works offline. It has these pages: **Home**, **Generate** (one example per tier × style), **Explore** (filter every task), **Task detail** (image, question, verified answer, every model's reply, related twins and pairs), **Results** (every number with n and a 95 % CI), **Failure gallery** (wrong answers tagged by error type), **Human mode** (answer the seeded 40-task set yourself; the download goes to `results/human/`) and **Method**. Screenshots are in [`docs/screenshots/`](docs/screenshots/). A lighter single-file browser is in [`tools/viewer.html`](tools/viewer.html).

## Validation evidence (official set, seed 42)

| Check | Result |
|---|---|
| Solver A (numpy MNA) vs Solver B (sympy exact) on every accepted solvable circuit | 241/241 agree, drop rate 0 % |
| Solver agreement study, 500 fresh random circuits incl. transistor / op-amp / 7805 blocks | 432/432 solvable agree; 37/37 shorted sources confirmed |
| Solver C (ngspice 44.2, in Docker) vs Solver A | 227/227 benchmark netlists; 432/432 random circuits (135 with active parts) |
| Same checks inside Docker (Linux), no network, no keys | all pass; regeneration digest identical on both platforms; `make demo` reproduces every result (`validation/docker_run.log`, `validation/docker_demo.log`) |
| Stored answers re-derived offline two independent ways | 636/636 |
| Schema-valid tasks / image hashes | 636/636 / 636/636 |
| Images re-rendered from the netlist, byte-identical; every label visible, net labels paired | 278/278; 278/278 |
| Layout twins keep the answer / minimal pairs change it | 90/90 and 58/58 |
| Regenerate from seed → same SHA-256 manifest | identical (1273 files, digest `61f45bfc3c43b4d3`) |
| **Mutation tests:** corrupted answers caught / correct answers accepted | 1875/1875 / 1459/1459 |
| **Mutation tests:** altered images caught (erased / swapped / wrong labels, flipped switch, reversed LED, net labels → wires) | 250/250 |
| **Mutation tests:** injected solver bugs caught (when they change a result) | 499/499 |
| **Mutation tests:** bugs injected into the design rules D1-D5 caught | 129/129 |
| **Mutation tests:** tampered task files caught | 1272/1272 |

Details are in [`validation/`](validation/) and [`docs/BUILD_LOG.md`](docs/BUILD_LOG.md), which records every manual fix.

## Model results
Main model: Gemini 3.5 Flash-Lite (free tier). After the switch legibility audit every drawing with a switch was redrawn and re-asked; only answers on the final drawings count. Its daily quota covered **332 of 636 tasks** (all 221 without a switch, a seeded random 111 of the 415 with one); the rest resume from the cache when the quota resets. Both controls are complete. Three other free models answered small samples. Headlines (95 % CIs; details and example images in [`docs/FINDINGS.md`](docs/FINDINGS.md)):

- **Switch errors are the model's, not the drawing's.** On 111 switch tasks asked on both the old and the audited symbol: 67.6 % vs 66.7 %, paired change -0.9 pts [-7.2, 5.4]. "Ignored switch" is still the largest error tag.
- **Reversed LEDs are almost never spotted:** 18.8 % [0.0, 37.5] (n = 16), below the 42.9 % of a blind guess.
- **Boards break it.** 91.4 % on 2-3-part circuits, 60.0 % [43.3, 76.7] on 20-30-part boards.
- **Crossings without a dot are read as connections.** "Not connected" test points: 50.0 % [20.0, 80.0] (n = 10), against 85.7 % for connected ones.
- **Reasoning, not only reading.** Perception 89.3 %, reasoning 67.7 % (gap +21.7 pts [12.3, 31.1]); a text netlist instead of the image adds only +5.8 pts [-2.9, 14.5] (n = 69) on the tasks answered so far.
- **Not guessable.** Without the image: 32.0 %; with it: 82.8 % (n = 58 of the same 100 questions).

![Accuracy by difficulty tier](results/figures/accuracy_by_tier.png)

All models run on free tiers (**cost: ₹0**); the plan and its limits are in [`models.json`](models.json) and [`docs/TECHNICAL.md`](docs/TECHNICAL.md#6-evaluation-design). Findings, each with a number, a CI, n and an example image: [`docs/FINDINGS.md`](docs/FINDINGS.md). Every table: [`docs/FINDINGS_NUMBERS.md`](docs/FINDINGS_NUMBERS.md). Every answer: `results/per_task.csv` and the web app.

## Repo map
```
circuitsight/      netlist.py modules.py render.py layouts.py           circuit specs and drawing
                   solver_mna.py solver_sympy.py solver_spice.py        three solvers
                   questions.py design.py checker.py evidence.py        questions, rules, grading, evidence
                   factory.py validate.py validate_solvers.py mutate.py generation and validation
                   providers.py evaluate.py models_probe.py report.py   evaluation and report
                   human.py site.py site_assets/ viewer.py              human baseline, web app
tasks/             generated benchmark (image.png + task.json per task, manifest)
validation/        generation, validation, mutation, solver-agreement reports, samples/, docker_run.log
results/           raw answers, cache/, summary.json, per_task.csv, figures/, models_check.json, human/
docs/              TECHNICAL FINDINGS FINDINGS_NUMBERS BUILD_LOG DECK_CONTENT VIDEO_SCRIPT, screenshots/
tests/             pytest suite
tools/viewer.html  single-file offline task browser
```

## Declared tools and models
schemdraw (MIT), matplotlib, numpy, sympy, Pillow, jsonschema, requests, pytesseract/tesseract, ngspice (BSD), pytest. The models evaluated (all free tier) and the full list with licences are in [`docs/TECHNICAL.md`](docs/TECHNICAL.md#7-reused-components-and-tools-all-declared). The repo was built with the Claude Code coding agent.
