# CircuitSight - technical explanation

*Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic.*

## 1. The problem and why it matters

**Application.** AI tutors already explain and grade electronics homework. Engineers paste schematics into chat assistants for design review, and "schematic copilots" are being sold for PCB and design review. All of these assume the model can *read* a schematic: which part connects to what, what value each part has, which way a diode points, and whether a switch is open.

**Why errors matter.** A misread schematic has concrete costs. A resistor read as 470 Ω instead of 4.7 kΩ means 10× the current and burned parts. A reversed LED or a missed open switch means a board that "doesn't work" for reasons the assistant cannot explain. A wrong series/parallel call makes every calculation after it wrong. In education the student learns the wrong rule, and an automated grader marks correct work wrong.

**Why schematics are a hard visual family.** They are dense line drawings where *topology* carries the meaning. Small text labels carry values in several notations (`4k7`, `4.7kΩ`, `4700 Ω`). Symbols differ by tiny details (LED vs diode = two little arrows; open vs closed switch = a few pixels of blade). The same circuit can be drawn in many layouts. A model can also guess plausible-looking numbers without reading anything, which is why reference answers must be exact and independently verified.

## 2. Pipeline

```mermaid
flowchart LR
    S[seed] --> G[netlist.py<br/>random circuit spec]
    G --> N[netlist]
    N --> A[Solver A<br/>numpy MNA]
    N --> B[Solver B<br/>sympy exact]
    N -.-> C[Solver C<br/>ngspice, in Docker]
    A & B --> AG{A = B?}
    AG -- no --> X[drop + log]
    AG -- yes --> AM{ambiguity checks<br/>LED near 1 mA, orientation}
    AM --> R[render.py<br/>schemdraw PNG + label boxes<br/>clean / KiCad / sketch / scan, net labels]
    R --> EV{evidence:<br/>labels visible?}
    EV --> Q[questions.py<br/>11 skills: P, R, D]
    Q --> TW[layout twins<br/>answers must match]
    Q --> MP[minimal pairs<br/>answers must differ]
    TW & MP --> T[(tasks/<id>/task.json + image.png)]
    T --> V[validate.py / mutate.py]
    T --> E[evaluate.py<br/>Gemini Flash, Groq Llama 4 / Qwen<br/>throttled, disk cache]
    E --> RP[report.py<br/>metrics, CIs, figures, gallery]
```

| Module | Role |
|---|---|
| `netlist.py` | Seeded random circuit generator. Six topology families (series, parallel, series-parallel, ladder, Wheatstone bridge, switch-LED branches), 4 difficulty tiers, E12 values, three value notations, optional reversed LEDs/diodes, distractor stub (L4), design faults (LED branch without its own resistor, bypass switches that can short the source, low-ohm parts that overheat). |
| `design.py` | Design-review rules D1-D4, each derived twice by separately written code (see section 3). |
| `solver_mna.py` | **Solver A.** Modified Nodal Analysis in float64. Closed switches and ON diodes are MNA voltage sources. Ideal-diode states are found by iteration, with enumeration as fallback. |
| `solver_sympy.py` | **Solver B.** Written separately: exact rational arithmetic (sympy). Closed switches merge nodes (union-find) instead of adding sources. The battery fixes node voltages. *Every* diode-state combination is tried and exactly one must be self-consistent. |
| `solver_spice.py` | **Solver C.** Exports a SPICE deck and runs ngspice in batch mode. A near-ideal diode (N=0.002) plus a Vf source approximates the fixed-drop model, so it is compared at 2 % tolerance. External cross-check only. |
| `render.py`, `layouts.py` | Own box-layout engine; schemdraw draws each part at explicit coordinates. Returns the PNG and the pixel bounding box of every label. Layout twins reorder commutative parts and mirror the drawing. Optional net-label drawing (wires replaced by matching VCC / GND / N1 labels) and a KiCad-like style. |
| `questions.py` | 11 skills (perception, reasoning, design review), strict answer formats, answer functions of (spec, netlist, solver output). |
| `checker.py` | Tolerant parser + grader. |
| `evidence.py` | Label visibility gate (incl. every net label and its matching partner), optional OCR, image-netlist consistency diff. |
| `factory.py` | Orchestrates generation, gates, balancing, twins, minimal pairs; writes tasks + SHA-256 manifest. |
| `validate.py`, `mutate.py`, `validate_solvers.py` | Validation evidence. |
| `providers.py`, `evaluate.py`, `report.py` | Model evaluation and reporting. |

