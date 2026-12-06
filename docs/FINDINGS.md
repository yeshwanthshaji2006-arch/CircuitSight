# Findings

Every number here is copied from `results/summary.json` (all tables: [`FINDINGS_NUMBERS.md`](FINDINGS_NUMBERS.md)); `tests/test_findings_numbers.py` fails if a percentage, gap or n below is not in it. Intervals are 95 % bootstrap CIs. Images are the actual task images; open any task in the web app to see the question, the verified answer and every model's full reply.

**Models.** Free tiers only, cost ₹0. The main model is **Gemini 3.5 Flash-Lite**: all 636 tasks, plus the 150-task text-netlist control and the 100-task no-image check. Smaller samples: Gemini 3.8 Flash (20 tasks, 20 requests/day), Qwen 3.8 27B on Groq (23 tasks before its 200K tokens/day limit), Gemma 4 31B (67 of its 150-task sample; about half the calls to its free endpoint failed and are not counted). Mistral and GitHub Models could not be run (see `results/models_check.json`). With one fully-run model, these findings describe **what a free assistant does with schematics**, not a model ranking.

---

## 1. Reading the drawing costs about 20 points: the same questions are much easier as a text netlist

On the same 150 tasks, Flash-Lite scores **68.0% [60.7%, 75.3%]** from the image and **88.7% [83.3%, 93.3%]** when the identical circuit is given as a plain-text netlist: a paired gap of **+20.7 pts [12.7%, 28.7%] (n=150)**. The gap is there in every category: perception +25.0 pts (n=40), reasoning +18.3 pts (n=60), design review +20.0 pts (n=50). The model can do the electronics; it cannot reliably *see* the circuit. The largest per-skill gaps are on which LEDs are lit (R3, +50.0 pts) and which LED is reversed (R4, +50.0 pts), each with n=10 and wide CIs. The two partly-run models show the same gap on the tasks they answered both ways: Gemma 4 31B **+25.0 pts [11.1%, 38.9%] (n=36)**, Qwen 3.8 27B **+42.9 pts [19.0%, 66.7%] (n=21)**.

![c0157-L0-R3](../tasks/c0157-L0-R3/image.png)
*`c0157-L0-R3` (L4). D1 and D2 are both lit. From the image the model reads both switches as open ("Since both switches SW1 and SW2 are open, neither LED branch has a complete circuit. NONE"); from the netlist it answers correctly.*

## 2. Closed switches are read as open, and that is the single largest error

**60** of Flash-Lite's 174 wrong answers are tagged `ignored_switch`: the answer matches what the circuit would do with a switch in the other position (tags come from re-solving counterfactual circuits). It shows up in every skill that depends on a switch: counting closed switches (P1), LED states (R3) and shorts (D4). For **shorts across the battery** (D4) the model reports only **14.3% [0.0%, 42.9%] (n=7)** of the real shorts, against **100.0%** of the short-free circuits (n=13). Given the netlist instead, D4 accuracy rises by +40.0 pts (n=10).

![c0001-L0-D4](../tasks/c0001-L0-D4/image.png)
*`c0001-L0-D4`. Both switches are drawn closed (blade resting on the contact; an open switch has its blade lifted). The model: "switch S2 is shown in the open position ... there is no direct short circuit across the battery. NO". The battery is shorted through S2.*

## 3. Crossing wires: the model is no better than always answering "connected"

The P4 question asks whether test points TP1 and TP2 are on the same net; wires that cross without a junction dot are not connected (the question says so). Flash-Lite scores **66.1% [54.2%, 78.0%] (n=59)**, exactly the score of the blind guess "YES" (66.1%). Split by the correct answer, it gets **82.0% [69.2%, 92.3%] (n=39)** of connected pairs but only **35.0% [15.0%, 60.0%] (n=20)** of not-connected ones: it follows wires straight through crossings. On the 13 one-dot minimal pairs (the same drawing with and without a junction dot), both answers are right in only 23.1% of pairs (n=13).

![c0022-L0-P4](../tasks/c0022-L0-P4/image.png)
*`c0022-L0-P4` (L5, hand-drawn). TP1 and TP2 are not connected: the signal wire crosses the column without a dot. The model: "they are connected directly by uninterrupted conducting wire ... YES".*

## 4. Accuracy halves from small circuits to full boards

From L1 (2-3 parts) to L5 (20-30-part boards with transistors, an op-amp or a 7805, and an ESP32 pin), Flash-Lite falls from **88.4% [81.4%, 94.2%] (n=86)** to **49.5% [38.7%, 60.2%] (n=93)**. L2-L4 sit in between (74.7%, 78.2%, 70.9%). On L5, about half the answers are wrong, so a free assistant's review of a real board is close to a coin flip.

