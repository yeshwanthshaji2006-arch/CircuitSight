# Error gallery

Failure cases picked automatically (one per error type where possible, frontier models first). The image is exactly what the model saw.

## gemini-flash-lite

### c0004-L2-D2 (D2 led_overcurrent, L3) - error: `ignored_switch`

![c0004-L2-D2](figures/gallery/gemini-flash-lite__c0004-L2-D2.png)

**Question:** Design review: every LED is rated for a maximum forward current of 20 mA. With the switches exactly as drawn, which LEDs carry more than 20 mA? Assume ideal parts: wires have zero resistance, a closed switch is a perfect wire and an open switch is a break. A conducting LED drops exactly 2.0 V and is lit only if its forward current exceeds 1 mA; a conducting plain diode drops exactly 0.7 V; neither conducts in reverse. Plain diodes are not LEDs. Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none.

**Reference answer:** `NONE`   
**Model answer:** `To find which LED carries more than 20 mA: - SW2 is closed, connecting 12V through $R_3$ ($330\,\Omega$) and LED D2 to ground. Current for D2 = $(12\text{V} - 2\text{V}) / 330\,\Omega \approx 30.3\text{ mA}$, which exceeds 20 mA. - SW1 is closed, supplying base current to transistor Q1 through $R_1$`

### c0009-L0-P3 (P3 topology, L2) - error: `wrong_topology`

![c0009-L0-P3](figures/gallery/gemini-flash-lite__c0009-L0-P3.png)

**Question:** Look at how R1 and R3 are wired, regardless of switch positions. Are they connected in series, in parallel, or neither? Answer with exactly one word: series, parallel, or neither.

**Reference answer:** `neither`   
**Model answer:** `To determine how resistors R1 and R3 are connected, we trace their terminals.   - The left terminal of R1 connects directly to the top node, which is tied to the positive terminal of the 5V source. - The left terminal of R3 connects to a node immediately below the top node, but following the wire, i`

### c0011-L0-D1 (D1 led_missing_resistor, L4) - error: `false_alarm`

![c0011-L0-D1](figures/gallery/gemini-flash-lite__c0011-L0-D1.png)

**Question:** Design review: every LED needs its own current-limiting resistor, that is, a resistor wired in series with that LED alone so that it always carries exactly the same current as the LED. Ignore the switch positions. Which LEDs have no such resistor? Plain diodes are not LEDs. Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none.

**Reference answer:** `NONE`   
**Model answer:** `To determine which LEDs have an exclusive series resistor (carrying the exact same current), let's trace each LED path (ignoring switch positions):  - **D1** is in series with resistor **R1**. Thus, D1 has its own current-limiting resistor. - **D2** is in series with **R2**, **R3**, and **R5** (alon`

### c0011-L0-R4 (R4 fault_reversed_led, L4) - error: `missed_orientation`

![c0011-L0-R4](figures/gallery/gemini-flash-lite__c0011-L0-R4.png)

**Question:** Which LEDs are connected backwards, that is, with the anode facing the battery's negative side so the battery can never push forward current through them? Plain diodes are not LEDs. Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none.

**Reference answer:** `D2`   
**Model answer:** `To determine which LEDs are connected backwards (with the anode facing the negative side of the battery, i.e., pointing towards ground), we trace the paths from the positive terminal (top, 12V) to the negative terminal (ground):  - The battery's positive terminal connects to the node before R1.  - D`

## gemma-4-31b

### c0006-L0-R5 (R5 output_voltage, L5) - error: `wrong_reasoning`

![c0006-L0-R5](figures/gallery/gemma-4-31b__c0006-L0-R5.png)

**Question:** With the switches exactly as drawn, what is the voltage at the node labelled OUT, measured from GND, in volts? It may be negative. Assume ideal parts: wires have zero resistance; a closed switch is a wire and an open switch is a break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; an NPN transistor either is off (no current) or conducts with V_BE = 0.7 V and, when saturated, V_CE = 0.2 V (current gain 100); the op-amp is ideal (no input current) and powered from +/-12 V, so its output cannot go beyond those rails; the 7805 regulator outputs 5 V when its input is at least 7 V, otherwise its input minus 2 V, and draws input current equal to its output current; the ESP32 GPIO pin draws no current. Answer with only a number in volts, no units.

**Reference answer:** `-12` V  
**Model answer:** `*   12V supply.     *   U1 (7805 regulator): Input = 12V, Output = 5V.     *   R1 (1000Ω) and R2 (2.7kΩ) form a voltage divider from +5V.     *   R3 (470Ω) and R4 (1200Ω) form a voltage divider from 12V.     *   S1 is open.     *   S2 is open.     *   D1, D2, D3 are LEDs.     *   U2 is an op-amp pow`

