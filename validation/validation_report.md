# Validation report

Tasks checked: **479**. Overall: **PASS** (148.3 s)

| # | Check | Result |
|---|---|---|
| 1 | JSON schema (`task_schema.json`) | 479/479 valid |
| 2 | Stored image hash matches task.json | 479/479 |
| 3 | Image consistency: re-render from netlist == stored PNG | 259/259 unique images |
| 4 | Answer re-derived offline by Solver A and Solver B | 479/479 |
| 5a | Layout twins: same answer, different image | 70/70 groups |
| 5b | Minimal pairs: answer changes | 39/39 pairs |
| 6 | Determinism: regenerate from seed, compare every file hash | IDENTICAL - 959 files, digest `280393e03514453c` |
| 7 | ngspice (Solver C) cross-check | ngspice not installed here (it is installed in the Docker image) |
| 8 | Solver study on fresh random circuits (A vs B) | 500/500 agree |
