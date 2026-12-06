# Error gallery

Failure cases picked automatically (one per error type where possible, frontier models first). The image is exactly what the model saw.

## gemini-flash-lite

### c0001-L0-D4 (D4 source_short, L2) - error: `ignored_switch`

![c0001-L0-D4](figures/gallery/gemini-flash-lite__c0001-L0-D4.png)

**Question:** Design review: with the switches exactly as drawn, is there a short circuit across the battery, that is, a path from one battery terminal to the other made only of wires and closed switches, with no resistor, LED or diode in it? Answer with exactly one word: YES or NO.

**Reference answer:** `YES`   
**Model answer:** `Looking at the schematic, switch S2 is shown in the open position. The path containing S2 connects the positive and negative terminals of the battery, but because S2 is open, this path is broken and does not conduct current. Therefore, there is no direct short circuit across the battery.  NO`

### c0006-L0-P4 (P4 connectivity, L5) - error: `missed_connection`

![c0006-L0-P4](figures/gallery/gemini-flash-lite__c0006-L0-P4.png)

**Question:** Look at test points TP1 and TP2. Are they electrically connected by wires alone, that is, on the same net? Wires that cross without a junction dot are NOT connected; a dot marks a connection. Answer with exactly one word: YES or NO.

**Reference answer:** `YES`   
**Model answer:** `Tracing the connections from TP1, the horizontal bus line goes left and connects to the top terminal of resistor R1. TP2 is located between resistor R1 and resistor R2. Since TP1 connects directly to the top of R1, and TP2 is at the bottom of R1, they are separated by resistor R1, meaning they are n`

### c0009-L0-P3 (P3 topology, L2) - error: `wrong_topology`

![c0009-L0-P3](figures/gallery/gemini-flash-lite__c0009-L0-P3.png)

**Question:** Look at how R1 and R3 are wired, regardless of switch positions. Are they connected in series, in parallel, or neither? Answer with exactly one word: series, parallel, or neither.

**Reference answer:** `neither`   
**Model answer:** `To determine the relationship between resistor R1 (part of the top branch containing R1, S1, and R2) and resistor R3 (in the middle branch), we look at their connections to the rest of the circuit.   The left terminals of both the top branch (R1-S1-R2) and the middle branch (R3) connect together at `

### c0011-L0-R4 (R4 fault_reversed_led, L4) - error: `missed_orientation`

![c0011-L0-R4](figures/gallery/gemini-flash-lite__c0011-L0-R4.png)

**Question:** Which LEDs are connected backwards, that is, with the anode facing the battery's negative side so the battery can never push forward current through them? Plain diodes are not LEDs. Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none.

**Reference answer:** `D2`   
**Model answer:** `To determine which LEDs are connected backwards (with the anode facing the negative side of the battery, meaning current cannot flow forward through them):  - The battery's positive terminal is at the top, and its negative terminal (ground) is at the bottom. - **D1** is an LED connected in the top b`

## gemini-flash

### c0057-L0-D4 (D4 source_short, L2) - error: `ignored_switch`

![c0057-L0-D4](figures/gallery/gemini-flash__c0057-L0-D4.png)

**Question:** Design review: with the switches exactly as drawn, is there a short circuit across the battery, that is, a path from one battery terminal to the other made only of wires and closed switches, with no resistor, LED or diode in it? Answer with exactly one word: YES or NO.

**Reference answer:** `YES`   
**Model answer:** `NO`

## groq-qwen3.8-27b

### c0001-L0-D4 (D4 source_short, L2) - error: `ignored_switch`

![c0001-L0-D4](figures/gallery/groq-qwen3.8-27b__c0001-L0-D4.png)

**Question:** Design review: with the switches exactly as drawn, is there a short circuit across the battery, that is, a path from one battery terminal to the other made only of wires and closed switches, with no resistor, LED or diode in it? Answer with exactly one word: YES or NO.

**Reference answer:** `YES`   
**Model answer:** `Looking at the circuit diagram:  1.  **Battery Terminals:** The battery is on the left. The top terminal connects to a node that splits into three branches. The bottom terminal connects to a common ground line. 2.  **Branch 1 (Top):** Contains resistor R1 (27k). This branch has a resistor, so it's n`

### c0002-L0-R2 (R2 current_voltage, L3) - error: `format_failure`

![c0002-L0-R2](figures/gallery/groq-qwen3.8-27b__c0002-L0-R2.png)

**Question:** With the switches exactly as drawn, what is the magnitude of the current through R5, in milliamperes? Assume ideal wires; a closed switch is a wire and an open switch is a break. Answer with only a number in milliamperes (mA), no units.

**Reference answer:** `3.488` mA  
**Model answer:** `Looking at the circuit diagram:  1.  **Identify the components and connections:**     *   There is a 6V DC voltage source.     *   There are four parallel branches connected across the voltage source.     *   **Branch 1:** Contains resistor R1 (27Ω).     *   **Branch 2:** Contains resistor R2 (47Ω).`

### c0005-L0-R6 (R6 active_led_state, L4) - error: `wrong_led_state`

![c0005-L0-R6](figures/gallery/groq-qwen3.8-27b__c0005-L0-R6.png)

**Question:** With the switches exactly as drawn, is LED D1 lit? Assume ideal parts: wires have zero resistance; a closed switch is a wire and an open switch is a break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; an NPN transistor either is off (no current) or conducts with V_BE = 0.7 V and, when saturated, V_CE = 0.2 V (current gain 100); the op-amp is ideal (no input current) and powered from +/-12 V, so its output cannot go beyond those rails; the 7805 regulator outputs 5 V when its input is at least 7 V, otherwise its input minus 2 V, and draws input current equal to its output current; the ESP32 GPIO pin draws no current. Answer with exactly one word: YES or NO.

**Reference answer:** `YES`   
**Model answer:** `Looking at the circuit diagram, specifically the branch containing LED D1: 1.  **Power Source:** The circuit is powered by a 9V battery (BT1). 2.  **Switch SW1:** The switch SW1 is shown in the **open** position. The line is broken, indicating no connection. 3.  **Path to D1:** The current path from`

### c0006-L0-R5 (R5 output_voltage, L5) - error: `wrong_reasoning`

![c0006-L0-R5](figures/gallery/groq-qwen3.8-27b__c0006-L0-R5.png)

**Question:** With the switches exactly as drawn, what is the voltage at the node labelled OUT, measured from GND, in volts? It may be negative. Assume ideal parts: wires have zero resistance; a closed switch is a wire and an open switch is a break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; an NPN transistor either is off (no current) or conducts with V_BE = 0.7 V and, when saturated, V_CE = 0.2 V (current gain 100); the op-amp is ideal (no input current) and powered from +/-12 V, so its output cannot go beyond those rails; the 7805 regulator outputs 5 V when its input is at least 7 V, otherwise its input minus 2 V, and draws input current equal to its output current; the ESP32 GPIO pin draws no current. Answer with only a number in volts, no units.

**Reference answer:** `-12` V  
**Model answer:** `Looking at the circuit, I need to determine the state of the switches and the resulting voltage at the OUT node.  1.  **Switch S1:** The schematic shows S1 as an open switch (the line is broken). Therefore, the branch with R5 and D1 is disconnected from the +5V rail. No current flows through this br`
