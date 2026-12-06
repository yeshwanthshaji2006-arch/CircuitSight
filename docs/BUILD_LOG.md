# Build log

What we did, what broke, and every manual fix, in order. Dates are IST.

## 2026-12-05

### Environment (M0)
- Windows 11 dev machine, Python 3.12.2 in a project venv. **Not available locally:** Docker, ngspice, tesseract, make, any model API key.
- Decision: the Docker image uses `python:3.12-slim` (the master prompt suggested 3.11-slim). Reason: the pinned numpy 2.5.5 and the local test environment are both 3.12; matching versions keeps the byte-identical image check meaningful.
- Decision: added `.gitattributes` forcing LF line endings. Without it git on Windows would check out the Makefile with CRLF, which breaks `make` inside the Linux container.

### Solvers (M1)
- Solver A = numpy MNA with iterative ideal-diode states. Solver B = sympy exact rational nodal analysis, written separately (supernodes for closed switches, brute-force diode states).
- **Fallback taken:** ngspice could not be installed on the dev machine. Per the master prompt, Solver B became the sympy solver. ngspice is kept as **Solver C**, a third external cross-check that runs wherever the binary exists (it is installed in the Docker image). Task acceptance is gated on A vs B only. That way the benchmark is byte-identical with or without ngspice.
- **Bug found by the agreement study, then fixed:** the first 100-circuit run had 98/100 agreement. Solver B found *two* self-consistent diode states in two LED circuits. Cause: an ON diode was modelled as a pure Vf source without its leakage path, while an OFF diode had one. That makes the diode's I-V curve non-monotonic, so the solution is not unique. Fix (both solvers): the leakage resistor stays in parallel when the diode is ON, and the ON test uses the source current. After the fix: 500/500 agree.
- Textbook unit tests: 13 hand-calculated circuits × 2 solvers, all pass (`tests/test_solvers.py`).

### Renderer (M2)
- Custom box layout engine on top of schemdraw (series = side by side, parallel = stacked between rails, bridge = diamond, stub = hanging resistor). Labels are placed by schemdraw; their pixel bounding boxes are read back from matplotlib.
- **Manual fix after looking at samples:** the first "hand-drawn" setting (`path.sketch` 1.2/60/4) distorted the small diode triangle until it was hard to recognise. Reduced to 0.6/90/3.
- Determinism: PNGs are written by Pillow from the Agg buffer with no metadata. The same seed gives identical bytes (unit test and full regeneration check).

### Questions, checker, evidence (M3)
- Series/parallel ("P3") ground truth is computed twice: from the wiring graph (chains of nodes joining exactly two parts) and from the structure tree. They agree on 4616/4620 resistor pairs. The 4 disagreements are genuinely ambiguous textbook cases (two resistors carrying the same current with a parallel block between them). **Policy:** a P3 question is only asked when both definitions agree.
- Reference answers come from Solver B's exact fractions (rounded to 10 significant digits), not from floats. CPU/BLAS differences between machines can therefore never change a stored answer.

### Mutation testing (M4)
- The first run reported 302/316 answer mutations caught. All 14 "misses" were bugs in the *mutation generator*, not the checker:
  1. The "just outside tolerance" value for exact answers was printed to 6 significant digits, which rounded it back to the true value. Fixed by printing 10 digits and using an offset of at least 1 for exact answers.
  2. One reference answer was 0.000135 V: a leakage-model artifact in a branch that ideally carries no current. **Fix in the answer definition:** currents below 1 µA can only come from the leakage device, so the reference answer is snapped to exactly 0 (`config.I_SNAP`). Decade mutations of ~0 answers now use an absolute offset.
- After the fixes: every mutation is caught (see `validation/mutation_report.md`).

