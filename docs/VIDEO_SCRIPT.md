# Walkthrough video script (3:30 - 4:00)

Record at 1920×1080. Use the web app (`make app`, then open http://localhost:8000) for most of the video and a terminal for the reproducibility shots. Increase the browser zoom and the terminal font size. Build the Docker image once beforehand so its layers are cached. Never show `.env` on screen.

| Time | On screen | Say |
|---|---|---|
| 0:00-0:20 | Web app **Home**, then the L5 board (`validation/samples/c0014-L0-D5.png`) | "Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the schematic. Students and engineers paste schematics into AI assistants. One misread value or one missed overvoltage burns a part or fries a microcontroller pin." |
| 0:20-0:50 | **Generate** page: one example per tier × style. Hover over an L1, an L3 hand-drawn and an L5 scanned board | "CircuitSight is a seeded factory, not a fixed dataset. From one seed it draws 160 circuits, from a two-resistor loop to 30-part boards with transistors, an op-amp, a 7805 and an ESP32, in four styles, and asks 636 questions. A new seed gives a test set no model has seen." |
| 0:50-1:20 | **Explore** → open the L5 GPIO task → **Task detail**: question, verified answer, netlist, solver evidence | "Every answer is proven. Two independent solvers, numpy and exact sympy, must agree, and ngspice confirms in Docker. Every label the question needs is pixel-checked as visible. This question needs the divider on the 5-volt rail, two resistor values, and the fact that a wire crossing without a dot is not a connection." |
| 1:20-1:45 | On the task page, click the layout twin, then the one-dot minimal pair | "Twins redraw the same circuit: the answer must not change. Minimal pairs change one thing, here a single junction dot: the answer must change. Both are re-solved." |
| 1:45-2:10 | Terminal: `docker run --rm circuitsight make demo` (sped up), stop on `ALL CHECKS PASSED` and `ALL MUTATIONS CAUGHT`; cut to `validation/mutation_report.md` | "Mutation tests prove the checks bite: 1875 corrupted answers, 250 doctored images, every injected solver bug and every broken design rule are caught. The whole run, tasks, validation and report, needs no API keys." |
| 2:10-3:00 | **Results** page: overall table with CIs, then the text-vs-image and pair-accuracy figures | "We ran free-tier models only, at zero cost: [models]. [Finding 1, with its number, CI and n.] [Finding 2: the text-vs-image gap, which is the cost of reading the drawing.] [Finding 3: pair accuracy against the 25 % chance line.]" |
| 3:00-3:25 | **Failure gallery**: one wrong answer with its error tag | "Here the model [read a crossing as a junction / ignored the open switch / missed the 3.3-volt overvoltage]. Our counterfactual solver tags the error automatically." |
| 3:25-3:45 | **Human mode**: answer one task, show the progress bar and the download button | "Anyone can take the same 40-task test in Human mode, graded by the same checker, as a human baseline." |
| 3:45-4:00 | Back to Home | "CircuitSight: proven answers, fresh circuits, and a clear map of where AI misreads schematics. Everything is in the repo." |

Checklist before recording: `results/` and `results/cache/` committed, site rebuilt (`make site`), keys in `.env` and never on screen, and a high-contrast terminal theme.
