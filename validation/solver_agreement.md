# Solver agreement study

Random circuits: **500** (seed 42, all tiers L1-L4, all families).

| Check | Result |
|---|---|
| Solver A (numpy MNA) vs Solver B (sympy exact nodal), solvable circuits | **450/450 agree (100.0%)** |
| Shorted-source circuits (closed switches across the battery: no finite solution) | 50; short confirmed by graph + tree + 1 mOhm solve: 50/50 |
| Disagreements (logged in `solver_disagreements.json`) | 0 |
| Solver C (ngspice) | not installed on this machine; runs inside Docker |

Run time: 5.3 s

## By family

| Family | Circuits | A=B |
|---|---|---|
| bridge | 56 | 56 |
| ladder | 60 | 60 |
| parallel | 99 | 99 |
| series | 82 | 82 |
| series_parallel | 65 | 65 |
| switch_led | 88 | 88 |

Agreement tolerance: relative 1e-6 / absolute 1e-9 A on every resistor and diode current, the supply current, and identical diode ON/OFF states.