### Leak check (M5)
- Real API keys were not available in this session. The two offline baselines were built first: `baseline-random` (chance) and `baseline-prior` (answers every question with that template's most common answer, i.e. the best no-image guesser).
- **Leak found:** on a 60-circuit run the prior guesser scored 32.6% overall. Four templates were flagged leaky: LED count, switch count, closed-switch count and "which LED is backwards" (NONE was the answer ~70% of the time).
- **Fixes:**
  1. An answer-share cap in the factory. A discrete-answer question (P1/P3/R3/R4) is only asked if its answer would stay at or below 40% of that template's answers so far, plus one answer of slack.
  2. The reversed-LED probability was raised from 0.30 to 0.45.
  3. The generator now often puts two lone resistors in parallel, so the series/parallel/neither question can stay balanced.
- **Bug in the first cap, then fixed:** a strict 40% rule permanently locks a 3-class template once it reaches {1,1,1} (any next answer = 50%). P3 had dropped to 3 tasks. The one-answer slack fixed it (P3 back to 68).
- **Leak-check measurement fixes:** (a) count base drawings only, since layout twins repeat one question 3 times; (b) the prior guesser uses the mode, not the median, for integer answers; (c) templates with fewer than 10 questions are reported but not judged.
- Result on the official set: prior guesser 22.3% vs random 14.2%; no template judged leaky.

### Change of plan: zero-cost evaluation
- Per the team's decision, evaluation now uses free tiers: Gemini Flash plus Groq's Llama 4 Scout and Qwen 3.6 27B (Llama 4 Maverick as fallback). OpenAI/Anthropic/OpenRouter are optional.
- Added: a Groq client; `python -m circuitsight models --write` (checks IDs against the providers' model lists and probes image input with one tiny request); a per-model rate limiter (Groq 25/min, Gemini 5/min); rate-limit header handling; 429 backoff; clean stop on daily quota with resume from cache; seeded circuit order; a 100-task seeded leak-check sample; coverage and common-subset metrics in the report. 16 new unit tests use a fake clock and a fake HTTP layer.
- **Risk found while researching limits (unconfirmed, third-party sources, Dec 2026):** Gemini's newest Flash models may allow only about 5 requests/min and **20 requests/day** on the free tier. Flash-Lite may allow about 15/min and 500/day. At 20/day the full 479-task set would take weeks, so the probe falls back to Flash-Lite when needed, and partial coverage is reported honestly. Sources also suggested Groq's Qwen model may be named 3.8 rather than 3.6, and that Llama 4 Scout vision may be paid-only; the probe verifies both.

### Upgrades before model evaluation (design review, net labels, KiCad style)
- **Design-review family D1-D4** (`design.py`): LED without its own current-limiting resistor, LED over 20 mA, resistor over 0.25 W, short across the source with switches as drawn. Ratings are in the question text; answers are strict (sorted labels / NONE, YES / NO) and graded by exact match. Each rule is derived twice by separately written code (graph vs tree for D1/D4; Solver B + primary rule vs Solver A + re-implemented rule for D2/D3); a D question is only asked when both agree (0 dropped on the official set).
- **Generator changes to make faults exist:** 50 % of switch-LED circuits get one LED branch with no resistor of its own (its resistor moves upstream so the part count stays the same and the circuit stays solvable; at most one bare branch per group, because two ideal LEDs straight in parallel are ill-posed). 30 % of L2-L4 circuits get a bypass switch (across the whole load, or across one resistor in resistive circuits only, because a bypass across an LED's resistor would blur rule D1). 35 % of resistive circuits use 22 Ω-1 kΩ parts so some exceed 0.25 W.
- **Manual fix (fault rates):** the first trial produced too few D2 faults (13 of 93 LED circuits): most LEDs were switched off or ran under 17 mA. LED-circuit resistors changed from 100 Ω-2.2 kΩ to 33 Ω-1 kΩ and LED batteries from 5/6/9/12 V to 5/9/12/12 V; D2 faults rose to 17 of 88 LED circuits. D3 faults were rare for the same reason, so the low-ohm variant was added.
- **Shorted sources have no DC solution.** Both exact solvers (correctly) fail on them. Such circuits now skip A/B solving. The short is proven three ways (union-find over closed switches, structure tree, and a solve with closed switches as 1 mΩ that must draw more than 10 A), and only perception, D1 and D4 are asked. Validation re-derives their answers by graph and tree.
- **Manual fix (solver study):** after the change, the 500-circuit solver study reported 450/500. All 50 "disagreements" were shorted sources (verified by script), not solver bugs. The study now reports solvable circuits (450/450 agree) and shorted circuits (50/50 confirmed) separately.
- **Balance:** a D template's "no fault" share is capped at about 55 % (both sides). On base drawings the no-fault share is 54-56 % for D1-D4. Counting twins and pair variants it is 48-64 % (twins repeat a circuit's verdict). Because "always NONE" scores about 50 % by design, the leak check judges D templates against that trivial guess, and the report gives missed-fault and false-alarm rates separately.
- **Minimal pairs now include D questions** (D first in 60 % of circuits). New mutation `add_resistor` gives a bare LED its own resistor (new name R{max+1}, so existing labels keep their names). Official set: 40 pairs, 12 of them on design questions (D1 1, D2 3, D3 3, D4 5) and 28 on reasoning questions.
- **Net labels** (45 % of L3/L4 circuits): the battery stands alone with VCC / GND symbols, the load starts at a VCC flag and ends at a GND symbol, and in 60 % of them it is split over two rows joined by a matching N1 pair. The netlist is untouched. New gate: every net label visible and paired (`evidence.netlabels_ok`); validation row 3b re-checks it on a fresh render (232/232 images, 54 with net labels). **Manual fix after looking at the first render:** a vertical flag above the battery was too narrow for horizontal text, so the battery's VCC uses a standard power-rail bar symbol.
- **KiCad-like style** (20 % of circuits): 1-px lines, green wires, maroon symbols, small teal sans-serif text (11 pt = 12.2 px, just above the 12 px visibility floor), designators R1 / D1 / SW1 / BT1 with the value on a second line ("LED" / "1N4148" for diodes). OCR regex extended to read SW1 as S1.
- **Budget:** 3 questions per circuit (P + R + D) instead of 2, so the official set changed from 150 circuits / 30 % twins to **140 circuits / 20 % twins: 524 tasks** (limit about 550), 232 unique images, 67 twin groups, 40 minimal pairs, 129 design-review tasks.
- **Mutation tests added (section E):** two plausible bugs per D rule injected into the primary derivation (series test merging 3-way nodes, any resistor counting as limiting, comparing LED current in amps, counting reverse current, power as I·R, a mA/10× unit slip, ignoring switch positions, only looking for a switch straight across the battery). Every bug that changed an answer was caught (74/74). Two bugs had no effect on this set and are reported as such: "reverse current counted" (reversed LEDs carry only leakage) and "direct switch only" (in this set every short comes from a switch straight across the load; **limitation:** D4 shorts are visually the simplest kind). New image mutations: erased net label, net labels replaced by wires (both caught).
- **Report:** headline = perception→reasoning gap (difference of accuracies with a bootstrap CI), design-review missed-fault vs false-alarm rate, accuracy by style (clean / KiCad / sketch / scan) and with vs without net labels (within L3-L4, where net labels occur). New figures `headline_gap.png`, `design_review_errors.png`, `accuracy_by_style.png`. `evaluate --stratified N` runs a seeded equal-per-skill sample for quota-limited models.
- **Docs:** TECHNICAL.md gains "Related work" (AMSbench, ElectroVizQA, OmniSch, MMCircuitEval: fixed, mostly hand-collected sets; ours is a generator) and "Future scope" (PCB layouts, wiring diagrams, timing diagrams, P&ID). "First / only / nobody" claims removed. New pitch line in README, deck and video script.
- Validation on the new set: schema 524/524, hashes 524/524, re-render 232/232, labels 232/232, answers re-derived two ways 524/524 (34 shorted-source tasks by graph + tree), twins 67/67, pairs 40/40, determinism IDENTICAL (1049 files). Mutation: answers 1627/1627 (+1253/1253 positive controls), images 224/224, solver bugs 349/349, tampering 524/524 ×2, design-rule bugs 74/74. 143 unit tests pass.

### Model evaluation on free tiers (partial)
- `models --write` verified the IDs on 5 Dec 2026: Groq offers **qwen/qwen3.8-27b** with image input (Llama 4 Scout/Maverick are not offered on this key; disabled in `models.json`); Google offers **gemini-3.8-flash** with image input.
- **Verified limits** (from the providers' own rate-limit headers and 429 bodies, not third-party pages): Groq Qwen 3.8 27B: 1000 requests/day, 8000 tokens/min, **200,000 tokens/day** (rolling window); Gemini 3.8 Flash free tier: **20 requests/day per project per model** (`GenerateRequestsPerDayPerProjectPerModel-FreeTier`).
- **Fix:** Groq allows far fewer tokens than requests, so the first run hit 429s on the token window. `RateLimiter.observe` now also pauses when `x-ratelimit-remaining-tokens` drops below one request's worth (1500) until `x-ratelimit-reset-tokens` (unit-tested with a fake clock).
- Neither model can cover 524 tasks in a day, so both run on a seeded stratified sample (`evaluate --stratified 165`: 15 tasks per skill), reported as a sample with confidence intervals. First day: Qwen 63/165, Gemini 16/165, both stopped cleanly by `QuotaExhausted`, and every answer is cached. API errors are not cached, so they are retried on resume.

### Docker, ngspice and cross-platform reproducibility
- **Docker Desktop** (4.101, WSL2 engine) froze on first start: the backend log stopped at "closing proxies to trigger a restart" and the UI reported "Failed to connect to Docker Desktop backend". **Fix:** stopped all Docker processes, `wsl --shutdown`, started Docker Desktop once; the engine came up in about 60 s.
- Image builds from `python:3.12-slim` with ngspice 44.2 and tesseract 5.5. The image contains no `.env` (excluded by `.dockerignore`) and no key variables. `make demo` runs with `--network none`.
- **First run of ngspice (Solver C) ever.** The deck writer and parser worked first time: 203/203 benchmark netlists agree with Solver A. But the 500-circuit study gave **448/450**. Both misses were real model error, not parser bugs: the LED is modelled as a near-ideal SPICE diode plus a Vf source, and with N=0.02 the diode still adds about 13 mV at 1 mA. In circuits with two LEDs in series on 5 V, only about 1 V is left across the resistors, so 26 mV is a 2.6 % current error, just over the 2 % tolerance (a0231: 1.273 vs 1.239 mA, exactly as predicted). **Fix:** N=0.002 (about 1.3 mV extra drop). Swept N = 0.02 / 0.005 / 0.002 / 0.001 in the container: 448 / 450 / 450 / 450 agree. Now **450/450** and **203/203**.
- **Cross-platform bytes.** The clean Docker run regenerated a different manifest digest from the Windows one. Investigation: every PNG had **identical pixels** (max pixel difference 0 on all 524), only the compressed bytes differed. Same Pillow 13.0.0 on both, but the Windows wheel compresses with zlib-ng and the Linux wheel with classic zlib. Consequence: `make validate` in Docker on the committed tasks would have failed re-render (byte compare) and determinism. **Fix:** `render.encode_png`, a 20-line stdlib PNG writer (Python's own `zlib`, classic 1.3.1 on both platforms, fixed Sub filter, level 9). Output is pixel-identical to the old images and 1.5 % smaller, and byte-identical on Windows and in Docker. The official set was regenerated (same seed, same questions and answers; only image bytes and hashes changed). New digest `625033125c13af59`. The model cache is keyed on render inputs, so every cached answer stayed valid. New unit test: encoder round-trip.
- **Docker results (final image):** (A) `validate` on the Windows-built tasks as committed: all 8 checks pass, including re-render 232/232 byte-identical, determinism IDENTICAL (`625033125c13af59`) and ngspice 203/203. (B) clean state (tasks, validation and report outputs deleted, only `results/cache/` kept), `--network none`, no keys: `make demo` exit 0, ALL CHECKS PASSED, ALL MUTATIONS CAUGHT, same digest, ngspice 450/450 in the solver study, report rebuilt from cache. 145 unit tests pass in the container and on Windows. The committed `validation/` reports come from this Docker run (they include the ngspice rows).
- Note on offline counts: API-error rows are deliberately not cached (so a resumed run retries them), so `make demo` rebuilds the report from 14 Gemini and 62 Qwen answers, while the live run's report also counts the 2 + 1 error rows (16 / 63). After tomorrow's resume retries those tasks, the two counts become equal.

### Viewer
- `python -m circuitsight viewer` writes `viewer.html`: one offline page (no server, no network) to browse all 524 tasks with filters by category, skill, tier, style and model result. Clicking a task shows the full image, question, verified answer and each model's exact reply.

### Known limitations
- Model coverage is a stratified sample, not the full set, because of free-tier daily limits (see above).
- OCR (tesseract) evidence check: runs in Docker only, non-gating.
- D4 shorts in the official set are all a switch straight across the load (the "direct switch only" design bug had no effect), so they are visually the simplest kind of short.
- Model IDs in `models.json` can be overridden by env var if a provider renames them.

## 2026-12-06 - final upgrade (branch `final-upgrade`)

Plan agreed with the final upgrade prompt: 8 phases, each closed by its acceptance check, `main` kept submittable.

### Decisions (taken without asking, per the prompt's "pick the simplest option and log it")
- Work on branch `final-upgrade`; merge to `main` only after the checks pass.
- **Web app = static multi-page site** (`python -m circuitsight site` -> `site/index.html`, plain HTML/JS, works from `file://`), not React + FastAPI. Reason: zero runtime dependencies, works offline in Docker and on any static host, no server to break during judging. "Generate (live)" = the CLI command plus pre-generated examples of every tier x style.
- Phase 1 order: D5 GPIO overvoltage, P4 connectivity, L5 boards + every style, then active parts. Nothing was dropped.
- Free tiers only. Models whose key is missing are skipped and logged, never faked.

### Phase 1 - harder benchmark
- **Active parts** with piecewise-linear models stated verbatim in every question: NPN (off / active / saturated, V_BE 0.7 V, V_CE(sat) 0.2 V, beta 100), ideal op-amp on +/-12 V (linear / clipped high / clipped low), 7805 (5.0 V out when input >= 7 V, else input - 2 V). Both solvers enumerate device states; exactly one consistent state is required. Solver B splits the circuit at the regulator output (a fixed node) and solves each part exactly. ngspice gets equivalent models (current-controlled switch for saturation, B-sources for the op-amp clip and the regulator rule).
- **Ambiguity guards** (circuit rejected otherwise): saturated only if beta*Ib >= 2*Ic; active only with leakage-only base current (open switch); off only if the base Thevenin voltage < 0.5 V; linear op-amp output within 90 % of the rail; regulator input >= 0.4 V away from 7 V; no D5 question when the pin voltage is within 3.0-3.6 V.
- **Block-built circuits** (`modules.py`): LED columns, dividers, NPN LED switch, NPN with divider bias, 7805, inverting / non-inverting op-amp, ESP32 GPIO block. Rails as net labels (3V3 / 5V / 12V / GND) or continuous wires. Signals that must reach a block further right are routed through a band above the columns and **cross column wires without a dot**; the crossings are recorded.
- **New skills:** P4 connectivity (are TP1 and TP2 on the same net? answer from the netlist, re-derived independently from the drawing geometry, where crossing wires only join at a dot), R5 output voltage (+/-2 %), R6 active LED state, D5 GPIO overvoltage. P4 / R6 / D5 balanced YES/NO like the other design questions.
- **L5 tier**: 20-30 parts, mixed boards (GPIO divider + transistor switch + op-amp/regulator + LED columns).
- **Every tier in every style**: the first four circuits of each tier are forced through clean / KiCad / hand-drawn / scanned.
- **Bugs found and fixed while building:**
  - Symbols drawn rotated: schemdraw keeps the previous wire's direction, so every active symbol now sets `.right()` (mirrored twins: `.left().flip()`).
  - Op-amp: the -12 V rail symbol collided with the feedback wire; feedback raised and the non-inverting input rerouted; the NPN base wire moved right.
  - Floating base gave "0 consistent states" in both solvers: added the NPN active state (with leakage-only base current it is the physically right state).
  - Sympy multiplied a Rational by a Python bool in the NPN KCL term: rewritten as explicit branches.
  - ngspice disagreed on 8/60 *unfiltered* random active circuits; all 8 were transistors genuinely in the active region (where the piecewise model and ngspice's switch model legitimately differ). On guard-accepted circuits ngspice agrees; the guard is why such circuits are never generated.
  - **All-switches-open circuits** were 28 % of the first 627-task set (an open base switch is the natural "LED off" case). Added a cap: at most 7 % of circuits may have every switch open -> 8.7 % of tasks.
  - **Twin drawings could lose TP1**: in a permuted column order the routed signal can become a direct wire, so the TP1 marker had nowhere to sit. Schema validation caught it (3 tasks with `evidence.visible = false`). Twins now pass the same per-question label check as base drawings.
  - **No P4 minimal pairs were made**: pairs were only built for reasoning / design questions, and P4 is perception. Added a dedicated pair step: for a "not connected" P4 question, add ONE junction dot at the crossing -> "connected" (80 % of NO questions). This exposed an image-cache key collision when a circuit has two one-change variants (fixed: key includes the pair group).
  - Two image mutations (`reverse_led_in_image_only`, `net_labels_replaced_by_wires`) silently did nothing on block-built circuits (LEDs there are always forward; rails follow a spec flag, not the style), so they "missed" 50 times. Fixed: module circuits get a real rails-as-wires corruption; an unchanged image is no longer counted as a mutation. Now 100 % caught.
- Solver agreement study now includes block-built active circuits every third circuit (L2-L5); circuits the generator's guard would reject are skipped and counted.
- Schema version 1.1 (new skills P4 / R5 / R6 / D5, tier L5, kinds NPN / OPAMP / REG, `tree` may be null).

### Phase 2 - evaluation design
- `evaluate --netlist`: **text-vs-image control**. The same 150-task seeded stratified sample, with the circuit given as a plain-text netlist (every part, value, switch state, node; test points and named nodes) instead of the image. `report` pairs it per task with the same model's image answers: accuracy, gap and paired-bootstrap CI per skill and category.
- **Pair accuracy** (both members of a minimal pair correct) and twin consistency, now with bootstrap CIs.
- Missed-fault / false-alarm rates extended to D5.
- **Human baseline**: `human.py` picks a seeded 40-task set (base drawings, spread over skills and tiers); Human mode in the site collects answers and downloads `human_<name>_<date>.json` for `results/human/`; `report` grades them with the same checker. Empty folder -> "pending", nothing invented.
- Parse failures (answered, wrong format) are now reported separately from API errors (no answer). The earlier "Gemini format failures" were in fact read timeouts (no text at all): timeout raised to 300 s and Gemini's output budget to 8192 tokens.
- 8 unit tests on fake model outputs (`tests/test_eval_design.py`), including "report runs on the baselines alone and shows the human baseline as pending".

### Phase 3 - free models (code)
- New providers: **Mistral** (`MISTRAL_API_KEY`, image as a data-URL string), **GitHub Models** (`GITHUB_TOKEN`, GPT-4.1 / GPT-4o / GPT-4.1-mini), **NVIDIA** (fallback only). `models check` probes every model with a key with one tiny image request and writes `results/models_check.json`, recording why each skipped model was skipped.
- Per-model plan in `models.json`: Mistral on the full benchmark + text control; Groq Qwen on the 150-task sample (its 200K tokens/day cannot cover the full set in a day) + text control; GPT-4.1 / GPT-4o on 50; GPT-4.1-mini on the same 150 as the text control; Gemini on 20 (20 requests/day).
- **Prompt v3**: one system line for every provider and mode: brief working (at most about 150 words), then the final answer alone on the last line (the checker already reads the last line). Why brief: Qwen 3.8 on Groq wrote up to 15 KB of visible working per answer (about 4,000 tokens), so its 200K tokens/day would cover only about 50 tasks. Turning Groq's `reasoning_effort` off did not shorten the visible working, so the fix is in the prompt and applies equally to every model. (v2 differed only in that sentence; its 9 test answers are orphaned by the version bump.) The cache key includes the prompt version, so answers from different prompts can never be mixed.
- The previous benchmark's results (79 cached answers on the 524-task set, prompt v1) do not apply to the new tasks and were moved out of the repo to `../circuitsight_previous_results_v1/`; they remain in `main`'s history (commit a085d82).

### Phase 3 - free models (runs)
- `models check` (12:2x IST): Gemini 3.8 Flash, Gemini 3.5 Flash-Lite, Gemma 4 31B and Groq Qwen 3.8 27B answer an image request. Llama 4 Scout / Maverick are not offered to this Groq key. Gemma 4 26B returned 503 (overloaded) on every try, so Gemma 4 31B is used instead.
- **Mistral**: the key is valid, but every request returns HTTP 402 "billing_no_api_budget_configured". The free "Experiment" plan has to be activated in the Mistral console first. We do not add billing, so Mistral is skipped until then (reason recorded in `results/models_check.json`).
- **GitHub Models**: the token is valid (`api.github.com` returns 200), but from this machine `models.github.ai` answers every request with a bare 200 `text/plain` "OK", even with no token, which looks like a network-level interception. Skipped, with the reason recorded; the client is unit-tested.
- Because of those two, **Gemini 3.5 Flash-Lite** (Google AI Studio free tier, 10 requests/min) takes the role of the full-benchmark model, and **Gemma 4 31B** (open weights) is added on the 150-task sample. Both also get the text-netlist control.

### Phase 4/5 - report and web app (code)
- Every figure shows n under each bar and 95 % bootstrap CIs; new figures: pair accuracy (with the 25 % chance line), text vs image, perception-to-reasoning gap with CIs; human baseline drawn as a line once it exists.
- `tests/test_findings_numbers.py`: every percentage, point gap and n quoted in `docs/FINDINGS.md` must appear in `results/summary.json`.
- Web app: a static site (`python -m circuitsight site`, `make app` serves it on port 8000). **Decision:** static HTML/JS rather than a server framework, because it works offline from `file://`, needs no extra dependency, and can be hosted on GitHub Pages. Pages: Home, Generate, Explore, Task detail, Results, Failure gallery, Human mode, Method. The old single-file viewer moved to `tools/viewer.html`.

### Phase 7 - Docker
- `docker build` + `python -m circuitsight validate --solver-study 500` inside the container (`--network none`), log in `validation/docker_run.log`: **all checks pass**, regeneration digest `cc4ae120f3766092` identical to the Windows run, **ngspice 44.2 agrees with Solver A on 227/227 unique benchmark netlists** and on **432/432** random circuits of the solver study (135 of them with transistor / op-amp / 7805 blocks; 31 that the ambiguity guard would reject were skipped and counted). The reports in `validation/` are the Docker copies, because they include the ngspice column.

### Leak check finding -> checker fix (strict label sets)
- With the offline baselines on the 636-task set, the leak check flagged **R3 (which LEDs are lit)**: the no-image "most common answer" guess (`D1, D2`) scored 57.7 % on base drawings. Cause: the checker dropped labels the circuit does not have before comparing, so "D1, D2" on a one-LED circuit was graded as "D1". About half the R3 answers are "every LED is lit", so this leniency turned "list LEDs that may not exist" into a strong blind guess.
- **Fix:** labels of the asked type (D for LEDs, R for resistors) are all kept; naming one that is not in the circuit makes the answer wrong. Other part types in the answer line (R1, V1) are still ignored. New unit test, and a new answer mutation (`nonexistent_label`) in `mutate.py`.
- `report` and `site` now **re-grade every stored answer** with the current checker (the raw text is stored; grading is deterministic), so a checker fix applies identically to rows evaluated before and after it.
- After the fix: R3 prior 30.8 %, not leaky. **Still flagged: P1 "how many switches are closed"** (n = 10 base questions; the answer is 1 in half of them, so the blind guess "1" scores 50 %). Not regenerated, because that would invalidate the model runs already in progress; it is listed as a limitation and its accuracy should be read against the 50 % blind guess.
- **Groq Qwen** stopped at 20 image + 3 netlist answers: its 200K tokens/day limit (rolling 24 h) was used up, mostly by hidden reasoning tokens (about 6K tokens per call, against ~1.1K estimated from the probe). A loop retries every 15 minutes until 20:30 IST; Qwen is reported with whatever coverage it reaches, and its CIs show it.

### Final model runs (16:15 IST)
- **Decision:** stop the Gemma and Qwen runs at 16:15 IST and report the coverage reached, so the results are frozen well before the deadline. Every answer received was already cached; `evaluate --offline` rebuilt their raw files from the cache (no API calls), so only real answers are counted and failed calls are left out.
- Final coverage: Gemma 4 31B 67 image + 77 netlist answers of its 150-task sample (about half the calls to the free endpoint failed); Qwen 3.8 27B 23 image + 21 netlist answers.
- Result: both show the same text-vs-image gap as Flash-Lite (Gemma +25.0 pts [11.1, 38.9], n=36 paired; Qwen +42.9 pts [19.0, 66.7], n=21 paired). Added to FINDINGS (finding 1 and "Other models"), README, the deck and the checklist. Flash-Lite numbers unchanged.
