# CircuitSight - technical explanation

*Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic.*

## 1. The problem and why it matters

**Application.** AI tutors already explain and grade electronics homework. Engineers paste schematics into chat assistants for design review, and "schematic copilots" are being sold for PCB and design review. All of these assume the model can *read* a schematic: which part connects to what, what value each part has, which way a diode points, and whether a switch is open.

**Why errors matter.** A misread schematic has concrete costs. A resistor read as 470 Ω instead of 4.7 kΩ means 10× the current and burned parts. A reversed LED or a missed open switch means a board that "doesn't work" for reasons the assistant cannot explain. A wrong series/parallel call makes every calculation after it wrong. In education the student learns the wrong rule, and an automated grader marks correct work wrong.

**Why schematics are a hard visual family.** They are dense line drawings where *topology* carries the meaning. Small text labels carry values in several notations (`4k7`, `4.7kΩ`, `4700 Ω`). Symbols differ by tiny details (LED vs diode = two little arrows; open vs closed switch = a few pixels of blade). The same circuit can be drawn in many layouts. A model can also guess plausible-looking numbers without reading anything, which is why reference answers must be exact and independently verified.

## 2. Pipeline

```mermaid
flowchart LR
    S[seed] --> G[netlist.py / modules.py<br/>random circuit spec<br/>passive trees + active blocks]
    G --> N[netlist]
    N --> A[Solver A<br/>numpy MNA]
    N --> B[Solver B<br/>sympy exact]
    N -.-> C[Solver C<br/>ngspice, in Docker]
    A & B --> AG{A = B?}
    AG -- no --> X[drop + log]
    AG -- yes --> AM{ambiguity guards<br/>LED near 1 mA, orientation,<br/>BJT near active, op-amp near rail,<br/>7805 near 7 V}
    AM --> R[render.py<br/>schemdraw PNG + label boxes<br/>clean / KiCad / sketch / scan, net labels]
    R --> EV{evidence:<br/>labels visible?}
    EV --> Q[questions.py<br/>15 skills: P, R, D]
    Q --> TW[layout twins<br/>answers must match]
    Q --> MP[minimal pairs<br/>incl. one junction dot<br/>answers must differ]
    TW & MP --> T[(tasks/<id>/task.json + image.png)]
    T --> V[validate.py / mutate.py]
    T --> E[evaluate.py<br/>free-tier models, image / text-netlist / no-image<br/>throttled, disk cache]
    E --> RP[report.py<br/>metrics, CIs, figures, gallery]
    RP --> W[site.py<br/>static web app]
```

