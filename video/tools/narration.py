# Each scene: list of (display text, text sent to TTS). Display text is what the subtitles show.
SCENES = [
 ("intro", "This is CircuitSight", [
  ("This is CircuitSight, a factory of circuit-schematic tests with physics-proven answers.",
   "This is Circuit Sight, a factory of circuit-schematic tests with physics-proven answers.")]),
 ("problem", "Can AI read a schematic?", [
  ("AI assistants already grade electronics homework and review circuit designs.", None),
  ("But a schematic is one of the hardest images to read.", None),
  ("If a model misses a reversed LED, a missing resistor, or a short across the battery, real parts burn.", None),
  ("So before you build a circuit an AI reviewed, you need to know whether it can actually read the schematic.", None),
  ("CircuitSight measures exactly that, with answers you can check.", "Circuit Sight measures exactly that, with answers you can check.")]),
 ("generate", "One seed, 636 tasks, same bytes every time", [
  ("From a single seed, CircuitSight generates random circuits,", "From a single seed, Circuit Sight generates random circuits,"),
  ("from a two-resistor loop to thirty-part boards with transistors, an op-amp, a 7805 regulator and an ESP32.",
   "from a two-resistor loop to thirty-part boards with transistors, an op-amp, a seventy-eight-oh-five regulator and an E-S-P thirty-two."),
  ("It draws each one in four styles: clean, KiCad, hand-drawn and scanned, with net labels and crossing wires.",
   "It draws each one in four styles: clean, Kai-CAD, hand-drawn and scanned, with net labels and crossing wires."),
  ("Same seed, same bytes, every time.", None),
  ("This is the real run: 160 circuits, 636 tasks, 278 unique images.",
   "This is the real run: one hundred sixty circuits, six hundred thirty-six tasks, two hundred seventy-eight unique images.")]),
 ("proof", "Every answer proven by 3 solvers", [
  ("Every answer is computed from the circuit's netlist by three independent solvers:", None),
  ("a nodal analysis solver, an exact symbolic solver, and ngspice.", "a nodal analysis solver, an exact symbolic solver, and N-G-spice."),
  ("If they disagree, the task is dropped.", None),
  ("Here, ngspice agrees on 227 of 227 netlists, and every stored answer is re-derived two independent ways.",
   "Here, N-G-spice agrees on two hundred twenty-seven of two hundred twenty-seven netlists, and every stored answer is re-derived two independent ways."),
  ("We also broke everything on purpose, with wrong answers, edited images and buggy solvers,", None),
  ("and the pipeline caught 100% of them.", "and the pipeline caught a hundred percent of them."),
  ("636 tasks, all verified.", "Six hundred thirty-six tasks, all verified.")]),
 ("explore", "15 question types, from reading to design review", [
  ("There are fifteen kinds of questions:", None),
  ("reading the drawing, computing from it, and design review:", None),
  ("is there a short, is an LED over-current,", "is there a short, is an L-E-D over-current,"),
  ("does this ESP32 pin exceed 3.3 volts?", "does this E-S-P thirty-two pin exceed three point three volts?"),
  ("Every task records its skill, tier, drawing style and the exact prompt, so you can sort by difficulty and open any board.", None)]),
 ("findings", "What the model gets wrong", [
  ("Reversed LEDs are spotted only 18.8% of the time, worse than a blind guess.",
   "Reversed L-E-Ds are spotted only eighteen point eight percent of the time, worse than a blind guess."),
  ("Here, the LED points away from the battery's positive side, and the model still called it forward-biased.",
   "Here, the L-E-D points away from the battery's positive side, and the model still called it forward-biased."),
  ("Accuracy falls from 91% on small circuits to 60% on full boards.",
   "Accuracy falls from ninety-one percent on small circuits to sixty percent on full boards."),
  ("Here, two wires cross without a dot, so they are not connected.", None),
  ("The model followed the wire straight through and answered yes.", None),
  ("In design review, it misses 12.9% of real faults.", "In design review, it misses twelve point nine percent of real faults."),
  ("When switches looked like the problem, we redrew every switch and asked again.", None),
  ("Nothing changed. The errors are the model's, not the drawing's.", None)]),
 ("repro", "One command, offline, no keys, ₹0", [
  ("Everything runs in Docker with one command, offline, with no API keys,", "Everything runs in Docker with one command, offline, with no A-P-I keys,"),
  ("and rebuilds the benchmark, the validation and this web app exactly.", None),
  ("The same container passes every validation check and all 183 tests.", "The same container passes every validation check and all one hundred eighty-three tests."),
  ("Total cost: zero rupees, on free tiers.", None)]),
 ("close", "CircuitSight", [
  ("CircuitSight: before you trust an AI with your circuit, check if it can read it.",
   "Circuit Sight: before you trust an A-I with your circuit, check if it can read it."),
  ("Thank you.", None)]),
]
