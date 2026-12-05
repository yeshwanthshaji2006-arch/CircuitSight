# CircuitSight

**Do vision-language models really *read* a circuit schematic, or do they guess?**

CircuitSight is a seeded factory for that question. It draws realistic electronic schematics, asks engineering questions about them, and proves every reference answer with two independent circuit solvers. It then measures where frontier multimodal models fail: reading the drawing (perception) or computing from it (reasoning).

Innodata AI Hackathon, Track 2: Visual Problem & Model Evaluation.

![sample](validation/samples/c0006-L0-P3.png)

Task `c0006-L0-R3`: *"With the switches exactly as drawn, which LEDs are lit?"* → `D1`. D2 is drawn backwards, so it never conducts. D1's branch carries (5 V − 2 V) / (330+270+120+120) Ω = 3.6 mA > 1 mA. Every fact needed is only in the picture.

## Why it matters
AI tutors grade electronics homework and engineers paste schematics into chatbots for review. A misread value, a reversed LED or a missed open switch means burned parts, dead boards, and students learning the wrong thing. Schematics are dense line drawings where topology, tiny labels (`4k7`) and near-identical symbols (LED vs diode, open vs closed switch) decide the answer.

## What's in a task
Each `tasks/<task_id>/` holds `image.png` and `task.json`. The JSON has the question, the reference answer and its tolerance, the full netlist, the layout and style, the solver evidence and the visibility evidence. That is everything needed to re-check the answer offline (schema: [`task_schema.json`](task_schema.json)).

- **7 skills:** component count, value reading, series/parallel topology, equivalent resistance, current/voltage, LED on/off logic, reversed-LED fault spotting
- **4 difficulty tiers:** 2-3 → 9-12 parts, plus a dangling distractor at L4
- **Layout twins:** the same circuit redrawn; the answer must not change
- **Minimal pairs:** one switch, value or LED changed; the answer must change
- **Official set:** seed 42, 150 circuits → **479 tasks**, 259 unique images

## Quick start (Docker, 3 commands)

```bash
docker build -t circuitsight .
docker run --rm -v "$PWD/out:/app/out" circuitsight make demo        # no API keys needed
docker run --rm --env-file .env circuitsight make all                # full run with your keys
```

`make demo` regenerates every task from the seed, checks the regeneration is byte-identical, runs all validation and mutation tests, and rebuilds the report from **cached** model answers. It works with no API keys.

## Without Docker (Windows / macOS / Linux)

```bash
python -m venv .venv && .venv/Scripts/activate      # Linux/macOS: source .venv/bin/activate
pip install -r requirements.txt
python -m circuitsight generate --n 150 --seed 42   # tasks/
python -m circuitsight validate --solver-study 500  # validation/validation_report.md
python -m circuitsight mutate                       # validation/mutation_report.md
python -m circuitsight models --write              # verify model ids + image input (needs keys in .env)
python -m circuitsight evaluate --models all        # throttled, cached, resumable
python -m circuitsight evaluate --models all --text-only   # leak check on a seeded 100-task sample
python -m circuitsight report                       # results/ + docs/FINDINGS_NUMBERS.md
python -m pytest -q tests                           # 93 unit tests
```

Quick smoke run: `python -m circuitsight evaluate --limit 30` evaluates only the first ~30 tasks (whole circuits, so twin and pair groups stay complete).

## Validation evidence (official set, seed 42)

| Check | Result |
|---|---|
| Solver A (numpy MNA) vs Solver B (sympy exact) on every accepted circuit | 152/152 agree, drop rate 0 % |
| Solver agreement study on 500 fresh random circuits | 500/500 |
| Textbook circuits, both solvers | 13/13 hand-calculated circuits |
| Label-visibility evidence gate | 150/150 circuits pass |
| Stored answers re-derived offline by both solvers | 479/479 |
| Images re-rendered from the netlist, byte-identical | 259/259 |
| Regenerate from seed → same SHA-256 manifest | identical (959 files) |
| Layout twins keep the answer / minimal pairs change it | 70/70 and 39/39 |
| **Mutation tests:** corrupted answers caught | 1718/1718 |
| **Mutation tests:** altered images caught | 221/221 |
| **Mutation tests:** injected solver bugs caught (when they change a result) | 422/422 |
| **Mutation tests:** tampered task files caught | 958/958 |
| Text-only leak check (prior guesser vs chance) | 22.3 % vs 14.2 %; no template judged leaky |

Details: [`validation/`](validation/) and [`docs/BUILD_LOG.md`](docs/BUILD_LOG.md) (every manual fix).

## Model results
> **Zero-cost plan:** Gemini Flash (free tier) as the frontier model, plus Llama 4 Scout and Qwen 3.6 27B on Groq's free tier. Paid providers are optional. Requests are throttled to the free limits, and a run stopped by a daily quota resumes from the cache.
>
> **Status:** the evaluation harness is complete and tested, but model runs are pending API keys. Currently `results/` holds the two offline baselines (random 14.2 %, answer-prior 22.3 %). After `make evaluate leakcheck report` with keys, `docs/FINDINGS_NUMBERS.md` and `results/` hold every number. Then commit `results/cache/` so `make demo` reproduces the report offline.

## Repo map
```
circuitsight/      netlist.py render.py layouts.py solver_mna.py solver_sympy.py solver_spice.py
                   questions.py checker.py evidence.py factory.py validate.py mutate.py
                   providers.py evaluate.py report.py
tasks/             generated benchmark (image.png + task.json per task, manifest.json)
validation/        generation, validation, mutation and solver-agreement reports, samples/
results/           raw model answers, cache/, summary.json, per_task.csv, figures/, error_gallery.md
docs/              TECHNICAL.md FINDINGS.md FINDINGS_NUMBERS.md BUILD_LOG.md VIDEO_SCRIPT.md DECK_CONTENT.md
tests/             93 pytest tests
models.json        evaluated models (ids overridable by env var)
```

## Declared tools and models
schemdraw (MIT), matplotlib, numpy, sympy, Pillow, jsonschema, requests, pytesseract/tesseract, ngspice (BSD), pytest. Models: Gemini Flash (free tier), Llama 4 Scout and Qwen 3.6 27B via Groq (free tier); optional GPT, Claude, Qwen3-VL via OpenRouter (see [`models.json`](models.json)). Built with the Claude Code coding agent. Full list with licences: [`docs/TECHNICAL.md`](docs/TECHNICAL.md#7-reused-components-and-tools-all-declared).
