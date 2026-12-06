"""Active parts (NPN, op-amp, 7805), block-built circuits, crossings / junction dots, and skills
P4 / R5 / R6 / D5."""
import random

import pytest

from circuitsight import config as C
from circuitsight import design as D
from circuitsight import factory, layouts as LY, modules as M, netlist as NL, questions as Q
from circuitsight import solver_mna as A, solver_spice, solver_sympy as B
from circuitsight.evidence import all_labels_ok
from circuitsight.render import render
from circuitsight.solve import compare


def V(v):
    return {"name": "V1", "kind": "V", "n1": 1, "n2": 0, "value": v, "closed": None}


def R(n, a, b, v):
    return {"name": n, "kind": "R", "n1": a, "n2": b, "value": float(v), "closed": None}


def LED(n, a, b):
    return {"name": n, "kind": "LED", "n1": a, "n2": b, "value": 2.0, "closed": None}


def NPN(n, c, e, b):
    return {"name": n, "kind": "NPN", "n1": c, "n2": e, "n3": b, "value": C.NPN_BETA, "closed": None}


def OP(n, out, inp, inn):
    return {"name": n, "kind": "OPAMP", "n1": out, "n2": 0, "n3": inp, "n4": inn, "value": 12.0, "closed": None}


def REG(n, i, o):
    return {"name": n, "kind": "REG", "n1": i, "n2": o, "n3": 0, "value": 5.0, "closed": None}


def both(net):
    a, b = A.solve(net), B.solve(net)
    assert compare(a, b) == []
    return a, b


def test_npn_saturated_led_driver_textbook():
    net = [V(9), {"name": "S1", "kind": "SW", "n1": 1, "n2": 2, "value": 0.0, "closed": True},
           R("R1", 2, 3, 10000), R("R2", 1, 4, 470), LED("D1", 4, 5), NPN("Q1", 5, 0, 3)]
    a, b = both(net)
    assert b["device_state"]["Q1"] == "sat"
    assert b["current"]["R1"] == pytest.approx((9 - 0.7) / 10000)       # base current
    assert b["current"]["D1"] == pytest.approx((9 - 2 - 0.2) / 470)     # LED current
    assert b["node_v"]["5"] == pytest.approx(0.2)


def test_npn_open_base_is_effectively_off():
    net = [V(9), {"name": "S1", "kind": "SW", "n1": 1, "n2": 2, "value": 0.0, "closed": False},
           R("R1", 2, 3, 10000), R("R2", 1, 4, 470), LED("D1", 4, 5), NPN("Q1", 5, 0, 3)]
    a, b = both(net)
    assert b["current"]["D1"] < 1e-5  # leakage only: not lit


def test_npn_divider_below_threshold_is_cut_off():
    # base Thevenin 9 * 1k / (1k + 47k) = 0.19 V < 0.7 V
    net = [V(9), R("R1", 1, 2, 47000), R("R2", 2, 0, 1000), R("R3", 2, 3, 4700), R("R4", 1, 4, 470),
           LED("D1", 4, 5), NPN("Q1", 5, 0, 3)]
    a, b = both(net)
    assert b["device_state"]["Q1"] == "off"


def test_opamp_inverting_noninverting_and_clipping():
    inv = [V(9), R("R1", 1, 2, 10000), R("R2", 2, 0, 10000), R("R3", 2, 3, 10000), R("R4", 3, 4, 20000),
           R("R5", 4, 0, 10000), OP("U1", 4, 0, 3)]
    _a, b = both(inv)
    assert b["node_v"]["2"] == pytest.approx(3.0) and b["node_v"]["4"] == pytest.approx(-6.0)
    non = [V(9), R("R1", 1, 2, 10000), R("R2", 2, 0, 4700), R("R3", 3, 0, 10000), R("R4", 3, 4, 10000),
           R("R5", 4, 0, 2200), OP("U1", 4, 2, 3)]
    _a, b = both(non)
    assert b["node_v"]["4"] == pytest.approx(2 * 9 * 4700 / 14700)
    clip = [V(12), R("R1", 1, 2, 1000), R("R2", 2, 0, 10000), R("R3", 2, 3, 10000), R("R4", 3, 4, 100000),
            R("R5", 4, 0, 10000), OP("U1", 4, 0, 3)]
    _a, b = both(clip)
    assert b["device_state"]["U1"] == "lo" and b["node_v"]["4"] == pytest.approx(-12.0)


