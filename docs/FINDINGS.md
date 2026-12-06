# Findings

Every number here is copied from `results/summary.json` (all tables: [`FINDINGS_NUMBERS.md`](FINDINGS_NUMBERS.md)); `tests/test_findings_numbers.py` fails if a percentage, gap or n below is not in it. Intervals are 95 % bootstrap CIs. Images are the actual task images; open any task in the web app to see the question, the verified answer and every model's full reply.

**Models and coverage.** Free tiers only, cost ₹0. The main model is **Gemini 3.5 Flash-Lite**. After the switch legibility audit (finding 1) every drawing with a switch was redrawn and re-asked, and only answers given on the final drawings are counted. Flash-Lite's free daily quota ran out part-way: it has answered **all 221 tasks without a switch and a seeded random 111 of the 415 with one, 332 tasks in total**. The other 304 resume from the cache when the quota resets (`evaluate` picks up where it stopped). Because switch tasks are under-represented, the overall score of this run is not comparable to a full-benchmark score; the findings below compare like with like (same tasks, same slice, or paired). The text-netlist control (150 tasks) and the no-image check (100 tasks) do not depend on the drawing and are complete. Smaller samples: Gemini 3.8 Flash, Gemma 4 31B and Qwen 3.8 27B (see the end). Mistral and GitHub Models could not be run (see `results/models_check.json`). With one main model, these findings describe **what a free assistant does with schematics**, not a model ranking.

---

## 1. Switch errors are the model's, not the drawing's

"Ignored switch" (an answer that matches the circuit with a switch in the other position) was the most common error, so the drawing was audited first. The first closed-switch symbol passed a pixel test but, by eye, looked like an open switch; it was replaced by one that cannot be confused (closed = blade flat from contact to contact, open = blade lifted about 40 degrees; audit on the Method page and in `validation/switch_audit/`). On the **111 switch tasks asked on both drawings**, Flash-Lite scored **67.6% [58.6%, 75.7%]** on the old symbol and **66.7% [58.6%, 74.8%]** on the new one: a paired change of **-0.9 pts [-7.2%, 5.4%] (n=111)**. The clearer drawing did not help, and "ignored switch" is still the largest error tag on the final drawings (12 of the 67 wrong answers).

![c0050-L0-D4](../tasks/c0050-L0-D4/image.png)
*`c0050-L0-D4` (L3, KiCad-like). SW2 is drawn closed (blade flat between its contacts) and shorts the battery. The model: "switches (SW1 and SW2) are open ... There is no purely resistive-free wire path directly across the battery terminals. NO".*

## 2. A reversed LED is almost never spotted, worse than guessing

Asked which LEDs are wired backwards (R4), Flash-Lite is right **18.8% [0.0%, 37.5%] (n=16)** of the time, below the **42.9%** that the blind "most common answer" guesser scores on the same question. It traces the circuit, then declares every LED forward-biased: "missed orientation" accounts for 11 of its wrong answers, even on a three-part loop.

![c0040-L0-R4](../tasks/c0040-L0-R4/image.png)
*`c0040-L0-R4` (L1). D1's triangle points away from the battery's + side, so it is reversed. The model: "the diode is forward-biased and not connected backwards. NONE".*

## 3. Accuracy falls from small circuits to full boards

From L1 (2-3 parts) to L5 (20-30-part boards with transistors, an op-amp or a 7805, and an ESP32 pin), Flash-Lite falls from **91.4% [84.3%, 97.1%] (n=70)** to **60.0% [43.3%, 76.7%] (n=30)**, with L2-L4 in between (81.6%, 81.2%, 71.7%). Each tier is compared on the questions answered in that tier.

## 4. Crossing wires are read as connected

The P4 question asks whether test points TP1 and TP2 are on the same net; wires that cross without a junction dot are not connected (the question says so). Flash-Lite gets **85.7% [64.3%, 100.0%] (n=14)** of connected pairs but only **50.0% [20.0%, 80.0%] (n=10)** of not-connected ones: it follows wires straight through crossings. On the same board redrawn three times (`c0038`, L0, L1 and L2), it makes the same mistake on every drawing.

