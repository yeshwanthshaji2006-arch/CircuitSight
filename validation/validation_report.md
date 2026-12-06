# Validation report

Tasks checked: **636**. Overall: **PASS** (658.8 s)

| # | Check | Result |
|---|---|---|
| 1 | JSON schema (`task_schema.json`) | 636/636 valid |
| 2 | Stored image hash matches task.json | 636/636 |
| 3 | Image consistency: re-render from netlist == stored PNG | 278/278 unique images |
| 3b | Every label visible (names, values, net labels) and every net label paired | 278/278 images (98 drawn with net labels) |
| 4 | Answer re-derived offline two independent ways (Solver A + independent rule code, Solver B + primary rule code; graph + tree for the 26 shorted-source tasks) | 636/636 |
| 5a | Layout twins: same answer, different image | 90/90 groups |
| 5b | Minimal pairs: answer changes | 58/58 pairs |
| 6 | Determinism: regenerate from seed, compare every file hash | IDENTICAL - 1273 files, digest `cc4ae120f3766092` |
| 7 | ngspice (Solver C) cross-check | ngspice not installed here (it is installed in the Docker image) |
| 8 | Solver study on 500 fresh random circuits (A vs B) | 432/432 solvable circuits agree; 37/37 shorted sources confirmed by graph + tree + 1 mOhm solve |
