# Mutation testing report

Task set: 524 tasks. Verdict: **every mutation caught**.

Mutation testing deliberately breaks items and checks that the pipeline notices. A check that never fails proves nothing; these numbers show each check *can* fail.

## A. Corrupted answers vs the answer checker

| Mutation | Caught (graded wrong) |
|---|---|
| add_label | 124/124 (100%) |
| div10_decade | 205/205 (100%) |
| drop_label | 78/78 (100%) |
| just_outside_tolerance | 205/205 (100%) |
| minus_10pct | 205/205 (100%) |
| minus_one | 61/61 (100%) |
| none_instead | 78/78 (100%) |
| plus_10pct | 205/205 (100%) |
| plus_one | 61/61 (100%) |
| swap_label | 41/41 (100%) |
| wrong_enum_NO | 14/14 (100%) |
| wrong_enum_YES | 21/21 (100%) |
| wrong_enum_neither | 43/43 (100%) |
| wrong_enum_parallel | 44/44 (100%) |
| wrong_enum_series | 37/37 (100%) |
| x10_decade | 205/205 (100%) |
| **all** | **1627/1627 (100%)** |

Positive controls (true answer in other formats such as `4.7k`, `4.5 mA`, `The answer is ...`) graded correct: **1253/1253 (100%)**.

## B. Corrupted images vs the image-netlist consistency check

60 unique images; each corrupted copy is compared with a fresh render of the stored netlist.

| Mutation | Flagged | Change localised to the right label box |
|---|---|---|
| erase_net_label | 5/5 (100%) | 5/5 |
| erase_value_label | 60/60 (100%) | 60/60 |
| flip_switch_in_image_only | 27/27 (100%) | - |
| net_labels_replaced_by_wires | 6/6 (100%) | - |
| reverse_led_in_image_only | 12/12 (100%) | - |
| swap_two_value_labels | 54/54 (100%) | 54/54 |
| wrong_value_label | 60/60 (100%) | 60/60 |
| **all** | **224/224 (100%)** | |

## C. Bugs injected into Solver A vs the A-B agreement gate

Each bug is applied to Solver A's view of every unique task netlist; Solver B solves the true circuit. 'No effect' means the bug did not change any current in that circuit (e.g. an inverted switch in a branch that carries no current either way), so no check could or should fire.

| Injected bug | Applicable circuits | Changed the result | Caught by A-B gate | No effect |
|---|---|---|---|---|
| parallel_pair_treated_as_series | 44 | 44 | 44/44 (100%) | 0 |
| switch_states_inverted | 116 | 111 | 111/111 (100%) | 5 |
| resistor_stamp_doubled_conductance | 203 | 160 | 160/160 (100%) | 43 |
| led_forward_drop_1p8V_instead_of_2V | 72 | 34 | 34/34 (100%) | 38 |

## D. Tampered task files

| Tampering | Caught |
|---|---|
| Stored answer changed | 524/524 (100%) (offline re-derivation) |
| One resistor value changed in the netlist only | 524/524 (100%) (spec-netlist consistency) |
| Untouched tasks passing both checks (no false alarms) | 524/524 (100%) |

## E. Bugs injected into the design-review rules vs the independent derivation

Each design-review answer is derived twice by separately written code (D1/D4: wiring graph vs structure tree; D2/D3: rule on Solver B vs a re-implementation on Solver A). Here the primary derivation is replaced by a plausible buggy version; every bug that changes an answer must be caught by disagreement with the independent derivation.

| Skill: injected bug | Applicable tasks | Changed the answer | Caught | No effect |
|---|---|---|---|---|
| D1:any_resistor_counts_as_limiting | 23 | 12 | 12/12 (100%) | 11 |
| D1:series_test_merges_3way_nodes | 23 | 3 | 3/3 (100%) | 20 |
| D2:reverse_current_counted | 27 | 0 | 0/0 (0%) | 27 |
| D2:threshold_compared_in_amps | 27 | 10 | 10/10 (100%) | 17 |
| D3:power_as_I_times_R | 44 | 27 | 27/27 (100%) | 17 |
| D3:unit_slip_mA_and_10x_rating | 44 | 15 | 15/15 (100%) | 29 |
| D4:direct_switch_only | 35 | 0 | 0/0 (0%) | 35 |
| D4:ignores_switch_positions | 35 | 7 | 7/7 (100%) | 28 |
