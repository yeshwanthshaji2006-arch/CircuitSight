# Idea deck content (organiser's 11-slide template)

## 1. Team & problem statement
- Team: [names, college, roles]
- **Pitch:** *Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic.*
- **Problem:** AI assistants are used to explain, grade and review electronic schematics. Existing circuit benchmarks are fixed, mostly hand-collected sets; they cannot tell you, on fresh unseen drawings with proven answers, whether a model reads the drawing or guesses. A misread value, a reversed LED or a missed short causes burned parts, failed boards and wrong grades.

## 2. Idea
**CircuitSight** is a seeded factory that draws realistic circuit schematics, asks engineering questions about them, and proves every answer with two independent circuit solvers. It then measures where vision models fail: *seeing* the circuit, *reasoning* about it, or *reviewing* it for design faults (missed faults vs false alarms).

## 3. Opportunity / USP
- Compared with circuit benchmarks such as AMSbench, ElectroVizQA, OmniSch and MMCircuitEval (fixed, mostly hand-collected sets): a **generator** with unlimited seeded circuits, physics-proven answers, controlled variation and no contamination risk (a new seed is a test set no model has seen).
- **Proven answers:** exact rational solver + independent numpy MNA solver must agree; ngspice confirms in Docker.
- **Three evaluation ideas combined:** perception→reasoning split on the same image; layout-invariance twins; minimal pairs (one switch, value or LED flipped).
- **Solver-backed error taxonomy:** each wrong answer is matched against counterfactual circuits ("ignored the switch", "read 4k7 as 47k").
- **Leak-proofed:** a text-only check found and fixed answer-prior leaks before evaluation.

## 4. Features
- 6 topology families (series, parallel, series-parallel, ladder, Wheatstone bridge, switch-LED), 4 difficulty tiers (2-12 parts) plus distractor parts
- 11 skills: count, read value, series/parallel, equivalent resistance, current/voltage, which LEDs are lit, which LED is backwards, plus design review: LED without its own resistor, LED over 20 mA, resistor over 0.25 W, short across the battery
- Variation: E12 values in 3 notations (`4.7kΩ`, `4k7`, `4700 Ω`), 3 fonts, line widths, hand-drawn, photocopy and KiCad-like styles, net labels (VCC / GND / N1), mirrored and reordered layouts
- Evidence gate: every label a question needs is visible (pixel-checked), with OCR re-read
- One command reproduces everything; cached model answers make the report reproducible without keys

## 5. Process flow
Seed → random circuit spec → netlist → Solver A + Solver B (must agree) → ambiguity gates → render PNG → visibility gate → questions (P + R per image) → twins and minimal pairs (re-solved) → tasks/ → validate + mutation tests → evaluate models (cached) → metrics, CIs, figures, error gallery.

## 6. Wireframe
- **CLI:** `make generate | validate | mutate | evaluate | report | demo`. Each prints a one-line PASS/FAIL per check.
- **Report page:** `README.md` headline table, then `results/figures/` (accuracy by skill / tier, perception→reasoning gap, twins and pairs), then `results/error_gallery.md` (image + question + reference + model answer + error tag).

## 7. Architecture diagram
```mermaid
flowchart LR
    S[seed] --> G[generator] --> N[netlist]
    N --> A[Solver A numpy MNA] & B[Solver B sympy exact]
    N -.-> C[ngspice]
    A & B --> AG{agree?} -->|yes| R[renderer schemdraw] --> EV{labels visible?} --> Q[questions + twins + pairs]
    Q --> T[(tasks)] --> V[validate + mutate]
    T --> E[evaluate: Gemini Flash, Groq Llama 4 / Qwen + cache] --> RP[report]
```

## 8. Technologies
Python 3.12, schemdraw, matplotlib, numpy, sympy, Pillow, jsonschema, requests, pytest, ngspice, tesseract OCR, Docker. Models (free tiers): Google Gemini Flash; Llama 4 and Qwen vision models on Groq. OpenAI / Anthropic / OpenRouter optional. Built with the Claude Code coding agent.

## 9. Cost
- All tools are open source (MIT/BSD/Apache).
- Generation and validation run on a laptop: about 1.5 min to generate the 479-task set and about 2.5 min to validate it, $0.
- Model evaluation: 479 tasks × 4 models + a text-only pass ≈ 3,800 calls, covered by event credits. Responses are cached, so re-runs cost nothing.

## 10. Deliverables
1. Runnable repo with Dockerfile and Makefile (`make demo` needs no keys)
2. Sample outputs: `tasks/` (479 tasks), `validation/samples/`, model results in `results/`
3. Validation evidence: solver agreement, validation report, mutation report, leak check, build log of every manual fix
4. Technical explanation: `docs/TECHNICAL.md`
5. Walkthrough demo video (script: `docs/VIDEO_SCRIPT.md`)

## 11. Key results
- Validation: 152/152 solver agreement, 500/500 random study, 479/479 answers re-derived offline, byte-identical regeneration, every mutation caught
- Baselines: random 14.2 %, best no-image guesser 22.3 %
- Model findings: [top 3 from FINDINGS.md after the evaluation run]