def test_regulator_regulates_and_drops_out():
    _a, b = both([V(9), REG("U1", 1, 2), R("R1", 2, 0, 1000)])
    assert b["node_v"]["2"] == pytest.approx(5.0) and b["supply_current"] == pytest.approx(5e-3)
    _a, b = both([V(6), REG("U1", 1, 2), R("R1", 2, 0, 1000)])
    assert b["device_state"]["U1"] == "drop" and b["node_v"]["2"] == pytest.approx(4.0)


def _module_specs(n=24, seed="mod"):
    out = []
    for i in range(n):
        rng = random.Random(f"{seed}-{i}")
        tier = ["L2", "L3", "L4", "L5"][i % 4]
        for _ in range(40):
            s = M.generate_module_spec(rng, tier, f"m{i:03d}")
            if s:
                out.append(s)
                break
    return out


def test_random_block_circuits_solvers_agree_and_render():
    specs = _module_specs()
    assert {s["tier"] for s in specs} == {"L2", "L3", "L4", "L5"}
    for s in specs:
        net = NL.to_netlist(s)
        r = factory.analyse(s, net)
        assert r["ok"], r["diffs"]
        if s["tier"] == "L5":
            assert 20 <= s["n_components"] <= 30
    png, meta = render(specs[3], LY.base_layout(), LY.pick_style(random.Random(1), "L5", "scan"))
    assert all_labels_ok(meta)["visible"]


def test_p4_drawing_geometry_matches_netlist_and_dot_flips_it():
    seen = set()
    for s in _module_specs(40, "p4"):
        if not any("name" in t for t in s["testpoints"]):
            continue
        primary = D.tp_connected(s)
        assert primary == D.tp_connected(s, "independent")
        seen.add(primary)
        if primary == "NO":
            s2, mut = M.add_dot_mutation(s)
            assert D.tp_connected(s2) == "YES" == D.tp_connected(s2, "independent")
    assert seen == {"YES", "NO"}


def test_mirrored_twin_keeps_every_answer():
    for s in _module_specs(12, "twin"):
        net = NL.to_netlist(s)
        res = factory.analyse(s, net)
        if not factory.circuit_ok(s, res)[0]:
            continue
        for lay in LY.module_twin_layouts(s, s["circuit_id"]):
            png, meta = render(s, lay, LY.pick_style(random.Random(2), s["tier"], "clean"))
            assert all_labels_ok(meta)["visible"]
        cands = Q.candidate_keys(s, net, res["B"])
        for k in [k for ks in cands.values() for k in ks]:
            assert Q.answer_for(k, s, net, res["B"]) is not None


def test_d5_and_r5_two_derivations_agree():
    n = 0
    for s in _module_specs(32, "d5"):
        net = NL.to_netlist(s)
        res = factory.analyse(s, net)
        cands = Q.candidate_keys(s, net, res["B"])
        for k in cands["D5"] + cands["R5"] + cands["R6"]:
            a = Q.answer_for(k, s, net, res["B"])
            b = Q.answer_for(k, s, net, res["A"], "independent")
            assert factory.answers_equal(a, b) if isinstance(a, float) else a == b
            n += 1
    assert n > 10


def test_spice_deck_has_active_models():
    net = [V(9), REG("U1", 1, 2), R("R1", 2, 3, 10000), R("R2", 3, 0, 10000), OP("U2", 4, 3, 5),
           R("R3", 5, 0, 1000), R("R4", 5, 4, 1000), R("R5", 1, 6, 470), LED("D1", 6, 7), NPN("Q1", 7, 0, 3)]
    deck = solver_spice.to_deck(net)
    assert "BREGU1" in deck and "FREGU1" in deck and "BUU2" in deck and "WQQ1" in deck and "csw" in deck
