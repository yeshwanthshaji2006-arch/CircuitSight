# CircuitSight - technical explanation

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
    AM --> R[render.py<br/>schemdraw PNG + label boxes]
    R --> EV{evidence:<br/>labels visible?}
    EV --> Q[questions.py<br/>7 skills]
    Q --> TW[layout twins<br/>answers must match]
    Q --> MP[minimal pairs<br/>answers must differ]
    TW & MP --> T[(tasks/<id>/task.json + image.png)]
    T --> V[validate.py / mutate.py]
    T --> E[evaluate.py<br/>GPT, Gemini, Claude, Qwen-VL<br/>disk cache]
    E --> RP[report.py<br/>metrics, CIs, figures, gallery]
```

| Module | Role |
|---|---|
| `netlist.py` | Seeded random circuit generator. Six topology families (series, parallel, series-parallel, ladder, Wheatstone bridge, switch-LED branches), 4 difficulty tiers, E12 values, three value notations, optional reversed LEDs/diodes, distractor stub (L4). |
| `solver_mna.py` | **Solver A.** Modified Nodal Analysis in float64. Closed switches and ON diodes are MNA voltage sources. Ideal-diode states are found by iteration, with enumeration as fallback. |
| `solver_sympy.py` | **Solver B.** Written separately: exact rational arithmetic (sympy). Closed switches merge nodes (union-find) instead of adding sources. The battery fixes node voltages. *Every* diode-state combination is tried and exactly one must be self-consistent. |
| `solver_spice.py` | **Solver C.** Exports a SPICE deck and runs ngspice in batch mode. A near-ideal diode (N=0.02) plus a Vf source approximates the fixed-drop model, so it is compared at 2 % tolerance. External cross-check only. |
| `render.py`, `layouts.py` | Own box-layout engine; schemdraw draws each part at explicit coordinates. Returns the PNG and the pixel bounding box of every label. Layout twins reorder commutative parts and mirror the drawing. |
| `questions.py` | 7 skills, strict answer formats, answer functions of (spec, netlist, solver output). |
| `checker.py` | Tolerant parser + grader. |
| `evidence.py` | Label visibility gate, optional OCR, image-netlist consistency diff. |
| `factory.py` | Orchestrates generation, gates, balancing, twins, minimal pairs; writes tasks + SHA-256 manifest. |
| `validate.py`, `mutate.py`, `validate_solvers.py` | Validation evidence. |
| `providers.py`, `evaluate.py`, `report.py` | Model evaluation and reporting. |

## 3. Task design

### Skills (7) and answer formats

| Skill | Example | Format | Grading |
|---|---|---|---|
| P1 component count | "How many switches are drawn in the closed position?" | integer | exact |
| P2 value reading | "What is the resistance of R3, in ohms?" | number | exact |
| P3 topology | "Are R2 and R4 in series, in parallel, or neither?" | enum | exact |
| R1 equivalent resistance | "Total resistance seen by the battery?" (resistive circuits only) | number | ±1 % |
| R2 current / voltage | "Magnitude of the current through R1, in mA?" | number | ±2 % (abs floor 0.01 mA / 0.01 V) |
| R3 LED logic state | "With the switches as drawn, which LEDs are lit?" | label set / NONE | exact set |
| R4 fault spotting | "Which LEDs are connected backwards?" | label set / NONE | exact set |

P = perception (reading the drawing), R = reasoning (computing from it). Every circuit gets one P and one R question on the same image. This lets us measure reasoning accuracy *given* that perception on that image was right or wrong.

Every reasoning question states the component model in its text: ideal wires; closed switch = wire, open = break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; a plain diode drops 0.7 V. The answer is then unambiguous and does not depend on any "typical" LED assumption.

### Why each task needs the image
Questions name parts (`R3`) but never give values, topology, switch states or orientation. All of that is only in the picture. This is measured, not assumed: the **text-only leak check** (section 6) answers every question without the image.

### Variation strategy (meaningful variation, not rewording)

| Knob | Values |
|---|---|
| Topology | 6 families; nested series/parallel up to depth 3; bridges; ladders |
| Size / tier | L1 2-3 parts, L2 4-5, L3 6-8, L4 9-12 (+ dangling distractor resistor in 60 % of L4) |
| Values | E12 series, 100 Ω-47 kΩ; battery 5/6/9/12 V |
| Value notation | `4.7kΩ` / `4k7` (IEC RKM) / `4700 Ω`; one per circuit at L1-L2, mixed within a circuit at L3-L4 |
| Parts | resistors, LEDs, plain diodes, SPST switches (open/closed), battery, ground, junction dots |
| Faults | LEDs/diodes drawn backwards |
| Layout | branch order, series order, mirrored drawing (battery right), spacing, element length |
| Style | 3 fonts (DejaVu Sans/Serif/Mono), 3 line widths, 3 font sizes; 15 % hand-drawn (path sketch); 12 % photocopy (blur, grey tone, grain) |
| Twins | 30 % of circuits redrawn in 2 extra layouts; the same question must keep the same answer |
| Minimal pairs | 30 % of circuits get one tiny visual change (flip one switch / change one value / reverse one LED) that must change the answer |

## 4. How reference answers are established and validated

The model under evaluation never sees or influences the reference answers:

1. **Source of truth = the netlist.** The image is *rendered from* it and the answer is *computed from* it.
2. **Two independent solvers must agree** on every resistor and diode current, the supply current, and every diode ON/OFF state (relative 1e-6). A disagreement drops the circuit and is logged. Result: 152/152 attempted circuits agreed for the official set, and 500/500 in a separate random study (`validation/solver_agreement.md`).
3. **The stored answer comes from exact rational arithmetic** (Solver B), so it is identical on every machine.
4. **Ambiguity gates.** Circuits are rejected when an LED's current is between 0.5 and 2 mA (too close to the 1 mA "lit" threshold). They are also rejected when the solved voltages contradict the drawn LED orientation (independent electrical check of the R4 ground truth). Topology questions are asked only when the graph and tree definitions agree.
5. **Evidence gate.** Every label a question depends on must be rendered inside the canvas, not overlap another label, and be at least 12 px tall. This is checked on matplotlib's real pixel boxes. OCR re-reads names in Docker (reported, non-gating).
6. **Twins and pairs are solver-checked.** Each twin layout is re-converted to a netlist and re-solved; its answer must equal the base answer. Each minimal-pair variant must change the answer by more than 5× the tolerance.
7. **Offline re-check.** `make validate` re-derives every stored answer from the stored netlist with both solvers, re-renders every image and compares it byte for byte, validates `task_schema.json`, and regenerates the whole set from the seed to compare a SHA-256 manifest.
8. **Mutation testing** proves those checks can fail: corrupted answers, altered images, injected solver bugs and tampered task files are all caught (`validation/mutation_report.md`).

## 5. Assumptions

- DC steady state, ideal components (stated in each question). Batteries are ideal sources.
- Ideal diode with fixed drop: LED 2.0 V, diode 0.7 V; LED lit iff forward current > 1 mA.
- Numerical device: OFF diodes and open switches carry a 1 GΩ leakage resistor (keeps every node defined). Currents below 1 µA come only from this device and are reported as 0.
- "Series" = the two parts lie on one unbranched chain (every node between them joins exactly two parts); "parallel" = they share both nodes. Dangling parts are ignored.
- A dangling distractor resistor is counted in "how many resistors are drawn" (the question says so) but carries no current.

## 6. Evaluation design

- Models: one OpenAI GPT model, one Google Gemini model, one Anthropic Claude model, and one open-weights VLM (Qwen3-VL via OpenRouter). IDs are in `models.json`, overridable by env var. Missing key = skipped and logged.
- Fixed system prompt + question, temperature 0 (dropped automatically for models that reject it), one retry on API error, responses cached on disk by (model id, prompt version, question, image hash, mode).
- Metrics: accuracy per model × skill × tier × style with 95 % bootstrap CIs; perception→reasoning gap; layout consistency; minimal-pair sensitivity; format failure rate; error taxonomy.
- **Error taxonomy is solver-backed.** At generation time we also solve *counterfactual* circuits: all switches closed/open or one flipped, LEDs un-reversed, each resistor misread ×10 or ÷10, stub treated as connected. Each wrong numeric answer is matched against these alternative answers. That is how an error is tagged "ignored switch", "misread value", "missed orientation" or "used distractor"; remaining near-misses are "arithmetic slip".
- **Leak check:** the same questions without images, for every model with a key, plus the `baseline-prior` guesser.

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
| Evaluated models | GPT (OpenAI), Gemini (Google), Claude (Anthropic), Qwen3-VL (Alibaba, via OpenRouter) | provider terms |

No task needs network access at grading time. No credentials are stored in the repo.

## 8. Design decisions worth defending

- **Why not use ngspice as the gate?** It is an external binary whose presence differs between machines. Gating on it would make the benchmark machine-dependent. Two in-repo solvers built on different algorithms and number systems gate acceptance, and ngspice confirms in Docker.
- **Why exact arithmetic for answers?** Byte-identical tasks across machines. Float answers can differ in the last bit between BLAS builds.
- **Why our own layout engine instead of auto-placement?** We need the drawing to be deterministic, to place labels where they don't collide, and to know where every label is (evidence check, mutation localisation).
- **Why a tolerant parser?** We measure circuit understanding, not formatting. Unit conversions (`0.0045 A` → 4.5 mA) are logged in `note`, and unparseable output counts as a format failure, reported separately.
- **Why cap answer shares?** Without it, "NONE" was right ~70 % of the time for the reversed-LED question. A model could look competent without opening the image.