| Module | Role |
|---|---|
| `netlist.py` | Seeded random circuit generator. Six topology families (series, parallel, series-parallel, ladder, Wheatstone bridge, switch-LED branches), 4 difficulty tiers, E12 values, three value notations, optional reversed LEDs/diodes, distractor stub (L4), design faults (LED branch without its own resistor, bypass switches that can short the source, low-ohm parts that overheat). |
| `modules.py` | Block-built circuits (L2-L5): LED columns, dividers, NPN LED switch, NPN with divider bias, 7805 regulator, inverting / non-inverting op-amp, ESP32 GPIO block. Rails drawn as net labels (3V3 / 5V / 12V / GND) or continuous wires; signals routed through a band above the columns **cross other wires without a dot**; test points TP1 / TP2; the one-dot minimal-pair mutation; an independent drawing-geometry derivation of connectivity. |
| `design.py` | Design-review rules D1-D5, named-node voltages and connectivity, each derived twice by separately written code (see section 3). |
| `solver_mna.py` | **Solver A.** Modified Nodal Analysis in float64. Closed switches and ON diodes are MNA voltage sources. Ideal-diode states are found by iteration, with enumeration as fallback. Active parts: every combination of device states (NPN off / active / saturated, op-amp linear / clipped high / clipped low, 7805 regulating / dropout) is solved as a linear circuit (controlled sources, nullor for the ideal op-amp) and exactly one combination must be self-consistent. |
| `solver_sympy.py` | **Solver B.** Written separately: exact rational arithmetic (sympy). Closed switches merge nodes (union-find) instead of adding sources. The battery fixes node voltages. *Every* diode-state combination is tried and exactly one must be self-consistent. With active parts, the 7805 state is decided from its fixed input, its output becomes a fixed node, and each sub-circuit between fixed nodes is enumerated exactly. |
| `solver_spice.py` | **Solver C.** Exports a SPICE deck and runs ngspice in batch mode. A near-ideal diode (N=0.002) plus a Vf source approximates the fixed-drop model; NPN = base diode + 0.7 V source + current-controlled switch for saturation; op-amp and 7805 = behavioural sources with the clip / dropout rule. Compared at 2 % tolerance. External cross-check only. |
| `render.py`, `layouts.py` | Own box-layout engine; schemdraw draws each part at explicit coordinates. Returns the PNG and the pixel bounding box of every label. Layout twins reorder commutative parts and mirror the drawing. Optional net-label drawing (wires replaced by matching VCC / GND / N1 labels) and a KiCad-like style. |
| `questions.py` | 15 skills (perception, reasoning, design review), strict answer formats, answer functions of (spec, netlist, solver output). |
| `checker.py` | Tolerant parser + grader. |
| `evidence.py` | Label visibility gate (incl. every net label and its matching partner), optional OCR, image-netlist consistency diff. |
| `factory.py` | Orchestrates generation, gates, balancing, twins, minimal pairs; writes tasks + SHA-256 manifest. |
| `validate.py`, `mutate.py`, `validate_solvers.py` | Validation evidence. |
| `providers.py`, `evaluate.py`, `report.py` | Model evaluation (image, text-netlist control, no-image leak check) and reporting. |
| `human.py`, `site.py` | Human baseline set and grading; static multi-page web app (Home, Generate, Explore, Task detail, Results, Failure gallery, Human mode, Method). |

## 3. Task design

### Skills (15) and answer formats

| Skill | Example | Format | Grading |
|---|---|---|---|
| P1 component count | "How many switches are drawn in the closed position?" | integer | exact |
| P2 value reading | "What is the resistance of R3, in ohms?" | number | exact |
| P3 topology | "Are R2 and R4 in series, in parallel, or neither?" | enum | exact |
| P4 connectivity | "Are test points TP1 and TP2 on the same net? Wires that cross without a junction dot are NOT connected." | YES / NO | exact |
| R1 equivalent resistance | "Total resistance seen by the battery?" (resistive circuits only) | number | ±1 % |
| R2 current / voltage | "Magnitude of the current through R1, in mA?" | number | ±2 % (abs floor 0.01 mA / 0.01 V) |
| R3 LED logic state | "With the switches as drawn, which LEDs are lit?" | label set / NONE | exact set |
| R4 fault spotting | "Which LEDs are connected backwards?" | label set / NONE | exact set |
| R5 output voltage | "Voltage at the node labelled OUT (op-amp output) / +5V (regulator output), from GND?" | number (V, may be negative) | ±2 % |
| R6 active LED state | "Is LED D1 (driven by transistor Q1) lit?" | YES / NO | exact |
| D1 LED without current-limiting resistor | "Which LEDs have no resistor wired in series with that LED alone? Ignore switch positions." | label set / NONE | exact set |
| D2 LED over-current | "Every LED is rated 20 mA. With the switches as drawn, which LEDs carry more than 20 mA?" | label set / NONE | exact set |
| D3 resistor over-power | "Every resistor is rated 0.25 W. Which resistors dissipate more than 0.25 W?" | resistor label set / NONE | exact set |
| D4 short across the source | "With the switches as drawn, is there a path of only wires and closed switches between the battery terminals?" | YES / NO | exact |
| D5 GPIO overvoltage | "The ESP32 GPIO pin tolerates at most 3.3 V. Does the voltage at that pin exceed 3.3 V?" | YES / NO | exact |

