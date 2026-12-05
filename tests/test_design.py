"""Design-review skills D1-D4: textbook rule checks, both derivations, checker, factory and mutation."""
import random
from collections import Counter

import pytest

from circuitsight import design as D
from circuitsight import evaluate, factory, layouts, mutate, netlist as NL, questions as Q, solver_mna, solver_sympy
from circuitsight.checker import grade
from circuitsight.evidence import all_labels_ok, netlabels_ok
from circuitsight.render import render
from circuitsight.validate import load_tasks, rederive


def L(n):
    return {"t": "L", "n": n}


def S(*c):
    return {"t": "S", "c": list(c)}


def P(*c):
    return {"t": "P", "c": list(c)}


def spec_of(tree, comps, volts=9.0):
    for name, c in comps.items():
        if c["kind"] == "R":
            c.setdefault("label", f"{c['value']} Ω")
            c.setdefault("label_style", "plain")
        if c["kind"] in ("LED", "DIODE"):
            c.setdefault("vf", 2.0 if c["kind"] == "LED" else 0.7)
            c.setdefault("rev", False)
    return {"circuit_id": "c9999", "family": "switch_led", "profile": "led", "tier": "L2", "n_components": len(comps),
            "has_distractor": False, "battery": {"name": "V1", "volts": float(volts)}, "components": comps, "tree": tree}


def both(skill, spec):
    net = NL.to_netlist(spec)
    shorted = D.source_shorted_graph(net)
    sa = None if shorted else solver_mna.solve(net)
    sb = None if shorted else solver_sympy.solve(net)
    a = Q.answer_for({"skill": skill}, spec, net, sb)
    b = Q.answer_for({"skill": skill}, spec, net, sa, method="independent")
    assert a == b, (skill, a, b)
    return a


# ------------------------------------------------------------------ D1
def test_d1_led_with_own_resistor_is_protected():
    spec = spec_of(S(L("R1"), L("D1")), {"R1": {"kind": "R", "value": 470}, "D1": {"kind": "LED"}})
    assert both("D1", spec) == []


def test_d1_parallel_leds_sharing_one_resistor_are_unprotected():
    # R1 feeds two branches: (S1, D1) has no resistor of its own; (R2, D2) has one
    spec = spec_of(S(L("R1"), P(S(L("S1"), L("D1")), S(L("R2"), L("D2")))),
                   {"R1": {"kind": "R", "value": 220}, "R2": {"kind": "R", "value": 470}, "S1": {"kind": "SW", "closed": True},
                    "D1": {"kind": "LED"}, "D2": {"kind": "LED"}})
    assert both("D1", spec) == ["D1"]


def test_d1_ignores_switch_position():
    comps = {"R1": {"kind": "R", "value": 220}, "R2": {"kind": "R", "value": 470}, "S1": {"kind": "SW", "closed": False},
             "D1": {"kind": "LED"}}
    spec = spec_of(S(L("R1"), P(S(L("S1"), L("D1")), L("R2"))), comps)
    assert both("D1", spec) == ["D1"]


# ------------------------------------------------------------------ D2
@pytest.mark.parametrize("ohms,fault", [(330, True), (470, False)])  # (9-2)/330 = 21.2 mA ; /470 = 14.9 mA
def test_d2_led_current_rating(ohms, fault):
    spec = spec_of(S(L("R1"), L("D1")), {"R1": {"kind": "R", "value": ohms}, "D1": {"kind": "LED"}})
    assert both("D2", spec) == (["D1"] if fault else [])


def test_d2_reversed_led_never_over_current():
    spec = spec_of(S(L("R1"), L("D1")), {"R1": {"kind": "R", "value": 100}, "D1": {"kind": "LED", "rev": True}})
    assert both("D2", spec) == []


# ------------------------------------------------------------------ D3
def test_d3_power_rating():
    # 12 V across 100 ohm = 1.44 W (fault); 12 V across 1 k = 0.144 W (ok)
    a = spec_of(L("R1"), {"R1": {"kind": "R", "value": 100}}, volts=12)
    b = spec_of(L("R1"), {"R1": {"kind": "R", "value": 1000}}, volts=12)
    assert both("D3", a) == ["R1"] and both("D3", b) == []


def test_d3_series_pair_splits_power():
    # 12 V across 100 + 100: 60 mA, 0.36 W each -> both over; 12 V across 220 + 220: 0.164 W each -> fine
    a = spec_of(S(L("R1"), L("R2")), {"R1": {"kind": "R", "value": 100}, "R2": {"kind": "R", "value": 100}}, 12)
    b = spec_of(S(L("R1"), L("R2")), {"R1": {"kind": "R", "value": 220}, "R2": {"kind": "R", "value": 220}}, 12)
    assert both("D3", a) == ["R1", "R2"] and both("D3", b) == []


# ------------------------------------------------------------------ D4
@pytest.mark.parametrize("closed,short", [(True, "YES"), (False, "NO")])
def test_d4_switch_across_whole_load(closed, short):
    spec = spec_of(P(S(L("R1"), L("R2")), L("S1")),
                   {"R1": {"kind": "R", "value": 100}, "R2": {"kind": "R", "value": 220}, "S1": {"kind": "SW", "closed": closed}})
    assert both("D4", spec) == short


def test_d4_bypassing_one_resistor_is_not_a_source_short():
    spec = spec_of(S(P(L("R1"), L("S1")), L("R2")),
                   {"R1": {"kind": "R", "value": 100}, "R2": {"kind": "R", "value": 220}, "S1": {"kind": "SW", "closed": True}})
    assert both("D4", spec) == "NO"


