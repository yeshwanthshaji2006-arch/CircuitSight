<div align="center">

# ⚡ CircuitSight

### Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic.

**A seeded factory of electronics-schematic questions with physics-proven answers, and an honest look at where vision models fail.**

![Track](https://img.shields.io/badge/Innodata_AI_Hackathon-Track_2_·_Visual_Task_Factory-1f6feb)
![Tasks](https://img.shields.io/badge/tasks-636-success)
![Solvers](https://img.shields.io/badge/solver_agreement-636%2F636-success)
![ngspice](https://img.shields.io/badge/ngspice_cross--check-227%2F227-success)
![Mutations](https://img.shields.io/badge/mutations_caught-100%25-success)
![Tests](https://img.shields.io/badge/tests-183_passed-success)
![Cost](https://img.shields.io/badge/model_cost-₹0_(free_tiers)-orange)
![Docker](https://img.shields.io/badge/reproducible-Docker_·_byte--identical-2496ED)

[**Quick start**](#-quick-start) · [**Findings**](#-what-we-found) · [**How it works**](#-how-it-works) · [**Validation**](#-why-you-can-trust-every-answer) · [**Web app**](#-the-web-app) · [**Docs**](#-documentation)

<img src="validation/samples/c0014-L0-D5.png" alt="An L5 board with a 7805 regulator, transistor LED switches, an op-amp and an ESP32 GPIO divider" width="100%">

<sub><i>A level-5 board. <b>"The ESP32 GPIO pin tolerates at most 3.3 V. With the switches exactly as drawn, does the voltage at that pin exceed 3.3 V?"</b> To answer it, a model must find the divider feeding the pin, notice that it hangs off the regulator's +5 V rail rather than the 9 V battery, read two resistor values, and ignore wires that cross <b>without</b> a junction dot.</i></sub>

</div>

---

## 🔍 The problem

AI assistants are already used to **grade electronics homework** and **review schematics** before people build them. But a schematic is one of the hardest things to read: dense line drawings where **topology decides everything**, tiny labels (`4k7`, `270R`) carry the values, and near-identical symbols (open vs closed switch, LED vs diode, crossing vs junction) flip the answer.

When an AI misreads one, the cost is physical:

| The AI misses… | What happens |
|---|---|
| a reversed LED | the circuit never lights up and nobody knows why |
| a missing current-limiting resistor | the LED burns out |
| a short across the battery | the battery overheats |
| an ESP32 pin above 3.3 V | the microcontroller is damaged |
| a crossing without a dot | wrong netlist, wrong everything downstream |

**Nobody can trust an AI design review without first measuring whether it can read the drawing.** CircuitSight is that measurement.

---

## 📊 What we found

All results come from free-tier models (**₹0**). Every number below has a 95% bootstrap confidence interval and sample size, is copied from [`results/summary.json`](results/summary.json), and is checked by a unit test. Full details and example images: [`docs/FINDINGS.md`](docs/FINDINGS.md).

<table>
<tr>
<td width="50%" valign="top">

### 1 · Reversed LEDs are almost never spotted
**18.8%** [0.0, 37.5] (n=16). That's *worse* than the 42.9% a blind guesser gets. The model traces the circuit, then declares every LED forward-biased.

<img src="tasks/c0040-L0-R4/image.png" width="100%">
<sub><i>D1 points away from the battery's + side. Model: "the diode is forward-biased… NONE".</i></sub>

</td>
<td width="50%" valign="top">

### 2 · Crossing wires are read as connections
Not-connected test points: **50.0%** [20.0, 80.0] (n=10), vs **85.7%** for connected ones. The model follows wires straight through crossings, on every redrawing of the same board.

<img src="tasks/c0038-L0-P4/image.png" width="100%">
<sub><i>TP1 and TP2 are not connected. Model: "…directly connects to TP1… YES".</i></sub>

</td>
</tr>
<tr>
<td width="50%" valign="top">

### 3 · Real boards break it
**91.4%** [84.3, 97.1] on 2–3 part circuits falls to **60.0%** [43.3, 76.7] on 20–30 part boards with transistors, an op-amp, a 7805 and an ESP32.

<img src="results/figures/accuracy_by_tier.png" width="100%">

</td>
<td width="50%" valign="top">

### 4 · Switch errors are the model's, not the drawing's
"Ignored switch" was the top error, so we **audited and redrew every switch** and re-asked. On the same 111 tasks: **67.6% → 66.7%**, paired change **−0.9 pts** [−7.2, 5.4]. The clearer drawing didn't help. The model really does ignore switches.

<img src="tasks/c0050-L0-D4/image.png" width="100%">
<sub><i>SW2 is closed and shorts the battery. Model: "switches are open… NO".</i></sub>

</td>
</tr>
</table>

**Also found:**
- 🧮 **Reasoning, not just reading.** Perception is **89.3%**, reasoning **67.7%**: a **+21.7 pt** gap [12.3, 31.1]. Giving the same circuit as a text netlist adds only **+5.8 pts** [−2.9, 14.5], so the errors are in the electronics, not only in the picture.
- 🔁 **Minimal pairs expose fragility.** Change one switch, value, LED or dot, and the model gets *both* versions right in only **43.3%** [26.7, 60.0] of pairs. Redrawing the *same* circuit is handled better: **84.3%** consistent.
- 🛡️ **Design review: misses ≈ false alarms.** It misses **12.9%** of real faults and raises false alarms on **13.0%** of clean circuits. The ESP32 overvoltage rule draws the most false alarms (**33.3%**).
- 🚫 **The benchmark can't be guessed.** Without the image: **32.0%**. With it: **82.8%**. A blind guesser: 37.6%; random: 25.9%.

> **Honest scope:** one main model (Gemini 3.5 Flash-Lite, 332 of 636 tasks on the final drawings; the rest resume from cache when its free quota resets) plus smaller samples of Gemini 3.8 Flash, Gemma 4 31B and Qwen 3.8 27B. These findings describe *what a free assistant does with schematics*, not a model leaderboard.

---

## 🧪 What's in the benchmark

<div align="center">
<img src="validation/samples/c0014-L1-D5.png" width="49%"> <img src="validation/samples/c0014-L2-D5.png" width="49%">
<br><sub><i>The same board, redrawn. A <b>layout twin</b>: the answer must not change.</i></sub>
</div>

<br>

| | |
|---|---|
| **636 tasks** · 160 circuits · 278 distinct drawings | official set, seed `42` |
| **15 skills** in 3 categories | 233 perception · 241 reasoning · 162 design review |
| **5 difficulty tiers** | L1 (2–3 parts) → **L5 (20–30-part boards)**; 63% of tasks in L3–L5 |
| **4 drawing styles** | clean · KiCad-like · hand-drawn · scanned. Every tier in every style. |
| **Real-schematic challenges** | net labels (9V / 12V / +5V / GND), wire crossings vs junction dots, mixed value formats (`4.7kΩ`, `4k7`, `4700 Ω`, `270R`) |
| **Active parts** | NPN transistor switches, op-amps, 7805 regulator, ESP32 GPIO |
| **90 layout-twin groups** | same circuit, different drawing → same answer |
| **58 minimal pairs** | one switch / value / LED / **junction dot** changed → answer must change |
| **Balanced** | 55% of design-review answers are "no fault"; ≤ 8% of circuits have all switches open |

<details>
<summary><b>All 15 skills</b></summary>

| Category | Skill | Example question |
|---|---|---|
| **Perception** · read the drawing | P1 Component count | How many resistors are drawn? |
| | P2 Value reading | What is the resistance of R3? |
| | P3 Topology | Are R2 and R4 in series, parallel or neither? |
| | P4 Connectivity | Are test points TP1 and TP2 connected? *(dot = junction, no dot = no connection)* |
| **Reasoning** · compute from it | R1 Equivalent resistance | Total resistance seen by the battery? |
| | R2 Current / voltage | Current through R1, in mA? |
| | R3 LED state | Which LEDs are lit? |
| | R4 Reversed LED | Which LEDs are wired backwards? |
| | R5 Output voltage | Voltage at the op-amp / regulator output? |
| | R6 Transistor switch | Does the transistor switch turn its LED on? |
| **Design review** · find the fault | D1 Missing resistor | Is any LED without its own current-limiting resistor? |
| | D2 LED over-current | Which LEDs carry more than 20 mA? |
| | D3 Resistor over-power | Which resistors dissipate more than 0.25 W? |
| | D4 Supply short | Is there a short across the battery? |
| | D5 GPIO overvoltage | Does the ESP32 pin exceed 3.3 V? |

Every question states its assumptions (ideal wires, LED drop 2.0 V, ratings) and a strict answer format.
</details>

---

## ⚙️ How it works

```mermaid
flowchart LR
    S([seed 42]) --> N[Random circuit<br/>netlist]
    N --> R[Render schematic<br/>4 styles · twins · pairs]
    N --> A[Solver A<br/>numpy MNA]
    N --> B[Solver B<br/>sympy exact]
    N --> C[Solver C<br/>ngspice]
    A & B & C --> V{All agree?}
    V -- no --> X[Task dropped]
    V -- yes --> Q[Question +<br/>proven answer]
    R --> E[Evidence check<br/>every label visible]
    E & Q --> T[(Task:<br/>image.png + task.json)]
    T --> M[Vision models<br/>image · text netlist · no image]
    M --> G[Strict checker]
    G --> F[Report · CIs · failure gallery · web app]
```

1. **Generate:** a seed produces a random circuit **netlist**. The netlist is the single source of truth.
2. **Draw:** the netlist is rendered as a schematic in one of four styles, plus redrawn twins and one-change minimal pairs.
3. **Prove:** the answer is computed from the netlist by **two independently written solvers**, cross-checked by **ngspice**. Design-review answers are derived twice by separate code. Any disagreement drops the task.
4. **Check the evidence:** every label the question depends on must be visibly rendered, not clipped or overlapping.
5. **Test the AI:** each model gets the image (and, as controls, a **text netlist** and **no image at all**). Answers are graded by a strict, tolerant-format checker.
6. **Report:** accuracy with 95% CIs by skill, tier and style; perception→reasoning gap; text-vs-image gap; pair accuracy; missed-fault vs false-alarm rate; an automatically tagged failure gallery.

**The model under test never touches the answer.** The image and the answer both come from the netlist.

---

## ✅ Why you can trust every answer

| Check | Result |
|---|---|
| Solver A (numpy MNA) vs Solver B (sympy exact), every benchmark circuit | **241/241** agree · 0% dropped |
| Solver study: 500 fresh random circuits incl. transistor / op-amp / 7805 | **432/432** agree · 37/37 shorts confirmed |
| Solver C (ngspice 44.2, in Docker) vs Solver A | **227/227** benchmark · **432/432** random (135 with active parts) |
| Stored answers re-derived offline, two independent ways | **636/636** |
| Images re-rendered from netlist, byte-identical · every label visible | **278/278** · **278/278** |
| Layout twins keep the answer · minimal pairs change it | **90/90** · **58/58** |
| Regenerate from seed → same SHA-256 manifest (Windows *and* Docker/Linux) | **identical** · 1,273 files · `61f45bfc3c43b4d3` |
| Unit tests | **183 passed** |

### 🧬 Mutation testing: we broke it on purpose

A check that never fails proves nothing. So we deliberately corrupted everything and confirmed the pipeline catches it:

| We broke… | Caught |
|---|---|
| answers (±10%, ×10, wrong label, wrong YES/NO…), 17 kinds | **1875/1875** (and 1459/1459 correct answers in other formats still accepted) |
| images (erased / swapped / wrong labels, switch flipped, LED reversed, net labels → wires) | **250/250** |
| the solver (parallel-as-series, inverted switches, doubled conductance, wrong LED drop) | **499/499** that changed a result |
| the design rules D1–D5 (10 plausible bugs) | **129/129** that changed an answer |
| task files (answer edited, netlist value edited) | **1272/1272**, with 0 false alarms |

Full reports: [`validation/`](validation/) · every manual fix is logged in [`docs/BUILD_LOG.md`](docs/BUILD_LOG.md).

---

## 🚀 Quick start

### Docker (recommended: exactly what the judges run)

```bash
git clone https://github.com/yeshwanthshaji2006-arch/CircuitSight.git
cd CircuitSight
docker build -t circuitsight .

docker run --rm circuitsight                              # make demo: no keys, no network
docker run --rm -p 8000:8000 circuitsight make app        # web app → http://localhost:8000
docker run --rm --env-file .env circuitsight make all     # full run with your own free-tier keys
```

`make demo` regenerates all 636 tasks from the seed, verifies the result is **byte-identical**, runs every validation and mutation test, and rebuilds the report and web app from the **cached** model answers. **No API keys needed.**

<details>
<summary><b>Without Docker (Windows / macOS / Linux)</b></summary>

```bash
python -m venv .venv && .venv/Scripts/activate       # macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt

python -m circuitsight generate --n 160 --seed 42    # build tasks/
python -m circuitsight validate --solver-study 500   # validation/validation_report.md
python -m circuitsight mutate                        # validation/mutation_report.md
python -m circuitsight models check                  # probe each model with a key
python -m circuitsight evaluate --models all         # throttled · cached · resumable
python -m circuitsight evaluate --models all --netlist     # text-vs-image control
python -m circuitsight evaluate --models all --text-only   # no-image leak check
python -m circuitsight report                        # results/ + docs/FINDINGS_NUMBERS.md
python -m circuitsight site                          # web app → site/index.html
python -m pytest -q tests                            # unit tests
```

Every stage also has a `make` target: run `make help`.
</details>

<details>
<summary><b>API keys (all optional, all free)</b></summary>

Copy [`.env.example`](.env.example) to `.env` (git-ignored) and fill in any of:

| Variable | Provider (free tier) |
|---|---|
| `GEMINI_API_KEY` | Google AI Studio: Gemini Flash / Flash-Lite |
| `GROQ_API_KEY` | Groq: Qwen and Llama 4 vision models |
| `MISTRAL_API_KEY` | Mistral Experiment plan |
| `GITHUB_TOKEN` | GitHub Models: GPT-4.1 / GPT-4.1-mini |
| `NVIDIA_API_KEY` | build.nvidia.com (fallback) |

A missing key means that model is skipped and logged. Every response is cached, so re-runs are free and resume where they stopped.
</details>

---

## 🖥️ The web app

A static, offline, multi-page site built from the repo's own data. Every number on it is read from `results/` and `validation/`.

<div align="center">
<img src="docs/screenshots/home.png" width="49%"> <img src="docs/screenshots/results.png" width="49%">
<img src="docs/screenshots/task.png" width="49%"> <img src="docs/screenshots/failures.png" width="49%">
</div>

| Page | What it does |
|---|---|
| **Home** | the problem, key results, example circuits |
| **Generate** | one generated example per tier × style, plus the commands |
| **Explore** | filter all 636 tasks by skill, tier, style and model outcome |
| **Task detail** | image · question · proven answer · every model's reply · linked twins and pairs |
| **Results** | every metric with n and 95% CI |
| **Failure gallery** | wrong answers, auto-tagged (ignored switch, crossing read as junction, misread value…) |
| **Human mode** | answer the seeded 40-task set yourself and compare with the models |
| **Method** | how answers are proven, validation, the switch audit, related work, limitations |

---

## 🆚 How it differs from existing work

Circuit-diagram benchmarks for AI already exist: **AMSbench**, **ElectroVizQA**, **OmniSch**, **MMCircuitEval**. They are valuable, but they are **fixed, mostly hand-collected datasets**.

| | Fixed datasets | **CircuitSight** |
|---|---|---|
| Size | fixed | **unlimited**: any seed, any size |
| Answers | human-labelled | **physics-proven** by 3 solvers |
| Training contamination | can leak into training data | **fresh circuits on demand** |
| Controlled variation | limited | twins, minimal pairs, styles, tiers on demand |
| Isolates *why* a model fails | rarely | image vs text netlist vs no image · perception vs reasoning |
| Self-tested | – | mutation testing of answers, images, solvers and rules |

---

## ⚠️ Limitations (what this does *not* prove)

- Components are **ideal** (stated in every question): fixed LED and diode drops, ideal op-amps, a simple transistor model.
- Drawings are **synthetic**. They imitate real styles (KiCad, hand-drawn, scanned) but aren't photos of real schematics.
- **Free-tier models and samples.** One main model covers 332/636 tasks on the final drawings; the others are small samples. Read the CIs.
- One template ("how many switches are closed") is still partly guessable without the image. It's documented, not hidden.
- Passing CircuitSight does **not** certify an AI as safe for real design review. Failing it is a strong warning.

Full discussion: [`docs/TECHNICAL.md` § Limitations](docs/TECHNICAL.md).

---

## 🔭 Future scope

The engine (**netlist → drawing → proven answer → model test**) isn't specific to these circuits. The same pipeline extends to **PCB layouts**, **wiring-harness diagrams**, **timing diagrams** and **P&ID drawings**, plus more active parts and multi-sheet schematics.

---

## 📁 Documentation

| File | What's inside |
|---|---|
| [`docs/FINDINGS.md`](docs/FINDINGS.md) | 8 findings, each with claim, number, CI, n and example image |
| [`docs/TECHNICAL.md`](docs/TECHNICAL.md) | pipeline, task design, answer proofs, assumptions, evaluation design, related work, limitations |
| [`docs/FINDINGS_NUMBERS.md`](docs/FINDINGS_NUMBERS.md) | every results table |
| [`docs/BUILD_LOG.md`](docs/BUILD_LOG.md) | every problem hit and every manual fix |
| [`validation/`](validation/) | validation, mutation, solver-agreement, switch-audit and Docker logs |
| [`results/`](results/) | `summary.json`, `per_task.csv`, figures, cached raw answers |

<details>
<summary><b>Repo map</b></summary>

```
circuitsight/      netlist.py modules.py render.py layouts.py            circuits and drawing
                   solver_mna.py solver_sympy.py solver_spice.py         three solvers
                   questions.py design.py checker.py evidence.py         questions, rules, grading, evidence
                   factory.py validate.py validate_solvers.py mutate.py  generation and validation
                   providers.py evaluate.py models_probe.py report.py    evaluation and report
                   human.py site.py site_assets/ viewer.py               human baseline, web app
tasks/             636 × (image.png + task.json) + manifest
validation/        reports, samples/, switch_audit/, docker_run.log
results/           summary.json, per_task.csv, figures/, cache/, models_check.json
docs/              TECHNICAL, FINDINGS, BUILD_LOG, DECK_CONTENT, VIDEO_SCRIPT, screenshots/
tests/             pytest suite (183 tests)
tools/             switch_audit.py, viewer.html
```
</details>

---

## 🧰 Built with

**schemdraw** (MIT) · **ngspice** (BSD) · numpy · sympy · matplotlib · Pillow · jsonschema · requests · pytesseract · pytest · Docker.
Models (all free tier): Gemini 3.5 Flash-Lite, Gemini 3.8 Flash, Gemma 4 31B, Qwen 3.8 27B (Groq). Full list with licences: [`docs/TECHNICAL.md`](docs/TECHNICAL.md#7-reused-components-and-tools-all-declared).
The codebase was built with the **Claude Code** coding agent, as declared under the hackathon rules.

---

<div align="center">

**Team Vertex Vision** · Innodata AI Hackathon 2026 · Track 2: Visual Task Factory

*Released under the [MIT License](LICENSE).*

</div>