P = perception (reading the drawing), R = reasoning (computing from it), D = design review (finding a rule violation, the job a "schematic copilot" is sold for). Every circuit gets up to one question of each kind on the same image. This lets us measure reasoning accuracy *given* that perception on that image was right or wrong, and report the perception→reasoning gap as the headline.

**Design review (D1-D5).** The ratings are stated in the question text, so the verdict is a pure function of the drawn circuit. Answers are strict: a sorted label set or `NONE` (D1-D3), `YES`/`NO` (D4, D5), graded by exact match. Each rule is derived twice by separately written code, and the factory only asks a D question when both agree:

| Rule | Primary derivation (reference answer) | Independent derivation (validation) |
|---|---|---|
| D1 | wiring graph: parts joined by a node of degree 2 carry the same current; an LED is protected iff a resistor is in its same-current class | structure tree: protected iff a resistor is a sibling in the LED's series string |
| D2 | Solver B currents (amps) against 0.020 A | Solver A currents converted to mA against 20 |
| D3 | P = abs(I x V) from Solver B | P = V^2 / R from Solver A's voltage drop only |
| D4 | union-find over closed switches: battery terminals in one set? | structure tree: is the whole load a zero-ohm path? Plus an electrical check: supply current with closed switches as 1 mOhm parts must exceed 10 A |
| D5 | Solver B node voltage at the GPIO node against 3.3 V | Solver A current through the divider's lower resistor x its value (I·R) against 3.3 V; no question when the pin is within 3.0-3.6 V |
| P4 (connectivity) | netlist: TP1 and TP2 on the same node? | drawing geometry only: union of wire segments that share an end point, a T-junction or a dot; segments that merely cross stay separate |
| R5 / R6 | Solver B node voltage / LED current | Solver A: 7805 output by the regulator rule from the battery voltage, other nodes by I·R to ground; LED current from its feeding resistor |

A shorted source has no finite DC solution, so for those circuits (D4 = YES) the two exact solvers are not run. Only perception, D1 and D4 questions are asked, and the short is proven by the three methods above. D2 and D3 are not asked when any part is within ±15 % of its rating (17-23 mA, 0.21-0.29 W), so no verdict hinges on rounding. The factory keeps each D template's "no fault" share between about 40 % and 60 %, so "always answer NONE" scores about 50 % by design. That is why the report gives the **missed-fault rate** (a real fault not reported) and the **false-alarm rate** (a fault invented on a clean circuit) separately, not only accuracy. Minimal pairs include D questions: one change (flip a switch, change a value, reverse an LED, or give a bare LED its own resistor) must flip the verdict.

Every reasoning and design question states the component model in its text: ideal wires; closed switch = wire, open = break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; a plain diode drops 0.7 V. Circuits with active parts add: NPN off, or V_BE = 0.7 V and V_CE(sat) = 0.2 V with gain 100; ideal op-amp on ±12 V that clips at the rails; 7805 = 5.0 V when its input is at least 7 V, otherwise input minus 2 V; the ESP32 GPIO pin draws no current. The answer is then unambiguous and does not depend on any "typical" part assumption.

**Crossings vs junctions (P4).** In block-built circuits a signal (a divider tap feeding the ESP32, an op-amp input) is routed through a band above the columns and crosses other columns' wires. A crossing has no dot and is not a connection; a dot is a junction. TP1 sits on the signal; TP2 sits either on a crossed column (answer NO) or on the signal's own node (answer YES), about 50/50. The minimal pair adds ONE dot at the crossing, which merges the two nets: the drawing differs by a few pixels and the answer flips to YES.

### Why each task needs the image
Questions name parts (`R3`) but never give values, topology, switch states or orientation. All of that is only in the picture. This is measured, not assumed: the **text-only leak check** (section 6) answers every question without the image.

### Variation strategy (meaningful variation, not rewording)

