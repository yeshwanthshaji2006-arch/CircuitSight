"""Solver A: Modified Nodal Analysis in numpy (float64).

Model:
  * resistor            -> conductance 1/R
  * closed switch       -> 0 V voltage source (MNA extra row)
  * open switch         -> leakage resistor R_LEAK
  * diode / LED ON      -> voltage source of Vf (anode minus cathode)
  * diode / LED OFF     -> leakage resistor R_LEAK
Ideal-diode states are found iteratively: start all OFF, solve, flip the worst violator,
repeat. If iteration cycles or hits a singular state, fall back to trying every state.
"""
from __future__ import annotations

import itertools

import numpy as np

from . import config as C


class SolverError(Exception):
    pass


def _assemble_and_solve(netlist, on: dict, vf_scale: float = 1.0):
    nodes = sorted({e["n1"] for e in netlist} | {e["n2"] for e in netlist})
    if 0 not in nodes:
        raise SolverError("no ground")
    idx = {n: i for i, n in enumerate([n for n in nodes if n != 0])}
    N = len(idx)
    vsrc = []  # (element, value)
    for e in netlist:
        k = e["kind"]
        if k == "V":
            vsrc.append((e, e["value"]))
        elif k == "SW" and e["closed"]:
            vsrc.append((e, 0.0))
        elif k in ("LED", "DIODE") and on[e["name"]]:
            vsrc.append((e, e["value"] * vf_scale))
    M = N + len(vsrc)
    A = np.zeros((M, M))
    z = np.zeros(M)

    def stamp_g(a, b, g):
        if a != 0:
            A[idx[a], idx[a]] += g
        if b != 0:
            A[idx[b], idx[b]] += g
        if a != 0 and b != 0:
            A[idx[a], idx[b]] -= g
            A[idx[b], idx[a]] -= g

    for e in netlist:
        k = e["kind"]
        if k == "R":
            stamp_g(e["n1"], e["n2"], 1.0 / e["value"])
        elif (k == "SW" and not e["closed"]) or k in ("LED", "DIODE"):
            # diodes always keep their leakage path (in parallel with the Vf source when ON),
            # which makes the diode characteristic monotonic and the solution unique
            stamp_g(e["n1"], e["n2"], 1.0 / C.R_LEAK)
    for j, (e, val) in enumerate(vsrc):
        r = N + j
        if e["n1"] != 0:
            A[idx[e["n1"]], r] += 1
            A[r, idx[e["n1"]]] += 1
        if e["n2"] != 0:
            A[idx[e["n2"]], r] -= 1
            A[r, idx[e["n2"]]] -= 1
        z[r] = val
    if np.linalg.cond(A) > 1e15:
        raise SolverError("singular system")
    try:
        x = np.linalg.solve(A, z)
    except np.linalg.LinAlgError as exc:
        raise SolverError(str(exc)) from exc
    v = {0: 0.0}
    v.update({n: float(x[i]) for n, i in idx.items()})
    src_i = {e["name"]: float(x[N + j]) for j, (e, _) in enumerate(vsrc)}
    return v, src_i


def _element_results(netlist, on, v, src_i):
    cur, drop = {}, {}
    for e in netlist:
        name, k = e["name"], e["kind"]
        dv = v[e["n1"]] - v[e["n2"]]
        drop[name] = dv
        if k == "R":
            cur[name] = dv / e["value"]
        elif k in ("LED", "DIODE"):
            cur[name] = src_i.get(name, 0.0) + dv / C.R_LEAK
        elif name in src_i:
            cur[name] = src_i[name]  # current flowing n1 -> n2 through the element
        else:
            cur[name] = dv / C.R_LEAK
    return cur, drop


def _violations(netlist, on, src_i, drop):
    bad = []
    for e in netlist:
        if e["kind"] not in ("LED", "DIODE"):
            continue
        n = e["name"]
        if on[n] and src_i[n] < -1e-15:
            bad.append((abs(src_i[n]) * 1e3, n))
        if not on[n] and drop[n] > e["value"] + 1e-9:
            bad.append((drop[n] - e["value"], n))
    return sorted(bad, reverse=True)


def solve(netlist, vf_scale: float = 1.0) -> dict:
    """Return node voltages, element currents (n1->n2, amps), drops, supply current, diode states."""
    diodes = [e["name"] for e in netlist if e["kind"] in ("LED", "DIODE")]
    on = {d: False for d in diodes}
    seen = set()
    method = "iterative"
    result = None
    for _ in range(4 * len(diodes) + 4):
        key = tuple(on[d] for d in diodes)
        if key in seen:
            break
        seen.add(key)
        try:
            v, src_i = _assemble_and_solve(netlist, on, vf_scale)
        except SolverError:
            break
        cur, drop = _element_results(netlist, on, v, src_i)
        bad = _violations(netlist, on, src_i, drop)
        if not bad:
            result = (dict(on), v, cur, drop)
            break
        on[bad[0][1]] = not on[bad[0][1]]
    if result is None:
        method = "enumeration"
        found = []
        for states in itertools.product([False, True], repeat=len(diodes)):
            trial = dict(zip(diodes, states))
            try:
                v, src_i = _assemble_and_solve(netlist, trial, vf_scale)
            except SolverError:
                continue
            cur, drop = _element_results(netlist, trial, v, src_i)
            if not _violations(netlist, trial, src_i, drop):
                found.append((trial, v, cur, drop))
        if len(found) != 1:
            raise SolverError(f"{len(found)} consistent diode states")
        result = found[0]
    on, v, cur, drop = result
    batt = next(e for e in netlist if e["kind"] == "V")
    return {
        "solver": "A-mna-numpy",
        "method": method,
        "node_v": {str(k): val for k, val in sorted(v.items())},
        "current": cur,
        "drop": drop,
        "supply_current": -cur[batt["name"]],
        "diode_on": on,
    }
