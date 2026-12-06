"""Solver A: Modified Nodal Analysis in numpy (float64).

Model:
  * resistor            -> conductance 1/R
  * closed switch       -> 0 V voltage source (MNA extra row)
  * open switch         -> leakage resistor R_LEAK
  * diode / LED ON      -> voltage source of Vf (anode minus cathode)
  * diode / LED OFF     -> leakage resistor R_LEAK
Ideal-diode states are found iteratively: start all OFF, solve, flip the worst violator,
repeat. If iteration cycles or hits a singular state, fall back to trying every state.

Active parts (piecewise-linear, one linear model per state; every combination of active-part states is
tried and the diode search runs inside each; exactly one self-consistent solution must exist):
  * NPN    off -> leakage B-E and C-E;  sat -> V_BE source + V_CE(sat) source  (active region not modelled:
           such circuits have no consistent state and are rejected by the generator)
  * OPAMP  lin -> output source with the constraint V+ = V-;  hi / lo -> output fixed at +/- rail
  * REG    reg -> V(out) - V(gnd) = 5.0 V;  drop -> V(in) - V(out) = 2.0 V; input current = output current
"""
from __future__ import annotations

import itertools

import numpy as np

from . import config as C


class SolverError(Exception):
    pass


ACTIVE_STATES = {"NPN": ("off", "act", "sat"), "OPAMP": ("lin", "hi", "lo"), "REG": ("reg", "drop")}


def _nodes_of(e):
    return [e[k] for k in ("n1", "n2", "n3", "n4") if k in e]


def _assemble_and_solve(netlist, on: dict, vf_scale: float = 1.0):
    nodes = sorted({n for e in netlist for n in _nodes_of(e)})
    if 0 not in nodes:
        raise SolverError("no ground")
    idx = {n: i for i, n in enumerate([n for n in nodes if n != 0])}
    N = len(idx)
    vsrc = []  # (element, value) - two-terminal sources n1 -> n2 (or pseudo-elements, see below)
    for e in netlist:
        k = e["kind"]
        if k == "NPN" and on[e["name"]] == "sat":
            vsrc.append(({"name": e["name"] + ":be", "n1": e["n3"], "n2": e["n2"]}, C.NPN_VBE))
            vsrc.append(({"name": e["name"] + ":ce", "n1": e["n1"], "n2": e["n2"]}, C.NPN_VCE_SAT))
        elif k == "NPN" and on[e["name"]] == "act":
            # active region: V_BE source; collector current beta * Ib flows C -> E (CCCS)
            vsrc.append(({"name": e["name"] + ":be", "n1": e["n3"], "n2": e["n2"], "cccs_c": e["n1"]}, C.NPN_VBE))
        elif k == "OPAMP":
            st = on[e["name"]]
            val = {"hi": e["value"], "lo": -e["value"]}.get(st)
            vsrc.append(({"name": e["name"] + ":out", "n1": e["n1"], "n2": e["n2"], "nullor": st == "lin",
                          "inp": e["n3"], "inn": e["n4"]}, val))
        elif k == "REG":
            if on[e["name"]] == "reg":
                vsrc.append(({"name": e["name"] + ":out", "n1": e["n2"], "n2": e["n3"], "cccs_from": e["n1"]},
                             C.REG_VOUT))
            else:
                vsrc.append(({"name": e["name"] + ":out", "n1": e["n1"], "n2": e["n2"], "reverse_current": True},
                             C.REG_DROPOUT))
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
        elif k == "NPN" and on[e["name"]] == "off":
            stamp_g(e["n3"], e["n2"], 1.0 / C.R_LEAK)
            stamp_g(e["n1"], e["n2"], 1.0 / C.R_LEAK)
        elif k == "NPN" and on[e["name"]] == "act":
            stamp_g(e["n1"], e["n2"], 1.0 / C.R_LEAK)
    for j, (e, val) in enumerate(vsrc):
        r = N + j
        # branch current x[r] flows n1 -> n2 through the source (it leaves node n1 into the element).
        # Regulator in dropout: a 2 V source from in to out, so input current = output current.
        if e["n1"] != 0:
            A[idx[e["n1"]], r] += 1
        if e["n2"] != 0:
            A[idx[e["n2"]], r] -= 1
        if e.get("cccs_from") is not None:
            # 7805 regulating: the output source sits between out (n1) and gnd (n2); the same current
            # is drawn from the input node and returned at the ground pin (ground-pin current = 0)
            fr = e["cccs_from"]
            if fr != 0:
                A[idx[fr], r] -= 1
            if e["n2"] != 0:
                A[idx[e["n2"]], r] += 1
        if e.get("cccs_c") is not None:
            if e["cccs_c"] != 0:
                A[idx[e["cccs_c"]], r] += C.NPN_BETA
            if e["n2"] != 0:
                A[idx[e["n2"]], r] -= C.NPN_BETA
        if e.get("nullor"):
            # ideal op-amp, linear: output current is free, the constraint row is V+ - V- = 0
            if e["inp"] != 0:
                A[r, idx[e["inp"]]] += 1
            if e["inn"] != 0:
                A[r, idx[e["inn"]]] -= 1
            z[r] = 0.0
            continue
        if e["n1"] != 0:
            A[r, idx[e["n1"]]] += 1
        if e["n2"] != 0:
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
        if k in ACTIVE_STATES:
            continue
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