| Knob | Values |
|---|---|
| Topology | 6 passive families (nested series/parallel up to depth 3, bridges, ladders, switch-LED); 5 block-built families (ESP32 GPIO divider, transistor LED switch, op-amp amplifier, 7805 regulator, mixed board) |
| Size / tier | L1 2-3 parts, L2 4-5, L3 6-8, L4 9-12 (+ dangling distractor resistor in 60 % of passive L4), **L5 20-30 parts** (mixed boards: GPIO divider + transistor switches + op-amp or regulator + LED columns). Every tier is drawn in every style |
| Active parts | NPN transistor (open-switch or divider base drive), inverting / non-inverting op-amp, 7805 regulator; only clearly off / clearly saturated transistors, op-amps away from the rails, regulator inputs away from 7 V |
| Crossings | signals cross other wires without a dot; test points TP1 / TP2; one-dot minimal pairs |
| Values | E12 series: 100 Ω-47 kΩ (resistive), 22 Ω-1 kΩ in 35 % of resistive circuits ("low-ohm", so some parts exceed 0.25 W), 33 Ω-1 kΩ in LED circuits (so some LEDs exceed 20 mA); battery 5/6/9/12 V |
| Value notation | `4.7kΩ` / `4k7` (IEC RKM) / `4700 Ω`; one per circuit at L1-L2, mixed within a circuit at L3-L4 |
| Parts | resistors, LEDs, plain diodes, SPST switches (open/closed), battery, ground, junction dots |
| Faults | LEDs/diodes drawn backwards; LED branch without its own resistor (50 % of switch-LED circuits, resistor moved upstream); bypass switch across the whole load or one resistor (30 % of L2-L4 circuits; closed across the load = short across the source) |
| Layout | branch order, series order, mirrored drawing (battery right), spacing, element length |
| Style | 3 fonts (DejaVu Sans/Serif/Mono), 3 line widths, 3 font sizes; 15 % hand-drawn (path sketch); 12 % photocopy (blur, grey tone, grain); 20 % **KiCad-like** (thin 1-px lines, green wires, maroon symbols, small teal sans-serif text, reference designators R1/D1/SW1/BT1 with the value on a second line) |
| Net labels | 45 % of L3/L4 circuits: the battery is drawn on its own with VCC / GND symbols, the load starts at a VCC flag and ends at a GND symbol, and in 60 % of those the load is split over two rows joined by a matching `N1` pair. The netlist is unchanged (it is built from the spec, not the drawing); every net label must be visible and have its partner |
| Twins | 20 % of circuits redrawn in 2 extra layouts; the same question must keep the same answer |
| Minimal pairs | 30 % of circuits get one tiny visual change (flip one switch / change one value / reverse one LED / add a resistor to a bare LED) that must change the answer of the reasoning or the design-review question; 80 % of "not connected" P4 questions get a one-dot pair |
| Balance | at most 7 % of circuits with every switch open; L3-L5 at least 50 % of tasks; every YES/NO and fault/no-fault answer kept between about 40 % and 60 % |

## 4. How reference answers are established and validated

The model under evaluation never sees or influences the reference answers:

1. **Source of truth = the netlist.** The image is *rendered from* it and the answer is *computed from* it.
2. **Two independent solvers must agree** on every resistor and diode current, the supply current, every node voltage, every diode ON/OFF state and every transistor / op-amp / regulator state (relative 1e-6). A disagreement drops the circuit and is logged. Result: every attempted circuit of the official set agreed (drop rate 0 %), and 432/432 solvable circuits in a separate 500-circuit random study that includes block-built active circuits (`validation/solver_agreement.md`).
3. **The stored answer comes from exact rational arithmetic** (Solver B), so it is identical on every machine.
4. **Ambiguity gates.** Circuits are rejected when an LED's current is between 0.5 and 2 mA (too close to the 1 mA "lit" threshold), when a transistor is near the active region (saturated only if beta·Ib >= 2·Ic; off only if the base drive stays below 0.5 V), when a linear op-amp output is beyond 90 % of the rail, or when a regulator input is within 0.4 V of 7 V. They are also rejected when the solved voltages contradict the drawn LED orientation (independent electrical check of the R4 ground truth). Topology questions are asked only when the graph and tree definitions agree.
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
- Active parts (piecewise-linear, one linear model per state): NPN off (leakage only), active (V_BE = 0.7 V, Ic = 100·Ib, V_CE >= 0.2 V) or saturated (V_BE = 0.7 V, V_CE = 0.2 V, 100·Ib >= Ic). Ideal op-amp: no input current, V+ = V- while the output is inside ±12 V, otherwise clipped at the rail. 7805: V_out = 5.0 V when V_in >= 7 V, else V_in - 2.0 V; input current = output current (no ground current).
- ESP32 GPIO: an input that draws no current; 3.3 V absolute maximum (stated in the drawing and the question).
- Wires that cross without a dot are not connected; a dot is a junction (stated in the P4 question).