![c0014-L0-D5](../tasks/c0014-L0-D5/image.png)
*`c0014-L0-D5` (L5, KiCad-like). The GPIO divider hangs off the regulator's +5V rail, so the pin sees less than 3.3 V (answer NO). The model answers YES.*

## 5. Design review misses faults far more often than it invents them

Across the five design rules, Flash-Lite misses **45.2% [34.2%, 57.5%]** of real faults (n=73 faulty circuits) but raises a false alarm on only **10.1% [4.5%, 16.9%]** of clean ones (n=89). The miss rate is highest for LED overcurrent (D2, **70.6%**, n=17) and battery shorts (D4, **85.7%**, n=7). The ESP32 overvoltage rule (D5) is the exception: **6.7%** missed (n=15), but **21.7%** false alarms (n=23). For a design-review assistant, "no problems found" is the answer to trust least.

![c0059-L0-D4](../tasks/c0059-L0-D4/image.png)
*`c0059-L0-D4` (L4). A closed switch shorts VCC to GND. The model: "the switch SW1 is currently open ... there is no complete closed path ... NO".*

## 6. One-change minimal pairs: barely above chance

A minimal pair is two drawings that differ in one thing (a switch, a value, an LED or one junction dot), so the answer must change. Flash-Lite answers both members correctly in **32.8% [22.4%, 44.8%] (n=58)** of pairs, against 25% for blind guessing on a YES/NO pair, although it gets **57.8%** of the individual drawings right. It changes its answer at all in only **53.4%** of pairs. Redrawing the *same* circuit (layout twins) is handled better: the same answer on every drawing in **83.3% [75.6%, 90.0%] (n=90)** of twin groups, every drawing correct in **70.0% [60.0%, 78.9%]**.

![c0157-M1-P4](../tasks/c0157-M1-P4/image.png)
*`c0157-M1-P4`, the one-dot twin of `c0157-L0-P4`. Adding the junction dot connects TP1 and TP2 (YES); the model answers NO for both drawings.*

## 7. Perception errors carry into reasoning

When the model answers the perception question about a drawing correctly, its reasoning and design answers on the **same image** are right **70.7% [65.7%, 75.8%]** of the time (n=297); when it got the perception question wrong, only **53.8% [41.5%, 66.1%]** (n=65). Overall, perception is **82.8%** (n=233), reasoning **62.2%** (n=241) and design review **73.5%** (n=162): a perception-minus-reasoning gap of **+20.6 pts [13.4%, 27.8%]**.

![c0077-L0-P1](../tasks/c0077-L0-P1/image.png)
*`c0077-L0-P1` (L4). The model counts 0 closed switches (answer 1), and on the same image says D1 is off (`c0077-L0-R3`, answer: D1 lit). One misread symbol, two wrong answers.*

## 8. The benchmark measures reading, not guessing

The same 100 base questions sent **without the image** score **32.0% [23.0%, 41.0%]**, against **76.0% [67.0%, 83.0%]** with it (n=100), and the best blind guesser (the most common answer per question template) scores **31.0%** on that sample. Across all 636 tasks Flash-Lite scores **72.6% [69.2%, 76.1%]** (n=636); the blind guesser scores **37.6% [34.0%, 41.3%]** and a random guesser **25.9% [22.5%, 29.4%]**. One template is still guessable without the image: "how many switches are closed" (n=10; the answer is 1 in half of them, see Limitations in TECHNICAL.md).

![c0083-L0-R1](../tasks/c0083-L0-R1/image.png)
*`c0083-L0-R1` (L4). Equivalent resistance: reference 5487 Ω. With the image the model answers 5486 Ω (correct within the 1% tolerance); without it, 1000 Ω. On R1 the blind guesser scores 2.4%.*

---

### Other models (small samples, read the CIs)
- **Gemini 3.8 Flash**: **90.0% [75.0%, 100.0%] (n=20)**. Its 20-task sample is too small to rank it against Flash-Lite.
- **Gemma 4 31B**: **64.2% [52.2%, 74.6%] (n=67)** from the image, **92.2% [85.7%, 97.4%] (n=77)** from the netlist. About half the calls to its free endpoint failed; failed calls are left out, not counted as wrong.
- **Qwen 3.8 27B (Groq)**: **52.2% [30.4%, 73.9%] (n=23)** from the image, **95.2% [85.7%, 100.0%] (n=21)** from the netlist. Its 200K tokens/day limit was used up mostly by hidden reasoning tokens.
- **Human baseline**: pending. Anyone can take the seeded 40-task set in the web app's Human mode; `report` grades it with the same checker.
