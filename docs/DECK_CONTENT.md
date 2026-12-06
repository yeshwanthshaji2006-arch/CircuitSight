# Deck content (organiser's 11-slide template)

One slide per section. Bold lines are the on-slide text; bullets underneath are speaker notes or small print. Every number here comes from `validation/` or `results/summary.json`.

## 1. Team & problem statement
- Team: [names, college, roles]
- **Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic.**
- **Problem:** students and engineers paste schematics into AI assistants to explain, grade and review them. Fixed benchmarks cannot easily show, on fresh drawings with proven answers, whether the model reads the drawing or guesses. A misread value, a crossing read as a junction or a missed 3.3 V overvoltage means burned parts and fried microcontroller pins.

## 2. Idea
**A seeded factory of schematic questions with proven answers.** It draws circuits from a two-resistor loop up to 30-part boards with transistors, an op-amp, a 7805 and an ESP32. It asks 15 kinds of engineering questions and proves every answer with two independent solvers (ngspice as a third). Then it tells you where a model fails: **seeing** the circuit, **reasoning** about it, or **reviewing** it.
- Picture: an L5 board (`validation/samples/c0014-L0-D5.png`) next to a hand-drawn L2 circuit.

## 3. Opportunity / USP
- **Generator, not a fixed dataset.** Unlimited seeded circuits, so there is no contamination risk: a new seed is a test set no model has seen. Existing circuit benchmarks (AMSbench, ElectroVizQA, OmniSch, MMCircuitEval) are fixed, mostly hand-collected sets.
- **Physics-proven answers.** Exact rational solver = numpy MNA solver on 241/241 accepted circuits; ngspice confirms in Docker.
- **Controls that make scores meaningful:**
  - a text-vs-image control (same tasks, circuit given as a netlist), which isolates the cost of *reading* the drawing
  - a no-image leak check
  - layout twins and one-change minimal pairs, including a single junction dot
  - a human baseline mode
- **Solver-backed error tags:** "crossing read as junction", "ignored the switch", "read 4k7 as 47k".

## 4. Features
- **15 skills in 3 categories**, 5 tiers (L5 = 20-30-part boards), 11 circuit families including transistor LED switches, op-amp amplifiers, a 7805 regulator and an ESP32 GPIO divider.
- **4 drawing styles** (clean, KiCad-like, hand-drawn, scanned) in every tier; rails as net labels; signals crossing without dots; 3 value notations (`4.7kΩ`, `4k7`, `4700 Ω`).
- **Evidence gate:** every label a question needs is pixel-checked as visible.
- **Web app:** explore every task, see every model's reply, failure gallery, try it yourself in Human mode.
- **One command** reproduces everything with no keys (`make demo`).

## 5. Process flow
**Seed → circuit spec → netlist → Solver A + Solver B (must agree) → ambiguity guards → render (4 styles) → label-visibility gate → questions → twins and minimal pairs (re-solved) → tasks → validation + mutation tests → free-tier models (image / text netlist / no image, cached) → metrics with CIs → report + web app.**

## 6. Wireframe
- **Home:** pitch, key numbers, headline table (perception / reasoning / design review per model, with CIs).
- **Explore → Task detail:** schematic on the left; question, verified answer and every model's reply (correct / wrong + error tag) on the right; links to the same circuit redrawn and to its one-change twin.
- **Results:** overall accuracy, text-vs-image gap, missed faults vs false alarms, pair accuracy, figures; every number with n and a 95 % CI.
- **Human mode:** one schematic at a time, an answer box, progress bar, download of the answer file.
- Screenshots: `docs/screenshots/`.

## 7. Architecture diagram
```mermaid
flowchart LR
    S[seed] --> G[generator<br/>passive trees + active blocks] --> N[netlist]
    N --> A[Solver A numpy MNA] & B[Solver B sympy exact]
    N -.-> C[ngspice in Docker]
    A & B --> AG{agree + unambiguous?} -->|yes| R[renderer<br/>4 styles] --> EV{labels visible?} --> Q[15 skills + twins + pairs]
    Q --> T[(tasks)] --> V[validate + mutation tests]
    T --> E[evaluate: free-tier models<br/>image / netlist / no image, cached] --> RP[report: CIs, gaps, error tags] --> W[web app]
```

## 8. Technologies
Python 3.12, schemdraw, matplotlib, numpy, sympy, Pillow, jsonschema, requests, pytest, ngspice, tesseract OCR, Docker; a plain HTML/JS static web app. Models (free tiers): Google Gemini 3.5 Flash-Lite (full benchmark), Gemini 3.8 Flash, Gemma 4 31B and Qwen 3.8 27B on Groq (samples). Mistral and GitHub Models clients are implemented and unit-tested but could not be run (no free API budget / blocked network). Built with the Claude Code coding agent.

## 9. Cost
- **₹0.** Every tool is open source (MIT / BSD / Apache) and every model ran on a free tier; no billing was ever enabled.
- Generation of 636 tasks: about 5 minutes on a laptop; full validation: about 11 minutes.
- Free-tier limits are handled by throttling, a disk cache, resumable runs and seeded stratified samples for quota-limited models.

## 10. Deliverables
1. Runnable repo: Dockerfile + Makefile (`make demo` needs no keys, `make app` serves the web app)
2. Benchmark: `tasks/` (636 tasks), `validation/samples/` (20 inspected images)
3. Validation evidence: solver agreement, validation and mutation reports, ngspice run in Docker, leak check, build log of every manual fix
4. Results: `results/summary.json`, `per_task.csv`, figures, error gallery, `docs/FINDINGS.md`
5. Technical explanation `docs/TECHNICAL.md`; walkthrough video (script `docs/VIDEO_SCRIPT.md`)

## 11. Key results
- **Validation:** 636/636 answers re-derived two ways; 432/432 random circuits A = B; byte-identical regeneration; 1875/1875 corrupted answers and 250/250 doctored images caught.
- **Findings** (Gemini 3.5 Flash-Lite, free tier, all 636 tasks; 95 % CIs):
  1. **Reading the drawing costs about 20 points.** The same 150 tasks: 68.0 % from the image, 88.7 % from a text netlist; paired gap +20.7 pts [12.7, 28.7]. Same gap in Gemma 4 31B (+25.0 pts, n=36) and Qwen 3.8 27B (+42.9 pts, n=21).
  2. **Closed switches are read as open.** 60 of 174 wrong answers; only 14.3 % of real battery shorts reported (n = 7).
  3. **Crossings without a dot are read as connected.** "Not connected" test points: 35.0 % [15.0, 60.0] (n = 20), against 82.0 % for connected ones; overall equal to always answering YES.
  4. **Boards break it.** 88.4 % on 2-3-part circuits, 49.5 % [38.7, 60.2] on 20-30-part boards (n = 93).
- Picture: `c0001-L0-D4` (closed switch read as open, short missed) next to the text-vs-image figure.