## 6. Evaluation design

- **Models (zero-cost plan, cost ₹0).** No paid API credits were used; every model runs on a free tier. `python -m circuitsight models check` probes every model with a key with one tiny image request and writes `results/models_check.json`, recording why each skipped model was skipped.

  | Model | Provider (free tier) | Tasks | Text-netlist control |
  |---|---|---|---|
  | Gemini 3.5 Flash-Lite | Google AI Studio | full benchmark (332 of 636 answered on the final drawings before the daily quota ran out) | 150 |
  | Qwen 3.8 27B (open weights) | Groq | 150-task stratified sample (200K tokens/day) | 150 |
  | Gemma 4 31B (open weights) | Google AI Studio | 150-task stratified sample (slow) | 150 |
  | Gemini 3.8 Flash | Google AI Studio | 20-task sample (20 requests/day) | - |
  | Mistral Small, GPT-4.1 / GPT-4o / GPT-4.1-mini | Mistral, GitHub Models | clients implemented and unit-tested; not run (see `results/models_check.json` and BUILD_LOG) | - |

  Llama 4 Scout / Maverick are not offered to this Groq key (checked against `/models`); NVIDIA is a fallback only. OpenAI, Anthropic and OpenRouter clients exist but are optional (paid).
  *Why free tiers:* the deliverable must be reproducible by a student team at zero cost, and free assistants are what most students and hobbyists actually paste schematics into. *Limitation:* results bound what free assistants can do, not the state of the art.