def test_d4_short_needs_every_switch_in_the_path_closed():
    comps = {"R1": {"kind": "R", "value": 100}, "S1": {"kind": "SW", "closed": True}, "S2": {"kind": "SW", "closed": False}}
    spec = spec_of(P(L("R1"), S(L("S1"), L("S2"))), comps)
    assert both("D4", spec) == "NO"
    comps["S2"]["closed"] = True
    assert both("D4", spec) == "YES"


def test_short_cross_check_current_is_huge():
    spec = spec_of(P(L("R1"), L("S1")), {"R1": {"kind": "R", "value": 100}, "S1": {"kind": "SW", "closed": True}})
    assert D.short_check_current(NL.to_netlist(spec)) > D.SHORT_CURRENT_A


# ------------------------------------------------------------------ checker (strict, exact match)
def _task(skill, answer, valid=None):
    m = Q.answer_meta({"skill": skill})
    return {"skill": skill, "answer": answer, "answer_type": m["answer_type"], "unit": None,
            "tolerance": None, "choices": m.get("choices"), "valid_labels": valid}


@pytest.mark.parametrize("raw,ok", [("YES", True), ("yes", True), ("Yes.", True), ("Answer: YES", True),
                                    ("NO", False), ("maybe", False)])
def test_checker_yes_no(raw, ok):
    assert grade(_task("D4", "YES"), raw)["correct"] is ok


@pytest.mark.parametrize("raw,ok", [("R1, R3", True), ("R3, R1", True), ("R1", False), ("R1, R2, R3", False),
                                    ("NONE", False)])
def test_checker_resistor_set_exact(raw, ok):
    assert grade(_task("D3", ["R1", "R3"], ["R1", "R2", "R3"]), raw)["correct"] is ok


def test_checker_none_means_empty_set():
    assert grade(_task("D1", [], ["D1", "D2"]), "NONE")["correct"]
    assert not grade(_task("D1", [], ["D1", "D2"]), "D1")["correct"]


# ------------------------------------------------------------------ generator, renderer, factory, mutation
def test_generator_produces_design_faults():
    c = Counter()
    for i in range(160):
        spec = NL.generate_spec(random.Random(f"df-{i}"), ["L2", "L3", "L4"][i % 3], f"c{i:04d}")
        net = NL.to_netlist(spec)
        c["shorted"] += D.source_shorted_graph(net)
        c["bare"] += bool(D.unprotected_leds_graph(net))
        c["bypass"] += bool(spec.get("bypass"))
    assert c["shorted"] > 0 and c["bare"] > 0 and c["bypass"] > 0


def test_netlabel_render_pairs_every_net_and_keeps_netlist():
    for i in range(30):
        spec = NL.generate_spec(random.Random(f"nl-{i}"), "L4", f"c{i:04d}")
        style = {**layouts.pick_style(random.Random(f"s{i}"), "L4"), "netlabels": True, "net_split": True,
                 "sketch": False, "scan": False}
        png, meta = render(spec, layouts.base_layout(), style)
        if all_labels_ok(meta)["visible"]:
            nl = netlabels_ok(meta)
            assert nl["ok"] and nl["nets"].get("net:VCC", 0) >= 2 and nl["nets"].get("net:GND", 0) >= 2
            return
    pytest.fail("no net-label drawing passed the visibility check")


def test_kicad_style_uses_reference_designators():
    spec = spec_of(S(L("S1"), L("R1"), L("D1")), {"S1": {"kind": "SW", "closed": True}, "R1": {"kind": "R", "value": 470},
                                                 "D1": {"kind": "LED"}})
    style = {"lw": 1.0, "font": "DejaVu Sans", "fontsize": 11, "sketch": False, "scan": False, "kicad": True,
             "netlabels": False, "elem_len": 3.0}
    _png, meta = render(spec, layouts.base_layout(), style)
    texts = {lab["text"] for lab in meta["labels"]}
    assert "SW1" in texts and "D1\nLED" in texts and "BT1\n9V" in texts


@pytest.fixture(scope="module")
def small_set(tmp_path_factory):
    d = tmp_path_factory.mktemp("ds")
    factory.generate(48, 11, str(d / "tasks"), twin_rate=0.2, report_dir=str(d / "rep"), verbose=False)
    return load_tasks(str(d / "tasks"))


def test_factory_design_tasks_rederive_both_ways(small_set):
    dtasks = [t for t in small_set if t["skill"] in Q.D_SKILLS]
    assert dtasks
    for t in dtasks:
        for _method, a in rederive(t)[0]:
            assert factory.answers_equal(a, t["answer"]), t["task_id"]


def test_factory_balances_design_verdicts(small_set):
    base = [t for t in small_set if t["skill"] in Q.D_SKILLS and t["variant"] == "L0"]
    share = sum(Q.is_no_fault(t["answer"]) for t in base) / len(base)
    assert 0.3 <= share <= 0.7


def test_design_rule_bugs_are_caught(small_set):
    res = mutate.run_design_bugs(small_set)
    assert res and sum(v.get("affected", 0) for v in res.values()) > 0
    for k, v in res.items():
        assert v.get("caught", 0) == v.get("affected", 0), k


def test_design_answer_mutations_are_caught(small_set):
    for t in small_set:
        if t["skill"] not in Q.D_SKILLS:
            continue
        for name, raw in mutate.answer_mutations(t):
            assert not grade(t, raw)["correct"], (t["task_id"], name, raw)
        for raw in mutate.answer_positive_controls(t):
            assert grade(t, raw)["correct"], (t["task_id"], raw)


def test_stratified_sample_equal_per_skill(small_set):
    s = evaluate.stratified_sample(small_set, 44)
    c = Counter(t["skill"] for t in s)
    assert len(set(c.values())) <= 2 and max(c.values()) <= 4
    assert [t["task_id"] for t in s] == [t["task_id"] for t in evaluate.stratified_sample(small_set, 44)]