## 3. Task design

### Skills (11) and answer formats

| Skill | Example | Format | Grading |
|---|---|---|---|
| P1 component count | "How many switches are drawn in the closed position?" | integer | exact |
| P2 value reading | "What is the resistance of R3, in ohms?" | number | exact |
| P3 topology | "Are R2 and R4 in series, in parallel, or neither?" | enum | exact |
| R1 equivalent resistance | "Total resistance seen by the battery?" (resistive circuits only) | number | ±1 % |
| R2 current / voltage | "Magnitude of the current through R1, in mA?" | number | ±2 % (abs floor 0.01 mA / 0.01 V) |
| R3 LED logic state | "With the switches as drawn, which LEDs are lit?" | label set / NONE | exact set |
| R4 fault spotting | "Which LEDs are connected backwards?" | label set / NONE | exact set |
| D1 LED without current-limiting resistor | "Which LEDs have no resistor wired in series with that LED alone? Ignore switch positions." | label set / NONE | exact set |
| D2 LED over-current | "Every LED is rated 20 mA. With the switches as drawn, which LEDs carry more than 20 mA?" | label set / NONE | exact set |
| D3 resistor over-power | "Every resistor is rated 0.25 W. Which resistors dissipate more than 0.25 W?" | resistor label set / NONE | exact set |
| D4 short across the source | "With the switches as drawn, is there a path of only wires and closed switches between the battery terminals?" | YES / NO | exact |

P = perception (reading the drawing), R = reasoning (computing from it), D = design review (finding a rule violation, the job a "schematic copilot" is sold for). Every circuit gets up to one question of each kind on the same image. This lets us measure reasoning accuracy *given* that perception on that image was right or wrong, and report the perception→reasoning gap as the headline.

**Design review (D1-D4).** The ratings are stated in the question text, so the verdict is a pure function of the drawn circuit. Answers are strict: a sorted label set or `NONE` (D1-D3), `YES`/`NO` (D4), graded by exact match. Each rule is derived twice by separately written code, and the factory only asks a D question when both agree:

| Rule | Primary derivation (reference answer) | Independent derivation (validation) |
|---|---|---|
| D1 | wiring graph: parts joined by a node of degree 2 carry the same current; an LED is protected iff a resistor is in its same-current class | structure tree: protected iff a resistor is a sibling in the LED's series string |
| D2 | Solver B currents (amps) against 0.020 A | Solver A currents converted to mA against 20 |
| D3 | P = abs(I x V) from Solver B | P = V^2 / R from Solver A's voltage drop only |
| D4 | union-find over closed switches: battery terminals in one set? | structure tree: is the whole load a zero-ohm path? Plus an electrical check: supply current with closed switches as 1 mOhm parts must exceed 10 A |

A shorted source has no finite DC solution, so for those circuits (D4 = YES) the two exact solvers are not run. Only perception, D1 and D4 questions are asked, and the short is proven by the three methods above. D2 and D3 are not asked when any part is within ±15 % of its rating (17-23 mA, 0.21-0.29 W), so no verdict hinges on rounding. The factory keeps each D template's "no fault" share between about 40 % and 60 %, so "always answer NONE" scores about 50 % by design. That is why the report gives the **missed-fault rate** (a real fault not reported) and the **false-alarm rate** (a fault invented on a clean circuit) separately, not only accuracy. Minimal pairs include D questions: one change (flip a switch, change a value, reverse an LED, or give a bare LED its own resistor) must flip the verdict.

Every reasoning and design question states the component model in its text: ideal wires; closed switch = wire, open = break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; a plain diode drops 0.7 V. The answer is then unambiguous and does not depend on any "typical" LED assumption.

### Why each task needs the image
Questions name parts (`R3`) but never give values, topology, switch states or orientation. All of that is only in the picture. This is measured, not assumed: the **text-only leak check** (section 6) answers every question without the image.

### Variation strategy (meaningful variation, not rewording)

