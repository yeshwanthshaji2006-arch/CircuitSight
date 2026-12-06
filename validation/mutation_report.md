# Mutation testing report

Task set: 636 tasks. Verdict: **every mutation caught**.

Mutation testing deliberately breaks items and checks that the pipeline notices. A check that never fails proves nothing; these numbers show each check *can* fail.

## A. Corrupted answers vs the answer checker

| Mutation | Caught (graded wrong) |
|---|---|
| add_label | 125/125 (100%) |
| div10_decade | 187/187 (100%) |
| drop_label | 99/99 (100%) |
| just_outside_tolerance | 187/187 (100%) |
| minus_10pct | 187/187 (100%) |
| minus_one | 59/59 (100%) |
| none_instead | 99/99 (100%) |
| nonexistent_label | 173/173 (100%) |
| plus_10pct | 187/187 (100%) |
| plus_one | 59/59 (100%) |
| swap_label | 51/51 (100%) |
| wrong_enum_NO | 86/86 (100%) |
| wrong_enum_YES | 73/73 (100%) |
| wrong_enum_neither | 41/41 (100%) |
| wrong_enum_parallel | 34/34 (100%) |
| wrong_enum_series | 41/41 (100%) |
| x10_decade | 187/187 (100%) |
| **all** | **1875/1875 (100%)** |

Positive controls (true answer in other formats such as `4.7k`, `4.5 mA`, `The answer is ...`) graded correct: **1459/1459 (100%)**.

## B. Corrupted images vs the image-netlist consistency check

60 unique images; each corrupted copy is compared with a fresh render of the stored netlist.

| Mutation | Flagged | Change localised to the right label box |
|---|---|---|
| erase_net_label | 2/2 (100%) | 2/2 |
| erase_value_label | 60/60 (100%) | 60/60 |
| flip_switch_in_image_only | 41/41 (100%) | - |
| net_labels_replaced_by_wires | 24/24 (100%) | - |
| reverse_led_in_image_only | 7/7 (100%) | - |
| swap_two_value_labels | 56/56 (100%) | 54/56 |
| wrong_value_label | 60/60 (100%) | 59/60 |
| **all** | **250/250 (100%)** | |

## C. Bugs injected into Solver A vs the A-B agreement gate

Each bug is applied to Solver A's view of every unique task netlist; Solver B solves the true circuit. 'No effect' means the bug did not change any current in that circuit (e.g. an inverted switch in a branch that carries no current either way), so no check could or should fire.

| Injected bug | Applicable circuits | Changed the result | Caught by A-B gate | No effect |
|---|---|---|---|---|
| parallel_pair_treated_as_series | 29 | 29 | 29/29 (100%) | 0 |
| switch_states_inverted | 143 | 143 | 143/143 (100%) | 0 |
| resistor_stamp_doubled_conductance | 227 | 200 | 200/200 (100%) | 27 |
| led_forward_drop_1p8V_instead_of_2V | 135 | 127 | 127/127 (100%) | 8 |

## D. Tampered task files

| Tampering | Caught |
|---|---|
| Stored answer changed | 636/636 (100%) (offline re-derivation) |
| One resistor value changed in the netlist only | 636/636 (100%) (spec-netlist consistency) |
| Untouched tasks passing both checks (no false alarms) | 636/636 (100%) |

## E. Bugs injected into the design-review rules vs the independent derivation

Each design-review answer is derived twice by separately written code (D1/D4: wiring graph vs structure tree; D2/D3: rule on Solver B vs a re-implementation on Solver A). Here the primary derivation is replaced by a plausible buggy version; every bug that changes an answer must be caught by disagreement with the independent derivation.

| Skill: injected bug | Applicable tasks | Changed the answer | Caught | No effect |
|---|---|---|---|---|
| D1:any_resistor_counts_as_limiting | 20 | 10 | 10/10 (100%) | 10 |
| D1:series_test_merges_3way_nodes | 20 | 6 | 6/6 (100%) | 14 |
| D2:reverse_current_counted | 41 | 0 | 0/0 (0%) | 41 |
| D2:threshold_compared_in_amps | 41 | 17 | 17/17 (100%) | 24 |
| D3:power_as_I_times_R | 43 | 34 | 34/34 (100%) | 9 |
| D3:unit_slip_mA_and_10x_rating | 43 | 24 | 24/24 (100%) | 19 |
| D4:direct_switch_only | 20 | 0 | 0/0 (0%) | 20 |
| D4:ignores_switch_positions | 20 | 5 | 5/5 (100%) | 15 |
| D5:divider_ratio_upside_down | 38 | 31 | 31/31 (100%) | 7 |
| D5:ignores_regulator_rail | 38 | 2 | 2/2 (100%) | 36 |