def device_currents(netlist, on, v, src_i):
    """Terminal currents of active parts: NPN Ib / Ic, op-amp output current, regulator output current."""
    out = {}
    for e in netlist:
        n, k = e["name"], e["kind"]
        if k == "NPN":
            if on[n] == "sat":
                out[n] = {"ib": src_i[n + ":be"], "ic": src_i[n + ":ce"]}
            elif on[n] == "act":
                ib = src_i[n + ":be"]
                out[n] = {"ib": ib, "ic": C.NPN_BETA * ib + (v[e["n1"]] - v[e["n2"]]) / C.R_LEAK}
            else:
                out[n] = {"ib": (v[e["n3"]] - v[e["n2"]]) / C.R_LEAK, "ic": (v[e["n1"]] - v[e["n2"]]) / C.R_LEAK}
        elif k == "OPAMP":
            out[n] = {"iout": -src_i[n + ":out"]}  # current delivered into the output node
        elif k == "REG":
            x = src_i[n + ":out"]
            out[n] = {"iout": -x if on[n] == "reg" else x}
    return out


def _violations(netlist, on, src_i, drop, v=None):
    bad = []
    for e in netlist:
        n, k = e["name"], e["kind"]
        if k in ("LED", "DIODE"):
            if on[n] and src_i[n] < -1e-15:
                bad.append((abs(src_i[n]) * 1e3, n))
            if not on[n] and drop[n] > e["value"] + 1e-9:
                bad.append((drop[n] - e["value"], n))
        elif k == "NPN" and v is not None:
            vbe = v[e["n3"]] - v[e["n2"]]
            if on[n] == "off" and vbe > C.NPN_VBE + 1e-9:
                bad.append((vbe - C.NPN_VBE, n))
            if on[n] == "sat":
                ib, ic = src_i[n + ":be"], src_i[n + ":ce"]
                if ib < -1e-15 or ic < -1e-12 or C.NPN_BETA * ib < ic:
                    bad.append((1.0, n))
            if on[n] == "act":
                if src_i[n + ":be"] < -1e-15 or v[e["n1"]] - v[e["n2"]] < C.NPN_VCE_SAT - 1e-9:
                    bad.append((1.0, n))
        elif k == "OPAMP" and v is not None:
            st, rail = on[n], e["value"]
            vd = v[e["n3"]] - v[e["n4"]]
            if st == "lin" and abs(v[e["n1"]]) > rail + 1e-9:
                bad.append((abs(v[e["n1"]]) - rail, n))
            if st == "hi" and vd < -1e-12:
                bad.append((-vd, n))
            if st == "lo" and vd > 1e-12:
                bad.append((vd, n))
        elif k == "REG" and v is not None:
            vin = v[e["n1"]] - v[e["n3"]]
            if on[n] == "reg" and vin < C.REG_MIN_IN - 1e-9:
                bad.append((C.REG_MIN_IN - vin, n))
            if on[n] == "drop" and vin >= C.REG_MIN_IN:
                bad.append((vin - C.REG_MIN_IN + 1e-9, n))
            x = src_i[n + ":out"]
            if (-x if on[n] == "reg" else x) < -1e-12:  # a 7805 cannot sink current
                bad.append((1.0, n))
    return sorted(bad, reverse=True)


def _solve_diodes(netlist, diodes, fixed, vf_scale):
    """Iterative ideal-diode search with the active-part states fixed; enumeration fallback.
    Returns (state, v, cur, drop, src_i, method) or None."""
    on = {**fixed, **{d: False for d in diodes}}
    seen = set()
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
        bad = _violations(netlist, on, src_i, drop, v)
        if not bad:
            return dict(on), v, cur, drop, src_i, "iterative"
        diode_bad = [b for b in bad if isinstance(on.get(b[1]), bool)]
        if not diode_bad:
            break  # only active parts are inconsistent: confirm by enumeration below
        on[diode_bad[0][1]] = not on[diode_bad[0][1]]
    found = []
    for states in itertools.product([False, True], repeat=len(diodes)):
        trial = {**fixed, **dict(zip(diodes, states))}
        try:
            v, src_i = _assemble_and_solve(netlist, trial, vf_scale)
        except SolverError:
            continue
        cur, drop = _element_results(netlist, trial, v, src_i)
        if not _violations(netlist, trial, src_i, drop, v):
            found.append((trial, v, cur, drop, src_i, "enumeration"))
    if len(found) > 1:
        raise SolverError(f"{len(found)} consistent diode states")
    return found[0] if found else None


def solve(netlist, vf_scale: float = 1.0) -> dict:
    """Return node voltages, element currents (n1->n2, amps), drops, supply current, diode states
    (and, for active parts, their states and terminal currents)."""
    diodes = [e["name"] for e in netlist if e["kind"] in ("LED", "DIODE")]
    active = [e for e in netlist if e["kind"] in ACTIVE_STATES]
    results = []
    for combo in itertools.product(*[ACTIVE_STATES[e["kind"]] for e in active]):
        fixed = {e["name"]: st for e, st in zip(active, combo)}
        r = _solve_diodes(netlist, diodes, fixed, vf_scale)
        if r is not None:
            results.append(r)
    if len(results) != 1:
        raise SolverError(f"{len(results)} consistent states")
    on, v, cur, drop, src_i, method = results[0]
    batt = next(e for e in netlist if e["kind"] == "V")
    out = {
        "solver": "A-mna-numpy",
        "method": method,
        "node_v": {str(k): val for k, val in sorted(v.items())},
        "current": cur,
        "drop": drop,
        "supply_current": -cur[batt["name"]],
        "diode_on": {d: on[d] for d in diodes},
    }
    if active:
        out["device_state"] = {e["name"]: on[e["name"]] for e in active}
        out["device_current"] = device_currents(netlist, on, v, src_i)
    return out