| Knob | Values |
|---|---|
| Topology | 6 families; nested series/parallel up to depth 3; bridges; ladders |
| Size / tier | L1 2-3 parts, L2 4-5, L3 6-8, L4 9-12 (+ dangling distractor resistor in 60 % of L4) |
| Values | E12 series: 100 Ω-47 kΩ (resistive), 22 Ω-1 kΩ in 35 % of resistive circuits ("low-ohm", so some parts exceed 0.25 W), 33 Ω-1 kΩ in LED circuits (so some LEDs exceed 20 mA); battery 5/6/9/12 V |
| Value notation | `4.7kΩ` / `4k7` (IEC RKM) / `4700 Ω`; one per circuit at L1-L2, mixed within a circuit at L3-L4 |
| Parts | resistors, LEDs, plain diodes, SPST switches (open/closed), battery, ground, junction dots |
| Faults | LEDs/diodes drawn backwards; LED branch without its own resistor (50 % of switch-LED circuits, resistor moved upstream); bypass switch across the whole load or one resistor (30 % of L2-L4 circuits; closed across the load = short across the source) |
| Layout | branch order, series order, mirrored drawing (battery right), spacing, element length |
| Style | 3 fonts (DejaVu Sans/Serif/Mono), 3 line widths, 3 font sizes; 15 % hand-drawn (path sketch); 12 % photocopy (blur, grey tone, grain); 20 % **KiCad-like** (thin 1-px lines, green wires, maroon symbols, small teal sans-serif text, reference designators R1/D1/SW1/BT1 with the value on a second line) |
| Net labels | 45 % of L3/L4 circuits: the battery is drawn on its own with VCC / GND symbols, the load starts at a VCC flag and ends at a GND symbol, and in 60 % of those the load is split over two rows joined by a matching `N1` pair. The netlist is unchanged (it is built from the spec, not the drawing); every net label must be visible and have its partner |
| Twins | 20 % of circuits redrawn in 2 extra layouts; the same question must keep the same answer |
| Minimal pairs | 30 % of circuits get one tiny visual change (flip one switch / change one value / reverse one LED / add a resistor to a bare LED) that must change the answer of the reasoning or the design-review question |

## 4. How reference answers are established and validated

The model under evaluation never sees or influences the reference answers:

1. **Source of truth = the netlist.** The image is *rendered from* it and the answer is *computed from* it.
2. **Two independent solvers must agree** on every resistor and diode current, the supply current, and every diode ON/OFF state (relative 1e-6). A disagreement drops the circuit and is logged. Result: 152/152 attempted circuits agreed for the official set, and 500/500 in a separate random study (`validation/solver_agreement.md`).
3. **The stored answer comes from exact rational arithmetic** (Solver B), so it is identical on every machine.
4. **Ambiguity gates.** Circuits are rejected when an LED's current is between 0.5 and 2 mA (too close to the 1 mA "lit" threshold). They are also rejected when the solved voltages contradict the drawn LED orientation (independent electrical check of the R4 ground truth). Topology questions are asked only when the graph and tree definitions agree.
5. **Evidence gate.** Every label (component names, values, net labels) must be rendered inside the canvas, not overlap another label, and be at least 12 px tall, and every net label must have a matching partner. This is checked on matplotlib's real pixel boxes. OCR re-reads names in Docker (reported, non-gating).
6. **Twins and pairs are solver-checked.** Each twin layout is re-converted to a netlist and re-solved; its answer must equal the base answer. Each minimal-pair variant must change the answer by more than 5× the tolerance.
7. **Offline re-check.** `make validate` re-derives every stored answer from the stored netlist two independent ways (Solver A + independent rule code, Solver B + primary rule code; graph + tree for shorted sources), re-renders every image and compares it byte for byte, validates `task_schema.json`, and regenerates the whole set from the seed to compare a SHA-256 manifest.
8. **Mutation testing** proves those checks can fail: corrupted answers, altered images (including erased net labels and net labels swapped back to wires), injected solver bugs, tampered task files and plausible bugs injected into each design rule (e.g. comparing LED current in amps, forgetting the square in I²R, ignoring switch positions in the short check) are all caught (`validation/mutation_report.md`).

## 5. Assumptions

- DC steady state, ideal components (stated in each question). Batteries are ideal sources.
- Ideal diode with fixed drop: LED 2.0 V, diode 0.7 V; LED lit iff forward current > 1 mA.
- Numerical device: OFF diodes and open switches carry a 1 GΩ leakage resistor (keeps every node defined). Currents below 1 µA come only from this device and are reported as 0.
- "Series" = the two parts lie on one unbranched chain (every node between them joins exactly two parts); "parallel" = they share both nodes. Dangling parts are ignored.
- A dangling distractor resistor is counted in "how many resistors are drawn" (the question says so) but carries no current.
- Design ratings: LED 20 mA, resistor 0.25 W (stated in the question). "Own current-limiting resistor" = a resistor that always carries the same current as that LED (same series string), independent of switch positions. A short across the source = a path of wires and closed switches only.

