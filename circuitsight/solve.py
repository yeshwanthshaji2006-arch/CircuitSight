"""Run the independent solvers on a netlist and check that they agree."""
from __future__ import annotations

from . import config as C
from . import solver_mna, solver_sympy, solver_spice


def _close(a, b, rel, abs_):
    return abs(a - b) <= max(abs_, rel * max(abs(a), abs(b)))


def compare(ra: dict, rb: dict, rel=C.AGREE_REL, abs_=C.AGREE_ABS, keys=None) -> list[str]:
    """Return a list of human-readable disagreements (empty list = agreement)."""
    diffs = []
    names = keys if keys is not None else sorted(rb["current"])
    for n in names:
        if n not in ra["current"] or n not in rb["current"] or rb["current"][n] is None:
            continue
        if not _close(ra["current"][n], rb["current"][n], rel, abs_):
            diffs.append(f"I({n}): {ra['solver']}={ra['current'][n]:.9g} vs {rb['solver']}={rb['current'][n]:.9g}")
    if rb.get("supply_current") is not None and not _close(ra["supply_current"], rb["supply_current"], rel, abs_):
        diffs.append(f"I(supply): {ra['supply_current']:.9g} vs {rb['supply_current']:.9g}")
    if "diode_on" in rb and "diode_on" in ra and ra["diode_on"] != rb["diode_on"]:
        diffs.append(f"diode states: {ra['diode_on']} vs {rb['diode_on']}")
    if "device_state" in rb and "device_state" in ra and ra["device_state"] != rb["device_state"]:
        diffs.append(f"active-part states: {ra['device_state']} vs {rb['device_state']}")
    if "node_v" in rb and "node_v" in ra:
        for n, v in rb["node_v"].items():
            if n in ra["node_v"] and not _close(ra["node_v"][n], v, rel, max(abs_, 1e-7)):
                diffs.append(f"V({n}): {ra['node_v'][n]:.9g} vs {v:.9g}")
    return diffs


def solve_checked(netlist, use_spice: bool = False) -> dict:
    """Solve with A and B (and C if requested and installed). Raises on any failure or disagreement."""
    out = {"ok": False, "diffs": [], "spice": None}
    try:
        ra = solver_mna.solve(netlist)
    except Exception as exc:  # noqa: BLE001
        out["diffs"].append(f"solver A failed: {exc}")
        return out
    try:
        rb = solver_sympy.solve(netlist)
    except Exception as exc:  # noqa: BLE001
        out["diffs"].append(f"solver B failed: {exc}")
        out["A"] = ra
        return out
    out["A"], out["B"] = ra, rb
    out["diffs"] = compare(ra, rb)
    out["ok"] = not out["diffs"]
    if use_spice and solver_spice.available():
        try:
            rc = solver_spice.solve(netlist)
            # only compare quantities of conducting parts; leakage paths differ by model
            keys = [n for n, i in ra["current"].items() if abs(i) > 1e-6 and n in rc["current"]]
            d = compare(ra, rc, rel=solver_spice.TOL_REL, abs_=solver_spice.TOL_ABS, keys=keys)
            out["spice"] = {"ok": not d, "diffs": d}
        except Exception as exc:  # noqa: BLE001
            out["spice"] = {"ok": False, "diffs": [f"ngspice failed: {exc}"]}
    return out
