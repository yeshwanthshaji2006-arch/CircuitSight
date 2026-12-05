"""Both solvers must reproduce hand-calculated textbook answers."""
import pytest

from circuitsight import solver_mna, solver_sympy
from circuitsight.solve import compare


def V(v, a=1, b=0):
    return {"name": "V1", "kind": "V", "n1": a, "n2": b, "value": float(v), "closed": None}


def R(name, a, b, ohms):
    return {"name": name, "kind": "R", "n1": a, "n2": b, "value": float(ohms), "closed": None}


def LED(name, anode, cathode, vf=2.0, kind="LED"):
    return {"name": name, "kind": kind, "n1": anode, "n2": cathode, "value": vf, "closed": None}


def SW(name, a, b, closed):
    return {"name": name, "kind": "SW", "n1": a, "n2": b, "value": 0.0, "closed": closed}


# (id, netlist, expected supply current A, {element: expected current A}, {led: lit?})
CASES = [
    ("series", [V(9), R("R1", 1, 2, 1000), R("R2", 2, 0, 2000)], 3e-3, {"R2": 3e-3}, {}),
    ("parallel", [V(12), R("R1", 1, 0, 2000), R("R2", 1, 0, 3000)], 10e-3, {"R1": 6e-3, "R2": 4e-3}, {}),
    ("divider", [V(10), R("R1", 1, 2, 4700), R("R2", 2, 0, 4700)], 10 / 9400, {"R2": 10 / 9400}, {}),
    ("series_parallel", [V(9), R("R1", 1, 2, 1000), R("R2", 2, 0, 2000), R("R3", 2, 0, 2000)],
     4.5e-3, {"R2": 2.25e-3}, {}),
    ("bridge_balanced", [V(12), R("R1", 1, 2, 1000), R("R2", 1, 3, 2000), R("R3", 2, 0, 1000),
                         R("R4", 3, 0, 2000), R("R5", 2, 3, 5000)], 9e-3, {"R5": 0.0}, {}),
    ("bridge_unbalanced", [V(10), R("R1", 1, 2, 1000), R("R2", 1, 3, 1000), R("R3", 2, 0, 1000),
                           R("R4", 3, 0, 2000), R("R5", 2, 3, 1000)],
     (10 - 70 / 13) / 1000 + (10 - 80 / 13) / 1000, {"R5": (70 / 13 - 80 / 13) / 1000}, {}),
    ("led_switch_closed", [V(9), SW("S1", 1, 2, True), R("R1", 2, 3, 1000), LED("D1", 3, 0)],
     7e-3, {"R1": 7e-3}, {"D1": True}),
    ("led_switch_open", [V(9), SW("S1", 1, 2, False), R("R1", 2, 3, 1000), LED("D1", 3, 0)],
     0.0, {"R1": 0.0}, {"D1": False}),
    ("led_reversed", [V(9), R("R1", 1, 2, 1000), LED("D1", 0, 2)], 0.0, {"R1": 0.0}, {"D1": False}),
    ("two_led_branches", [V(5), R("R1", 1, 2, 150), LED("D1", 2, 0), R("R2", 1, 3, 1500), LED("D2", 3, 0)],
     22e-3, {"R1": 20e-3, "R2": 2e-3}, {"D1": True, "D2": True}),
    ("diode_plus_led", [V(9), R("R1", 1, 2, 1000), LED("D1", 2, 3, 0.7, "DIODE"), LED("D2", 3, 0)],
     6.3e-3, {"R1": 6.3e-3}, {"D2": True}),
    ("led_shorted_by_switch", [V(9), R("R1", 1, 2, 1000), LED("D1", 2, 0), SW("S1", 2, 0, True)],
     9e-3, {"R1": 9e-3}, {"D1": False}),
    ("battery_below_vf", [V(1.5), R("R1", 1, 2, 100), LED("D1", 2, 0)], 0.0, {"R1": 0.0}, {"D1": False}),
]


def lit(res, name):
    return res["current"][name] > 1e-3


@pytest.mark.parametrize("cid,net,supply,currents,leds", CASES, ids=[c[0] for c in CASES])
@pytest.mark.parametrize("solver", [solver_mna, solver_sympy], ids=["A_mna", "B_sympy"])
def test_textbook(solver, cid, net, supply, currents, leds):
    res = solver.solve(net)
    assert res["supply_current"] == pytest.approx(supply, rel=1e-6, abs=1e-7)
    for name, i in currents.items():
        assert abs(res["current"][name]) == pytest.approx(abs(i), rel=1e-6, abs=1e-7), name
    for name, on in leds.items():
        assert lit(res, name) == on, name


@pytest.mark.parametrize("cid,net,supply,currents,leds", CASES, ids=[c[0] for c in CASES])
def test_solvers_agree(cid, net, supply, currents, leds):
    assert compare(solver_mna.solve(net), solver_sympy.solve(net)) == []


def test_short_circuit_rejected():
    net = [V(9), SW("S1", 1, 0, True), R("R1", 1, 0, 100)]
    with pytest.raises(Exception):
        solver_sympy.solve(net)
    with pytest.raises(Exception):
        solver_mna.solve(net)
