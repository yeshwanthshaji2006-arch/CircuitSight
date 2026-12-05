# Walkthrough video script (3:30 - 4:00)

Record at 1920×1080 with a terminal on the left and an image viewer or editor on the right. Increase the terminal font size. Pre-run `make generate` once so the Docker layers are cached.

| Time | On screen | Say |
|---|---|---|
| 0:00-0:25 | Title slide with the pitch line, then a sample from `validation/samples/` | "Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic. Engineers and students now paste schematics into AI assistants. If the model misreads one value or misses one short, the board burns or the student learns the wrong thing." |
| 0:25-0:55 | `docker build -t circuitsight .` (cached), then `docker run --rm circuitsight make generate N=150 SEED=42` | "One seed generates the whole benchmark: 150 circuits across six topology families and four difficulty tiers, 479 questions. Same seed, same bytes, every time." |
| 0:55-1:25 | Open 3 images: a bridge (L4), a hand-drawn sample, a scan sample. Open one `task.json` and scroll to `netlist` and `solver_evidence` | "Each image is rendered from a netlist. The question never contains the values, so the image is required. Here is the netlist and the exact answer as a fraction from our second solver." |
| 1:25-1:55 | Open a twin group side by side (`c0004-L0`, `-L1`, `-L2`), then a minimal pair (`c0004-L0-R2` vs `c0004-M1-R2`) | "Twins: same circuit, different drawing; the answer must not change. Minimal pairs: one resistor changed from 180 to 560 ohms; the answer must change. Both are checked by re-solving the circuit." |
| 1:55-2:30 | `make validate`, scroll output to `ALL CHECKS PASSED`; then `make mutate`, show `ALL MUTATIONS CAUGHT` and `validation/mutation_report.md` | "Two independent solvers, numpy MNA and exact sympy, agree on every circuit, and ngspice confirms in Docker. Mutation testing proves the checks bite: 1627 corrupted answers, 224 doctored images and every injected solver bug are caught." |
| 2:30-3:10 | `make evaluate` with keys (or show the cached run), then `results/figures/accuracy_by_skill.png`, `perception_reasoning_gap.png`, `consistency_sensitivity.png` | "We ran four models: GPT, Gemini, Claude and open-weights Qwen-VL. [Read the top 2 findings from FINDINGS.md, with numbers.]" |
| 3:10-3:35 | `results/error_gallery.md`: one failure image with the model's wrong answer | "Here the model [ignored the open switch / misread 4k7 as 47k]. Our counterfactual solver tags this automatically." |
| 3:35-3:55 | `docker run --rm circuitsight make demo` running | "Judges can reproduce everything, tasks, validation and the full report from cached answers, with no API keys, in one command." |

Checklist before recording: keys in `.env` (never on screen), `results/cache/` committed, and a terminal theme with good contrast.
