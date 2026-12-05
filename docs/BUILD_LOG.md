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

### Not done / blocked
- **Model evaluation is not run yet: no API keys in this session.** The harness is unit-tested against a fake HTTP layer (`tests/test_providers.py`). The team must set keys and run `make evaluate leakcheck report` (see README).
- **ngspice (Solver C) was never executed on the dev machine.** ngspice is not installed here, and running a downloaded Windows binary was blocked by the agent's safety policy. The deck writer and output parser are written against ngspice's documented `print all` format but are **untested until the first Docker run**. Check `validation/validation_report.md` row 7 after `make validate` in Docker.
- OCR (tesseract) evidence check: implemented, runs in Docker only, non-gating.
- **Docker was never built on the dev machine (Docker not installed).** The Dockerfile follows the standard python:3.12-slim + apt pattern but is untested. First thing to do on a machine with Docker: `docker build -t circuitsight . && docker run --rm circuitsight make demo`.
- **Cross-platform PNG bytes:** tasks are byte-identical on one platform (verified: fresh clone + fresh venv reproduced all 959 files). Between Windows and Linux, matplotlib/FreeType anti-aliasing *may* differ by a few pixels. All JSON stays identical except `image_sha256`. Mitigation: the model-response cache is keyed on the render inputs (spec + layout + style), not on the PNG hash, so cached answers stay valid in Docker. Recommendation: after the first Docker run, commit the Docker-generated `tasks/` as the canonical set if its manifest digest differs.
- Model IDs in `models.json` were taken from provider docs on 2026-12-05; the sources disagreed on naming. Confirm them before the full run (each can be overridden with an env var).
