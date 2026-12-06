# CircuitSight demo - narration and scene timings

Voice: edge-tts `en-US-AndrewNeural`, rate -5%. Times are mm:ss.s in the final video.

## intro (0:00.6 - 0:07.1) - lower third: "This is CircuitSight"

- `0:00.6` This is CircuitSight, a factory of circuit-schematic tests with physics-proven answers.

## problem (0:07.1 - 0:35.0) - lower third: "Can AI read a schematic?"

- `0:07.1` AI assistants already grade electronics homework and review circuit designs.
- `0:12.5` But a schematic is one of the hardest images to read.
- `0:16.1` If a model misses a reversed LED, a missing resistor, or a short across the battery, real parts burn.
- `0:23.8` So before you build a circuit an AI reviewed, you need to know whether it can actually read the schematic.
- `0:30.0` CircuitSight measures exactly that, with answers you can check.

## generate (0:35.0 - 1:09.5) - lower third: "One seed, 636 tasks, same bytes every time"

- `0:35.0` From a single seed, CircuitSight generates random circuits,
- `0:39.7` from a two-resistor loop to thirty-part boards with transistors, an op-amp, a 7805 regulator and an ESP32.
- `0:48.8` It draws each one in four styles: clean, KiCad, hand-drawn and scanned, with net labels and crossing wires.
- `0:57.3` Same seed, same bytes, every time.
- `1:01.0` This is the real run: 160 circuits, 636 tasks, 278 unique images.

## proof (1:09.5 - 1:47.5) - lower third: "Every answer proven by 3 solvers"

- `1:09.5` Every answer is computed from the circuit's netlist by three independent solvers:
- `1:14.9` a nodal analysis solver, an exact symbolic solver, and ngspice.
- `1:20.6` If they disagree, the task is dropped.
- `1:23.8` Here, ngspice agrees on 227 of 227 netlists, and every stored answer is re-derived two independent ways.
- `1:33.6` We also broke everything on purpose, with wrong answers, edited images and buggy solvers,
- `1:40.2` and the pipeline caught 100% of them.
- `1:43.3` 636 tasks, all verified.

## explore (1:47.5 - 2:12.5) - lower third: "15 question types, from reading to design review"

- `1:47.5` There are fifteen kinds of questions:
- `1:50.8` reading the drawing, computing from it, and design review:
- `1:55.2` is there a short, is an LED over-current,
- `1:59.0` does this ESP32 pin exceed 3.3 volts?
- `2:03.3` Every task records its skill, tier, drawing style and the exact prompt, so you can sort by difficulty and open any board.

## findings (2:12.5 - 2:56.1) - lower third: "What the model gets wrong"

- `2:12.5` Reversed LEDs are spotted only 18.8% of the time, worse than a blind guess.
- `2:19.5` Here, the LED points away from the battery's positive side, and the model still called it forward-biased.
- `2:26.6` Accuracy falls from 91% on small circuits to 60% on full boards.
- `2:32.6` Here, two wires cross without a dot, so they are not connected.
- `2:37.4` The model followed the wire straight through and answered yes.
- `2:41.3` In design review, it misses 12.9% of real faults.
- `2:46.0` When switches looked like the problem, we redrew every switch and asked again.
- `2:50.9` Nothing changed. The errors are the model's, not the drawing's.

## repro (2:56.1 - 3:17.5) - lower third: "One command, offline, no keys, ₹0"

- `2:56.1` Everything runs in Docker with one command, offline, with no API keys,
- `3:01.8` and rebuilds the benchmark, the validation and this web app exactly.
- `3:06.9` The same container passes every validation check and all 183 tests.
- `3:12.9` Total cost: zero rupees, on free tiers.

## close (3:17.5 - 3:25.6) - lower third: "CircuitSight"

- `3:17.5` CircuitSight: before you trust an AI with your circuit, check if it can read it.
- `3:22.8` Thank you.

