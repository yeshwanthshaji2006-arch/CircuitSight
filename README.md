# CircuitSight

**Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic.**

CircuitSight is a seeded factory of schematic questions with proven answers. It draws realistic electronic schematics (clean, KiCad-like, hand-drawn, scanned, with or without net labels), asks engineering questions about them, and proves every reference answer with two independent circuit solvers. It then measures where multimodal models fail: reading the drawing (perception), computing from it (reasoning), or reviewing it for design faults (design review).

Innodata AI Hackathon, Track 2: Visual Problem & Model Evaluation.

![sample](tasks/c0075-L0-D1/image.png)

Task `c0075-L0-D1` (KiCad-like style, net labels, L4): *"Every LED needs its own current-limiting resistor ... Which LEDs have no such resistor?"* → `D1`. D2 has R4 in its own branch. D1's branch holds only SW1, and R1-R3 are shared with D2, so they do not limit D1 alone. The same drawing also hides a design fault for question D4: SW3 is closed across the whole load, which shorts the battery (VCC to GND). The answer is proven by the wiring graph, the structure tree, and a solve with switches as 1 mΩ parts (9,000 A). R5 is a dangling distractor. Every fact needed is only in the picture.

## Why it matters
AI tutors grade electronics homework and engineers paste schematics into chatbots for review. A misread value, a reversed LED or a missed open switch means burned parts, dead boards, and students learning the wrong thing. Schematics are dense line drawings where topology, tiny labels (`4k7`) and near-identical symbols (LED vs diode, open vs closed switch) decide the answer.

## What's in a task
Each `tasks/<task_id>/` holds `image.png` and `task.json`. The JSON has the question, the reference answer and its tolerance, the full netlist, the layout and style, the solver evidence and the visibility evidence. That is everything needed to re-check the answer offline (schema: [`task_schema.json`](task_schema.json)).

- **11 skills in 3 families:** perception (component count, value reading, series/parallel topology), reasoning (equivalent resistance, current/voltage, LED on/off logic, reversed-LED fault), design review (LED without its own resistor, LED over 20 mA, resistor over 0.25 W, short across the battery)
- **4 difficulty tiers:** 2-3 → 9-12 parts, plus a dangling distractor at L4
- **Layout twins:** the same circuit redrawn; the answer must not change
- **Minimal pairs:** one switch, value or LED changed (or a resistor added); the answer or the design verdict must change
- **Drawing styles:** clean, KiCad-like (R1/SW1/BT1 + value), hand-drawn, scanned; net labels (VCC / GND / N1) in L3-L4
- **Official set:** seed 42, 140 circuits → **524 tasks** (129 design review), 232 unique images, 67 twin groups, 40 minimal pairs

## Quick start (Docker, 3 commands)

```bash
docker build -t circuitsight .
docker run --rm circuitsight                                         # make demo: no API keys needed
docker run --rm --env-file .env circuitsight make all                # full run with your keys
```

`make demo` regenerates every task from the seed, checks the regeneration is byte-identical, runs all validation and mutation tests, and rebuilds the report from **cached** model answers. It works with no API keys.

## Without Docker (Windows / macOS / Linux)

```bash
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m circuitsight generate --n 140 --seed 42   # tasks/
python -m circuitsight validate --solver-study 500  # validation/validation_report.md
python -m circuitsight mutate                       # validation/mutation_report.md
python -m circuitsight models --write              # verify model ids + image input (needs keys in .env)
python -m circuitsight evaluate --models all        # throttled, cached, resumable
python -m circuitsight evaluate --models all --text-only   # leak check on a seeded 100-task sample
python -m circuitsight report                       # results/ + docs/FINDINGS_NUMBERS.md
python -m pytest -q tests                           # 145 unit tests
python -m circuitsight viewer                       # viewer.html: browse every task + model answer offline
```

Quick smoke run: `python -m circuitsight evaluate --limit 30` evaluates only the first ~30 tasks (whole circuits, so twin and pair groups stay complete).

## Validation evidence (official set, seed 42)

