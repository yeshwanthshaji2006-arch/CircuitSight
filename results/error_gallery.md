# Error gallery

Failure cases picked automatically (one per error type where possible, frontier models first). The image is exactly what the model saw.

## gemini-flash

### c0001-L0-D4 (D4 source_short, L2) - error: `ignored_switch`

![c0001-L0-D4](figures/gallery/gemini-flash__c0001-L0-D4.png)

**Question:** Design review: with the switches exactly as drawn, is there a short circuit across the battery, that is, a path from one battery terminal to the other made only of wires and closed switches, with no resistor, LED or diode in it? Answer with exactly one word: YES or NO.

**Reference answer:** `YES`   
**Model answer:** `NO`

## groq-qwen3.8-27b

### c0001-L0-D4 (D4 source_short, L2) - error: `ignored_switch`

![c0001-L0-D4](figures/gallery/groq-qwen3.8-27b__c0001-L0-D4.png)

**Question:** Design review: with the switches exactly as drawn, is there a short circuit across the battery, that is, a path from one battery terminal to the other made only of wires and closed switches, with no resistor, LED or diode in it? Answer with exactly one word: YES or NO.

**Reference answer:** `YES`   
**Model answer:** `NO`

### c0002-L0-R2 (R2 current_voltage, L3) - error: `wrong_reasoning`

![c0002-L0-R2](figures/gallery/groq-qwen3.8-27b__c0002-L0-R2.png)

**Question:** With the switches exactly as drawn, what is the magnitude of the current through R5, in milliamperes? Assume ideal wires; a closed switch is a wire and an open switch is a break. Answer with only a number in milliamperes (mA), no units.

**Reference answer:** `3.488` mA  
**Model answer:** `0`

### c0005-L0-R4 (R4 fault_reversed_led, L2) - error: `missed_orientation`

![c0005-L0-R4](figures/gallery/groq-qwen3.8-27b__c0005-L0-R4.png)

**Question:** Which LEDs are connected backwards, that is, with the anode facing the battery's negative side so the battery can never push forward current through them? Plain diodes are not LEDs. Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none.

**Reference answer:** `D1`   
**Model answer:** `NONE`

### c0006-L0-R3 (R3 led_logic_state, L3) - error: `wrong_led_set`

![c0006-L0-R3](figures/gallery/groq-qwen3.8-27b__c0006-L0-R3.png)

**Question:** With the switches exactly as drawn, which LEDs are lit? Assume ideal parts: wires have zero resistance, a closed switch is a perfect wire and an open switch is a break. A conducting LED drops exactly 2.0 V and is lit only if its forward current exceeds 1 mA; a conducting plain diode drops exactly 0.7 V; neither conducts in reverse. Plain diodes are not LEDs. Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none.

**Reference answer:** `D1`   
**Model answer:** `NONE`