- **Prompt (v3, versioned in `models.json`).** System: *"You are an expert electronics engineer. You will be shown a circuit - as a schematic image, or in a control condition as a text netlist - and asked one question about it. Keep your working brief (at most about 150 words), then follow the answer-format instruction exactly: put the final answer alone on the last line."* User: the task question (which states every assumption and the exact answer format) plus the image. Temperature 0 (dropped automatically for a model that rejects it). Responses are cached on disk by (model id, prompt version, question, render inputs, mode), so a rerun is free and a different prompt can never be mixed in.
- **Staying inside free limits:** each model is capped at its `rpm` from `models.json`. Requests to one model are sequential. `x-ratelimit-*` headers are honoured (including Groq's tokens-per-minute window). A 429 is waited out (`retry-after`, Gemini `retryDelay`, or exponential 15 s→5 min), never retried in a tight loop. A **daily** quota error stops that model cleanly, and the next run resumes from the cache. API errors are not cached, so they are retried on resume.
- **Quota-limited models** answer a seeded **stratified sample with the same number of tasks per skill** (base drawings first). Every sample of 150 is the same 150 tasks, so those models are compared head-to-head on identical tasks, and the report shows each model's coverage.
- **Controls:**
  - **Text-vs-image control** (`evaluate --netlist`): the 150-task sample with the circuit given as a plain-text netlist (every part, value, switch state and node, plus labelled test points and named nodes) instead of the image. Paired per task with the same model's image answers; the gap (text minus image, paired bootstrap CI) is the cost of *reading* the drawing, per skill and category.
  - **No-image leak check** (`evaluate --text-only`): 100 base-drawing tasks without the image, plus `baseline-prior` (the most common answer per question template) and `baseline-random`. A template answerable blind is flagged.
  - **Human baseline:** a seeded 40-task set answered in the web app's Human mode, graded by the same checker; shown as "pending" until answer files exist in `results/human/`.
- **Metrics:** accuracy per model × skill × tier × style, all with 95 % bootstrap CIs and n; **perception→reasoning gap** (difference of accuracies, bootstrap CI; plus reasoning accuracy conditioned on the same-image perception answer); **design review: missed-fault rate and false-alarm rate** separately; **pair accuracy** (both members of a minimal pair right; chance on a YES/NO pair is 25 %) and twin consistency, with CIs; parse failures (answered, wrong format) reported separately from API errors (no answer); error taxonomy.
- **Error taxonomy is solver-backed.** At generation time we also solve *counterfactual* circuits: all switches closed/open or one flipped, LEDs un-reversed, each resistor misread ×10 or ÷10, stub treated as connected. Each wrong numeric answer is matched against these alternative answers, which is how an error is tagged "ignored switch", "misread value", "missed orientation" or "used distractor"; P4 errors are tagged "crossing read as junction" or "missed connection".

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
| Evaluated models | Gemini 3.8 Flash and Gemini 3.5 Flash-Lite (Google, free tier); Gemma 4 31B (Google, open weights, via the Gemini API free tier); Qwen 3.8 27B (Alibaba, open weights) served by Groq (free tier); Mistral and GitHub Models (GPT-4.1 / GPT-4o / GPT-4.1-mini) clients implemented; optional GPT, Claude, Qwen3-VL via OpenRouter | provider terms; Gemma terms; Apache-2.0 (Qwen) |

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
- Within schematics: AC/transient questions (RC time constants, checked with ngspice), transistors in the active region (small-signal gain), MOSFETs and logic ICs, hand-photographed paper drawings, and multi-sheet designs joined by net labels.

## 11. Limitations

- **Synthetic drawings.** Generated with schemdraw; four styles (clean, KiCad-like, hand-drawn, scanned) widen the visual range, but they are not photographs of real paper or real CAD exports.
- **DC only, small parts library.** Resistors, LEDs, diodes, switches, one NPN type, one ideal op-amp, a 7805 and an ESP32 GPIO input. Transistors are only clearly off or clearly saturated, by design (the ambiguity guard).
- **Free-tier models only.** Results bound what free assistants can do, not the state of the art. Daily quotas mean several models answered a seeded stratified sample, not the full benchmark; every figure states n and a 95 % CI.
- **Large boards are wide images** (L5 drawings are about 2,400-2,900 px wide). Models that downscale images see smaller text; this is part of what L5 measures, and the label-visibility gate guarantees every label is legible at full resolution.
- **Human baseline** depends on volunteers answering the 40-task set; until answer files exist the report shows it as pending.
- **One prompt** (v3) for every model; prompt sensitivity is not studied.
- **One main model, partly re-run.** After the switch redraw, Gemini 3.5 Flash-Lite's daily quota covered 332 of 636 tasks (all without a switch, a seeded random 111 of 415 with one); switch tasks are under-represented in its overall score, so findings compare like with like. The other 304 resume from the cache after the quota resets. Mistral (no free API budget without activating its Experiment plan) and GitHub Models (blocked on this network) could not be run, and Groq's 200K tokens/day stopped Qwen early. The findings therefore describe one free assistant in depth (Gemini 3.5 Flash-Lite, with the netlist and no-image controls) plus small samples of three others, not a model ranking.
- **One switch symbol.** A closed switch is drawn with its blade flat from contact to contact; an open one has the blade lifted about 40 degrees. The switch legibility audit (`tools/switch_audit.py`, Method page) checks both states in all four styles on the pixels and by eye; the first symbol (schemdraw's tilted normally-closed contact) was replaced after it failed the visual check. Other conventions (toggle, push-button, slide switch) are not covered.
- **One guessable template.** "How many switches are closed" (P1, n = 10 base questions) can be answered "1" without the image half the time, because most circuits have one or two switches. It is flagged in the leak check and should be read against that 50 % blind guess.