### c0023-L0-R5 (R5 output_voltage, L2) - error: `format_failure`

![c0023-L0-R5](figures/gallery/gemma-4-31b__c0023-L0-R5.png)

**Question:** With the switches exactly as drawn, what is the voltage at the ESP32 GPIO pin, measured from GND, in volts? It may be negative. Assume ideal parts: wires have zero resistance; a closed switch is a wire and an open switch is a break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; an NPN transistor either is off (no current) or conducts with V_BE = 0.7 V and, when saturated, V_CE = 0.2 V (current gain 100); the op-amp is ideal (no input current) and powered from +/-12 V, so its output cannot go beyond those rails; the 7805 regulator outputs 5 V when its input is at least 7 V, otherwise its input minus 2 V, and draws input current equal to its output current; the ESP32 GPIO pin draws no current. Answer with only a number in volts, no units.

**Reference answer:** `8.667` V  
**Model answer:** `*   Battery: 9V     *   R1 = 1500 Ω     *   R2 = 39000 Ω     *   R3 = 470 Ω     *   R4 = 3300 Ω     *   The circuit has a voltage divider (R1 and R2) and another voltage divider (R3 and R4).     *   Wait, let's look closer at the connections.     *   The 9V battery is connected to the top rail.     `

### c0029-L0-D2 (D2 led_overcurrent, L4) - error: `ignored_switch`

![c0029-L0-D2](figures/gallery/gemma-4-31b__c0029-L0-D2.png)

**Question:** Design review: every LED is rated for a maximum forward current of 20 mA. With the switches exactly as drawn, which LEDs carry more than 20 mA? Assume ideal parts: wires have zero resistance, a closed switch is a perfect wire and an open switch is a break. A conducting LED drops exactly 2.0 V and is lit only if its forward current exceeds 1 mA; a conducting plain diode drops exactly 0.7 V; neither conducts in reverse. Plain diodes are not LEDs. Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none.

**Reference answer:** `D1, D2`   
**Model answer:** `*   Battery BT1: 9V.     *   LEDs: D1, D2, D3.     *   LED forward voltage drop ($V_f$): 2.0V.     *   LED max current: 20mA.     *   LED lit if $I > 1\text{mA}$.     *   Plain diodes: $V_f = 0.7\text{V}$ (none present in this circuit).     *   Switches: SW1 (open), SW2 (open).     *   Resistors: R1`

### c0029-L0-P4 (P4 connectivity, L4) - error: `crossing_read_as_junction`

![c0029-L0-P4](figures/gallery/gemma-4-31b__c0029-L0-P4.png)

**Question:** Look at test points TP1 and TP2. Are they electrically connected by wires alone, that is, on the same net? Wires that cross without a junction dot are NOT connected; a dot marks a connection. Answer with exactly one word: YES or NO.

**Reference answer:** `NO`   
**Model answer:** `The user wants to know if test points TP1 and TP2 are electrically connected by wires alone (on the same net).  1.  **Locate TP1**: TP1 is a small circle on a horizontal wire. 2.  **Locate TP2**: TP2 is a small circle on a vertical wire. 3.  **Trace the connection from TP1**:     *   TP1 is on a hor`

## groq-qwen3.8-27b

### c0023-L0-R5 (R5 output_voltage, L2) - error: `wrong_reasoning`

![c0023-L0-R5](figures/gallery/groq-qwen3.8-27b__c0023-L0-R5.png)

**Question:** With the switches exactly as drawn, what is the voltage at the ESP32 GPIO pin, measured from GND, in volts? It may be negative. Assume ideal parts: wires have zero resistance; a closed switch is a wire and an open switch is a break; a conducting LED drops exactly 2.0 V and is lit only above 1 mA; an NPN transistor either is off (no current) or conducts with V_BE = 0.7 V and, when saturated, V_CE = 0.2 V (current gain 100); the op-amp is ideal (no input current) and powered from +/-12 V, so its output cannot go beyond those rails; the 7805 regulator outputs 5 V when its input is at least 7 V, otherwise its input minus 2 V, and draws input current equal to its output current; the ESP32 GPIO pin draws no current. Answer with only a number in volts, no units.

**Reference answer:** `8.667` V  
**Model answer:** `Looking at the circuit diagram:  1.  **Power Source:** There is a 9V DC source connected to the top rail. The bottom rail is connected to Ground (GND). 2.  **Resistor Network:**     *   There is a branch with resistors R1 (1500 Ω) and R2 (39000 Ω) in series. This branch is connected across the 9V su`