| Check | Result |
|---|---|
| Solver A (numpy MNA) vs Solver B (sympy exact) on every solvable accepted circuit | 130/130 agree, drop rate 0 % |
| Shorted-source circuits (no DC solution): short proven by graph + tree + 1 mΩ solve | 13/13 |
| Solver agreement study on 500 fresh random circuits | 450/450 solvable agree; 50/50 shorted confirmed |
| Solver C (ngspice 44.2, in Docker) vs Solver A | 203/203 benchmark netlists; 450/450 random circuits |
| Textbook circuits, both solvers / design rules | 13/13 circuits / 18 rule cases |
| Label-visibility evidence gate (incl. every net label paired) | 140/140 circuits; 232/232 images on re-render |
| Stored answers re-derived offline two independent ways | 524/524 |
| Images re-rendered from the netlist, byte-identical | 232/232 (Windows and Linux/Docker) |
| Regenerate from seed → same SHA-256 manifest | identical (1049 files, digest `625033125c13af59`) on Windows **and** in Docker |
| `make demo` in Docker, clean state, `--network none`, no API keys | all checks pass, all mutations caught, report rebuilt from cache |
| Layout twins keep the answer / minimal pairs change it | 67/67 and 40/40 |
| **Mutation tests:** corrupted answers caught | 1627/1627 |
| **Mutation tests:** altered images caught (incl. erased net labels) | 224/224 |
| **Mutation tests:** injected solver bugs caught (when they change a result) | 349/349 |
| **Mutation tests:** bugs injected into design rules D1-D4 caught | 74/74 |
| **Mutation tests:** tampered task files caught | 1048/1048 |
| Text-only leak check (prior guesser vs chance) | 32.1 % vs 15.5 % overall (D questions are balanced near 50 % "no fault" by design); no template judged leaky |

Details: [`validation/`](validation/) and [`docs/BUILD_LOG.md`](docs/BUILD_LOG.md) (every manual fix).

## Model results
> **Zero-cost plan:** Gemini 3.8 Flash (Google free tier) and Qwen 3.8 27B (Groq free tier). Paid providers are optional. Requests are throttled to the free limits, and a run stopped by a daily quota resumes from the cache.
>
> **Verified free-tier limits (5 Dec 2026):** Gemini 3.8 Flash allows **20 requests/day**; Groq's Qwen 3.8 27B allows **200,000 tokens/day** (about 60-90 image questions). Neither can cover all 524 tasks in a day, so both run on a seeded **stratified sample** (15 tasks per skill, 165 tasks) and are reported as samples with confidence intervals.
>
> **Status:** partial. Final numbers are in [`docs/FINDINGS.md`](docs/FINDINGS.md) and [`docs/FINDINGS_NUMBERS.md`](docs/FINDINGS_NUMBERS.md) once the sample is complete. `results/cache/` is committed, so `make demo` rebuilds the report offline with no keys. Browse every task and model answer in `viewer.html` (`python -m circuitsight viewer`).

## Repo map
```
circuitsight/      netlist.py render.py layouts.py solver_mna.py solver_sympy.py solver_spice.py
                   questions.py checker.py evidence.py factory.py validate.py mutate.py
                   providers.py evaluate.py report.py viewer.py
tasks/             generated benchmark (image.png + task.json per task, manifest.json)
validation/        generation, validation, mutation and solver-agreement reports, samples/
results/           raw model answers, cache/, summary.json, per_task.csv, figures/, error_gallery.md
docs/              TECHNICAL.md FINDINGS.md FINDINGS_NUMBERS.md BUILD_LOG.md VIDEO_SCRIPT.md DECK_CONTENT.md
tests/             145 pytest tests
models.json        evaluated models (ids overridable by env var)
```

## Declared tools and models
schemdraw (MIT), matplotlib, numpy, sympy, Pillow, jsonschema, requests, pytesseract/tesseract, ngspice (BSD), pytest. Models: Gemini 3.8 Flash (free tier) and Qwen 3.8 27B via Groq (free tier); optional GPT, Claude, Qwen3-VL via OpenRouter (see [`models.json`](models.json)). Built with the Claude Code coding agent. Full list with licences: [`docs/TECHNICAL.md`](docs/TECHNICAL.md#7-reused-components-and-tools-all-declared).
