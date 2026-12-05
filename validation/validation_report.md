# Validation report

Tasks checked: **524**. Overall: **PASS** (122.4 s)

| # | Check | Result |
|---|---|---|
| 1 | JSON schema (`task_schema.json`) | 524/524 valid |
| 2 | Stored image hash matches task.json | 524/524 |
| 3 | Image consistency: re-render from netlist == stored PNG | 232/232 unique images |
| 3b | Every label visible (names, values, net labels) and every net label paired | 232/232 images (54 drawn with net labels) |
| 4 | Answer re-derived offline two independent ways (Solver A + independent rule code, Solver B + primary rule code; graph + tree for the 34 shorted-source tasks) | 524/524 |
| 5a | Layout twins: same answer, different image | 67/67 groups |
| 5b | Minimal pairs: answer changes | 40/40 pairs |
| 6 | Determinism: regenerate from seed, compare every file hash | IDENTICAL - 1049 files, digest `5b1a4899aa349788` |
| 7 | ngspice (Solver C) cross-check | ngspice not installed here (it is installed in the Docker image) |
| 8 | Solver study on 500 fresh random circuits (A vs B) | 450/450 solvable circuits agree; 50/50 shorted sources confirmed by graph + tree + 1 mOhm solve |