## 6. Evaluation design

- **Models (zero-cost plan):** the team had no paid API credits, so we evaluate on **free tiers**:
  - **Gemini Flash** (Google, free tier): the frontier model. `python -m circuitsight models --write` lists the models the key can see, keeps "flash" models that support generateContent, and probes them newest first with one tiny image request. It picks the first that answers, falling back to Flash-Lite if no full Flash model is free on the key.
  - **Llama 4 Scout 17B** and **Qwen 3.6 27B** on **Groq** (free tier, open-weights vision models, OpenAI-compatible API). The same command checks both IDs against Groq's `/models` endpoint and sends one test image. If either is missing or cannot take images, **Llama 4 Maverick 17B** replaces it.
  - OpenAI, Anthropic and OpenRouter clients are implemented and tested but **optional**: skipped when no key is present.
  - *Why free tiers:* the deliverable must be reproducible by a student team at zero cost. Free-tier models also represent what most students and hobbyists actually paste schematics into. *Limitation:* these are not the strongest models of each provider, so results bound "what free assistants can do", not the state of the art.
- **Staying inside free limits:** each model is capped at its `rpm` from `models.json` (25/min for Groq, 5/min for Gemini Flash; both at or below the published free limits). Requests to one model are sequential. `x-ratelimit-remaining/reset` headers are honoured. A 429 is waited out (`retry-after`, Gemini `retryDelay`, or exponential 15 s→5 min), never retried in a tight loop. A **daily** quota error stops that model cleanly, and the next run resumes from the disk cache. Circuits are processed in a seeded random order, so a run cut short by a quota is still an unbiased sample with complete twin and pair groups. The report shows each model's coverage and a head-to-head on the tasks all models answered.
- Fixed system prompt + question, temperature 0 (dropped automatically for models that reject it), responses cached on disk by (model id, prompt version, question, render inputs, mode).
- Metrics: **headline = perception→reasoning gap** (perception accuracy minus reasoning accuracy, bootstrap CI of the difference; also reasoning accuracy conditioned on the same-image perception answer); **design review: missed-fault rate and false-alarm rate** separately; accuracy per model × skill × tier × style (clean / KiCad / sketch / scan) and with vs without net labels (compared within L3-L4, where net labels occur), all with 95 % bootstrap CIs; layout consistency; minimal-pair sensitivity; format failure rate; error taxonomy.
- **Quota-limited models:** when a model's daily free quota cannot cover all tasks, it runs on a seeded **stratified sample with the same number of tasks per skill** (`evaluate --stratified N`), reported as a sample with confidence intervals and compared head-to-head with the other models on exactly those tasks.
- **Error taxonomy is solver-backed.** At generation time we also solve *counterfactual* circuits: all switches closed/open or one flipped, LEDs un-reversed, each resistor misread ×10 or ÷10, stub treated as connected. Each wrong numeric answer is matched against these alternative answers. That is how an error is tagged "ignored switch", "misread value", "missed orientation" or "used distractor"; remaining near-misses are "arithmetic slip".
- **Leak check:** the same questions without images on a **seeded random sample of 100 base-drawing tasks** (to save free quota), for every model with a key. It is compared with the same model *with* the image on the same 100 tasks, and with the `baseline-prior` guesser on all tasks.

## 7. Reused components and tools (all declared)

| Component | Use | Licence |
|---|---|---|
| Python 3.12 | runtime | PSF |
| schemdraw 0.23 | drawing circuit symbols | MIT |
| matplotlib 3.11 | rendering backend, charts | matplotlib (BSD-style) |
| numpy 2.5 | Solver A linear algebra | BSD-3 |
| sympy 1.14 | Solver B exact arithmetic | BSD-3 |
| Pillow 13 | PNG writing, scan effect, mutations | MIT-CMU (HPND) |
| jsonschema 4.26 | task schema validation | MIT |
| requests 2.34 | provider REST calls | Apache-2.0 |
| pytesseract 0.3 + tesseract-ocr | OCR evidence check (Docker) | Apache-2.0 |
| ngspice (Debian package) | Solver C | BSD-3 (plus some modified-BSD parts) |
| pytest 9 | unit tests | MIT |
| DejaVu fonts (bundled with matplotlib) | label text | Bitstream Vera / public domain |
| Claude Code (Anthropic) | coding agent used to build the repo | - |
| Evaluated models | Gemini Flash (Google, free tier); Llama 4 Scout / Maverick (Meta) and Qwen 3.6 27B (Alibaba) served by Groq (free tier); optional GPT, Claude, Qwen3-VL via OpenRouter | provider terms; Llama 4 Community Licence, Apache-2.0 (Qwen) |

