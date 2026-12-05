# Solver agreement study

Random circuits: **500** (seed 42, all tiers L1-L4, all families).

| Check | Result |
|---|---|
| Solver A (numpy MNA) vs Solver B (sympy exact nodal) | **500/500 agree (100.0%)** |
| Disagreements (logged in `solver_disagreements.json`) | 0 |
| Solver C (ngspice) | not installed on this machine; runs inside Docker |

Run time: 10.2 s

## By family

| Family | Circuits | A=B |
|---|---|---|
| bridge | 63 | 63 |
| ladder | 65 | 65 |
| parallel | 105 | 105 |
| series | 88 | 88 |
| series_parallel | 75 | 75 |
| switch_led | 104 | 104 |

Agreement tolerance: relative 1e-6 / absolute 1e-9 A on every resistor and diode current, the supply current, and identical diode ON/OFF states.
