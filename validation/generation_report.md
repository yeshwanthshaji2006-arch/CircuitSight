# Generation report

Seed **42**, 160 circuits requested, 160 accepted, **636 tasks**, 278 unique images, 516.0 s.

## Ground-truth and evidence gates

| Gate | Result |
|---|---|
| Solver A vs B agreement (all attempted circuits) | 241/241 (100.00%); drop rate 0.00% |
| Rejected: LED current within 0.5-2 mA of threshold | 3 |
| Rejected: orientation check failed | 0 |
| Rejected: solver failure / disagreement | 0 / 0 |
| Evidence (label visibility) pass rate | 160/160 (100.00%) |
| Layout twins: images accepted / answer mismatches | 60 / 1 |
| Minimal pairs made / not found | 58 / 7 |
| Shorted-source circuits: short proven by graph + tree + 1 mOhm solve (A/B not applicable) | 11 accepted, 0 rejected |
| Design questions dropped because their two derivations disagreed | 0 |
| Net-label check (every net label visible and paired) | part of the evidence gate above; 59 circuits drawn with net labels |
| OCR re-read of component names | tesseract not installed (runs in Docker) |
| Rejected: transistor active / near active / base near 0.7 V (ambiguous) | 21 / 15 / 5 |
| Rejected: op-amp output near a rail / regulator input near 7 V | 0 / 0 |
| Rejected: all switches open (cap 7% of circuits) | 45 |

## Balance targets

| Target | Value |
|---|---|
| L3-L5 share of tasks (target >= 50 %) | 62.9% |
| Tasks on circuits with every switch open (target <= 10 %) | 8.5% |
| Design-review answers NONE / NO, pooled (target 40-60 %) | 54.9% |
| YES share of yes/no skills | P4 66%, R6 60%, D4 35%, D5 39% |

Every tier in every drawing style:

| Tier | clean | kicad | sketch | scan |
|---|---|---|---|---|
| L1 | 50 | 20 | 11 | 5 |
| L2 | 69 | 42 | 21 | 18 |
| L3 | 62 | 37 | 13 | 30 |
| L4 | 72 | 45 | 25 | 23 |
| L5 | 51 | 10 | 24 | 8 |

## Task mix

| Skill | Tasks |
|---|---|
| D1 led_missing_resistor | 20 |
| D2 led_overcurrent | 41 |
| D3 resistor_overpower | 43 |
| D4 source_short | 20 |
| D5 gpio_overvoltage | 38 |
| P1 component_count | 59 |
| P2 value_reading | 57 |
| P3 topology | 58 |
| P4 connectivity | 59 |
| R1 equivalent_resistance | 41 |
| R2 current_voltage | 47 |
| R3 led_logic_state | 41 |
| R4 fault_reversed_led | 28 |
| R5 output_voltage | 42 |
| R6 active_led_state | 42 |

Design-review balance (target: 'no fault' between about 40 % and 60 %):

| Skill | No fault (NONE / NO) | Fault | No-fault share |
|---|---|---|---|
| D1 led_missing_resistor | 10 | 10 | 50% |
| D2 led_overcurrent | 24 | 17 | 59% |
| D3 resistor_overpower | 19 | 24 | 44% |
| D4 source_short | 13 | 7 | 65% |
| D5 gpio_overvoltage | 23 | 15 | 61% |

| Style | Tasks |
|---|---|
| clean | 304 |
| kicad | 154 |
| scan | 84 |
| sketch | 94 |

| Drawing | Tasks |
|---|---|
| net_labels | 224 |
| wires_only | 412 |

| Tier | Tasks |
|---|---|
| L1 | 86 |
| L2 | 150 |
| L3 | 142 |
| L4 | 165 |
| L5 | 93 |

| Family | Tasks |
|---|---|
| board | 93 |
| bridge | 41 |
| gpio | 95 |
| ladder | 17 |
| npn_led | 68 |
| opamp | 28 |
| parallel | 74 |
| regulator | 62 |
| series | 61 |
| series_parallel | 44 |
| switch_led | 53 |

Twin groups: 90  |  Minimal-pair groups: 58
