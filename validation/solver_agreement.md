# Solver agreement study

Random circuits: **500** (seed 42): passive tree circuits L1-L4 (all families) and, every third circuit, block-built circuits L2-L5 with an NPN transistor, op-amp, 7805 regulator or ESP32 GPIO divider (135 used; 31 skipped because the generator's ambiguity guard would reject them too).

| Check | Result |
|---|---|
| Solver A (numpy MNA) vs Solver B (sympy exact nodal), solvable circuits | **432/432 agree (100.0%)** |
| Shorted-source circuits (closed switches across the battery: no finite solution) | 37; short confirmed by graph + tree + 1 mOhm solve: 37/37 |
| Disagreements (logged in `solver_disagreements.json`) | 0 |
| Solver C (ngspice) | not installed on this machine; runs inside Docker |

Run time: 23.2 s

## By family

| Family | Circuits | A=B |
|---|---|---|
| board | 25 | 25 |
| bridge | 40 | 40 |
| gpio | 39 | 39 |
| ladder | 44 | 44 |
| npn_led | 15 | 15 |
| opamp | 16 | 16 |
| parallel | 66 | 66 |
| regulator | 40 | 40 |
| series | 55 | 55 |
| series_parallel | 42 | 42 |
| switch_led | 50 | 50 |

Agreement tolerance: relative 1e-6 / absolute 1e-9 A on every resistor and diode current, the supply current, every node voltage, identical diode ON/OFF states and identical transistor / op-amp / regulator states.
