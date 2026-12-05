# Generation report

Seed **42**, 140 circuits requested, 140 accepted, **524 tasks**, 232 unique images, 84.0 s.

## Ground-truth and evidence gates

| Gate | Result |
|---|---|
| Solver A vs B agreement (all attempted circuits) | 130/130 (100.00%); drop rate 0.00% |
| Rejected: LED current within 0.5-2 mA of threshold | 0 |
| Rejected: orientation check failed | 0 |
| Rejected: solver failure / disagreement | 0 / 0 |
| Evidence (label visibility) pass rate | 140/140 (100.00%) |
| Layout twins: images accepted / answer mismatches | 52 / 0 |
| Minimal pairs made / not found | 40 / 2 |
| Shorted-source circuits: short proven by graph + tree + 1 mOhm solve (A/B not applicable) | 13 accepted, 0 rejected |
| Design questions dropped because their two derivations disagreed | 0 |
| Net-label check (every net label visible and paired) | part of the evidence gate above; 34 circuits drawn with net labels |
| OCR re-read of component names | tesseract not installed (runs in Docker) |

## Task mix

| Skill | Tasks |
|---|---|
| D1 led_missing_resistor | 23 |
| D2 led_overcurrent | 27 |
| D3 resistor_overpower | 44 |
| D4 source_short | 35 |
| P1 component_count | 61 |
| P2 value_reading | 69 |
| P3 topology | 62 |
| R1 equivalent_resistance | 58 |
| R2 current_voltage | 78 |
| R3 led_logic_state | 30 |
| R4 fault_reversed_led | 37 |

Design-review balance (target: 'no fault' between about 40 % and 60 %):

| Skill | No fault (NONE / NO) | Fault | No-fault share |
|---|---|---|---|
| D1 led_missing_resistor | 11 | 12 | 48% |
| D2 led_overcurrent | 17 | 10 | 63% |
| D3 resistor_overpower | 28 | 16 | 64% |
| D4 source_short | 21 | 14 | 60% |

| Style | Tasks |
|---|---|
| clean | 232 |
| kicad | 152 |
| scan | 55 |
| sketch | 85 |

| Drawing | Tasks |
|---|---|
| net_labels | 117 |
| wires_only | 407 |

| Tier | Tasks |
|---|---|
| L1 | 122 |
| L2 | 148 |
| L3 | 123 |
| L4 | 131 |

| Family | Tasks |
|---|---|
| bridge | 84 |
| ladder | 46 |
| parallel | 95 |
| series | 117 |
| series_parallel | 72 |
| switch_led | 110 |

Twin groups: 67  |  Minimal-pair groups: 40