![c0038-L0-P4](../tasks/c0038-L0-P4/image.png)
*`c0038-L0-P4` (L5). TP1 and TP2 are not connected. The model: "Following this same continuous horizontal wire to the right, it directly connects to TP1 without passing through any components. YES".*

## 5. Reading is mostly fine on these tasks; reasoning is where it breaks

On the final drawings Flash-Lite answers **89.3% [83.6%, 94.3%] (n=122)** of perception questions (count, read a value, series or parallel, connectivity) but only **67.7% [60.2%, 75.9%] (n=133)** of reasoning questions: a gap of **+21.7 pts [12.3%, 31.1%]**. Given the same circuits as a text netlist instead of an image, it gains only **+5.8 pts [-2.9%, 14.5%] (n=69)** overall (reasoning **+10.7 pts**, n=28), and the interval includes zero. So on the tasks answered so far, the text netlist does not rescue it: the errors are in the electronics, not only in reading the picture. The 81 control tasks that contain a switch are among those still to be re-asked.

## 6. Design review: misses and false alarms are about equally likely

Across the five design rules, Flash-Lite misses **12.9% [3.2%, 25.8%]** of real faults (n=31 faulty circuits) and raises a false alarm on **13.0% [4.3%, 23.9%]** of clean ones (n=46). The ESP32 overvoltage rule (D5) has the most false alarms (**33.3%**, n=6). Most of the battery-short (D4) and LED-overcurrent (D2) faults depend on switches and are among the tasks still to be re-asked, so this balance may shift.

## 7. One-change minimal pairs: above chance, far from reliable

A minimal pair is two drawings that differ in one thing (a switch, a value, an LED or one junction dot), so the answer must change. Flash-Lite answers both members correctly in **43.3% [26.7%, 60.0%] (n=30)** of pairs (25% for blind guessing on a YES/NO pair) and changes its answer at all in **66.7%** of them. Redrawing the *same* circuit is handled better: the same answer on every drawing in **84.3% [72.5%, 94.1%] (n=51)** of twin groups.

## 8. The benchmark measures reading, not guessing

The same 100 base questions sent **without the image** score **32.0% [23.0%, 41.0%]** (n=100), against **82.8% [72.4%, 91.4%]** with it (n=58, the ones answered on the final drawings); the best blind guesser scores **31.0%** on that sample. Across all 636 tasks the blind guesser scores **37.6% [34.0%, 41.3%]** and a random guesser **25.9% [22.5%, 29.4%]** (n=636). One template is still guessable without the image: "how many switches are closed" (n=10; the answer is 1 in half of them, see Limitations in TECHNICAL.md).

![c0083-L0-R1](../tasks/c0083-L0-R1/image.png)
*`c0083-L0-R1` (L4). Equivalent resistance: reference 5487 Ω. With the image the model answers 5486 Ω (correct within the 1% tolerance); without it, 1000 Ω.*

---

### Other models (small samples, read the CIs)
- **Gemini 3.8 Flash**: **100.0% [100.0%, 100.0%] (n=5)** from the image. 20 requests/day; its daily quota was used up before the redrawn switch tasks could be re-asked.
- **Gemma 4 31B**: **73.3% [60.0%, 86.7%] (n=45)** from the image, **92.2% [85.7%, 97.4%] (n=77)** from the netlist; on the tasks answered both ways the netlist adds **+24.1 pts [3.5%, 44.8%] (n=29)**. Its free endpoint was slow and often overloaded (HTTP 503), and failed calls are left out, not counted as wrong.
- **Qwen 3.8 27B (Groq)**: **70.0% [40.0%, 100.0%] (n=10)** from the image, **95.2% [85.7%, 100.0%] (n=21)** from the netlist; on the tasks answered both ways the netlist adds **+14.3 pts [0.0%, 42.9%] (n=7)**. Its 200K tokens/day limit was used up mostly by hidden reasoning tokens.
- **Human baseline**: pending. Anyone can take the seeded 40-task set in the web app's Human mode; `report` grades it with the same checker.
