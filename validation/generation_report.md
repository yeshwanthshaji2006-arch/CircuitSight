# Generation report

Seed **42**, 150 circuits requested, 150 accepted, **479 tasks**, 259 unique images, 91.0 s.

## Ground-truth and evidence gates

| Gate | Result |
|---|---|
| Solver A vs B agreement (all attempted circuits) | 152/152 (100.00%); drop rate 0.00% |
| Rejected: LED current within 0.5-2 mA of threshold | 2 |
| Rejected: orientation check failed | 0 |
| Rejected: solver failure / disagreement | 0 / 0 |
| Evidence (label visibility) pass rate | 150/150 (100.00%) |
| Layout twins: images accepted / answer mismatches | 70 / 0 |
| Minimal pairs made / not found | 39 / 3 |
| OCR re-read of component names | tesseract not installed (runs in Docker) |

## Task mix

| Skill | Tasks |
|---|---|
| P1 component_count | 78 |
| P2 value_reading | 74 |
| P3 topology | 68 |
| R1 equivalent_resistance | 82 |
| R2 current_voltage | 82 |
| R3 led_logic_state | 48 |
| R4 fault_reversed_led | 47 |

| Tier | Tasks |
|---|---|
| L1 | 115 |
| L2 | 128 |
| L3 | 113 |
| L4 | 123 |

| Family | Tasks |
|---|---|
| bridge | 80 |
| ladder | 53 |
| parallel | 87 |
| series | 100 |
| series_parallel | 72 |
| switch_led | 87 |

Twin groups: 70  |  Minimal-pair groups: 39