No task needs network access at grading time. No credentials are stored in the repo.

## 8. Design decisions worth defending

- **Why not use ngspice as the gate?** It is an external binary whose presence differs between machines. Gating on it would make the benchmark machine-dependent. Two in-repo solvers built on different algorithms and number systems gate acceptance, and ngspice confirms in Docker.
- **Why exact arithmetic for answers?** Byte-identical tasks across machines. Float answers can differ in the last bit between BLAS builds.
- **Why our own layout engine instead of auto-placement?** We need the drawing to be deterministic, to place labels where they don't collide, and to know where every label is (evidence check, mutation localisation).
- **Why a tolerant parser?** We measure circuit understanding, not formatting. Unit conversions (`0.0045 A` → 4.5 mA) are logged in `note`, and unparseable output counts as a format failure, reported separately.
- **Why cap answer shares?** Without it, "NONE" was right ~70 % of the time for the reversed-LED question. A model could look competent without opening the image.
- **Why balance design verdicts at 40-60 % and report two error rates?** A reviewer that never flags anything is useless, and so is one that flags everything. A balanced set makes both failure modes visible, and missed faults (the dangerous one) are reported separately from false alarms.

## 9. Related work

Several recent benchmarks test multimodal models on circuits. They are valuable, and CircuitSight is built to complement them rather than replace them:

| Benchmark | What it is | How CircuitSight differs |
|---|---|---|
| **AMSbench** (Shi et al., arXiv 2505.24138, 2025) | About 8,000 questions on analog/mixed-signal circuits: schematic perception (e.g. netlist extraction), circuit analysis and design, collected from textbooks, papers and real designs | Fixed set of mostly collected material, fixed difficulty. CircuitSight generates unlimited circuits from a seed, with answers proven by two independent solvers and controlled variation of one factor at a time |
| **ElectroVizQA** (Meshram et al., arXiv 2412.00102, 2024) | 626 hand-annotated digital-electronics questions (Karnaugh maps, truth tables, combinational logic), some drawn with schemdraw | Hand-written questions and answers in a fixed set; CircuitSight's questions and answers are produced and checked by code, and new unseen sets can be generated at any time |
| **OmniSch** (arXiv 2604.00270, 2026) | 1,854 real-world PCB schematics with dense annotations of symbols, pins and net graphs; grounding, topology and layout-to-graph tasks | Real industrial drawings with human annotation, so very realistic but fixed and costly to extend; CircuitSight trades realism for exact, physics-checked answers and controlled variation (twins, minimal pairs, styles, net labels) |
| **MMCircuitEval** (Zhao et al., arXiv 2507.19525, 2025) | 3,614 expert-verified questions across EDA stages (general knowledge, specification, front-end, back-end), digital and analog | Broad knowledge coverage from collected and expert-checked items; CircuitSight is narrower (DC schematics) but isolates perception from reasoning on the same image and proves every answer by simulation |

In short, those are **fixed, mostly hand-collected datasets**. CircuitSight is a **generator**: unlimited seeded circuits, **physics-proven answers** (two independent solvers plus rule derivations, ngspice as a third check), **controlled variation** (layout twins, minimal pairs, styles, net labels, notations) and **no contamination risk**, because a fresh seed produces a test set no model has seen. Its limits are equally clear: synthetic drawings, DC only, and a small parts library.

## 10. Future scope

The same recipe (a seeded spec, an independent solver for the ground truth, a renderer, and evidence and mutation checks) carries over to other engineering drawings:

- **PCB layouts:** generate placements and traces from a netlist; ask about connectivity, clearance and missing connections (DRC-style questions checked against the netlist).
- **Wiring diagrams:** building and vehicle wiring with connectors, wire colours and fuses; ask which load is on which fuse, and verify with a graph solver.
- **Timing diagrams:** generate digital waveforms from a simulated logic circuit; ask about setup/hold violations or the value at a given edge.
- **P&ID (piping and instrumentation diagrams):** generate process loops with valves and instruments; ask about flow paths and isolation, and verify with a graph model.
- Within schematics: AC/transient questions (RC time constants, checked with ngspice), transistors and op-amps, hand-photographed paper drawings, and multi-sheet designs joined by net labels.
