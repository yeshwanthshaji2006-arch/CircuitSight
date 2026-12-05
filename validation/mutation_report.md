# Mutation testing report

Task set: 479 tasks. Verdict: **every mutation caught**.

Mutation testing deliberately breaks items and checks that the pipeline notices. A check that never fails proves nothing; these numbers show each check *can* fail.

## A. Corrupted answers vs the answer checker

| Mutation | Caught (graded wrong) |
|---|---|
| add_label | 77/77 (100%) |
| div10_decade | 238/238 (100%) |
| drop_label | 59/59 (100%) |
| just_outside_tolerance | 238/238 (100%) |
| minus_10pct | 238/238 (100%) |
| minus_one | 78/78 (100%) |
| none_instead | 59/59 (100%) |
| plus_10pct | 238/238 (100%) |
| plus_one | 78/78 (100%) |
| swap_label | 41/41 (100%) |
| wrong_enum_neither | 43/43 (100%) |
| wrong_enum_parallel | 50/50 (100%) |
| wrong_enum_series | 43/43 (100%) |
| x10_decade | 238/238 (100%) |
| **all** | **1718/1718 (100%)** |

Positive controls (true answer in other formats such as `4.7k`, `4.5 mA`, `The answer is ...`) graded correct: **1196/1196 (100%)**.

## B. Corrupted images vs the image-netlist consistency check

60 unique images; each corrupted copy is compared with a fresh render of the stored netlist.

| Mutation | Flagged | Change localised to the right label box |
|---|---|---|
| erase_value_label | 60/60 (100%) | 60/60 |
| flip_switch_in_image_only | 24/24 (100%) | - |
| reverse_led_in_image_only | 21/21 (100%) | - |
| swap_two_value_labels | 56/56 (100%) | 56/56 |
| wrong_value_label | 60/60 (100%) | 60/60 |
| **all** | **221/221 (100%)** | |

## C. Bugs injected into Solver A vs the A-B agreement gate

Each bug is applied to Solver A's view of every unique task netlist; Solver B solves the true circuit. 'No effect' means the bug did not change any current in that circuit (e.g. an inverted switch in a branch that carries no current either way), so no check could or should fire.

| Injected bug | Applicable circuits | Changed the result | Caught by A-B gate | No effect |
|---|---|---|---|---|
| parallel_pair_treated_as_series | 72 | 72 | 72/72 (100%) | 0 |
| switch_states_inverted | 121 | 121 | 121/121 (100%) | 0 |
| resistor_stamp_doubled_conductance | 240 | 185 | 185/185 (100%) | 55 |
| led_forward_drop_1p8V_instead_of_2V | 90 | 44 | 44/44 (100%) | 46 |

## D. Tampered task files

| Tampering | Caught |
|---|---|
| Stored answer changed | 479/479 (100%) (offline re-derivation) |
| One resistor value changed in the netlist only | 479/479 (100%) (spec-netlist consistency) |
| Untouched tasks passing both checks (no false alarms) | 479/479 (100%) |
