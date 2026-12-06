"""Solver B: exact nodal analysis with sympy rationals. Written independently of Solver A.

Differences from Solver A on purpose:
  * exact rational arithmetic (no floating point) via sympy.Matrix.LUsolve
  * closed switches are handled by MERGING nodes (union-find supernodes), not as MNA sources
  * the battery fixes node voltages directly instead of adding a branch-current unknown
  * diode states are found by trying EVERY combination and requiring exactly one to be
    self-consistent (Solver A iterates instead)
Shared with Solver A: only the physical model in config.py (Vf values, leakage R).
"""
from __future__ import annotations

import itertools

import sympy as sp

from . import config as C


class SympySolverError(Exception):
    pass


def _rat(x) -> sp.Rational:
    return sp.Rational(str(x))


class _UF:
    def __init__(self):
        self.p = {}

    def find(self, a):
        self.p.setdefault(a, a)
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            lo, hi = sorted((ra, rb))
            self.p[hi] = lo


def _solve_state(netlist, on, uf, vbat):
    gnd, plus = uf.find(0), uf.find(1)
    fixed = {gnd: sp.Integer(0), plus: vbat}
    supers = sorted({uf.find(e[n]) for e in netlist for n in ("n1", "n2")})
    free = [s for s in supers if s not in fixed]
    on_d = [e for e in netlist if e["kind"] in ("LED", "DIODE") and on[e["name"]]]
    unknowns = [("v", s) for s in free] + [("i", e["name"]) for e in on_d]
    col = {u: j for j, u in enumerate(unknowns)}
    n_unk = len(unknowns)
    rows, rhs = [], []
    leak = _rat(C.R_LEAK)

    def conductors():
        for e in netlist:
            k = e["kind"]
            if k == "R":
                yield e, _rat(e["value"])
            elif k == "SW" and not e["closed"]:
                yield e, leak
            elif k in ("LED", "DIODE"):
                yield e, leak  # leakage kept when ON too (parallel to the Vf constraint)

    cond = list(conductors())
    for s in free:  # KCL: sum of currents leaving supernode s = 0
        row = [sp.Integer(0)] * n_unk
        const = sp.Integer(0)
        for e, R in cond:
            a, b = uf.find(e["n1"]), uf.find(e["n2"])
            if a == b:
                continue
            for here, there in ((a, b), (b, a)):
                if here != s:
                    continue
                row[col[("v", s)]] += 1 / R
                if there in fixed:
                    const -= fixed[there] / R
                else:
                    row[col[("v", there)]] -= 1 / R
        for e in on_d:
            a, b = uf.find(e["n1"]), uf.find(e["n2"])
            if a == s:
                row[col[("i", e["name"])]] += 1
            if b == s:
                row[col[("i", e["name"])]] -= 1
        rows.append(row)
        rhs.append(-const)
    for e in on_d:  # V(anode) - V(cathode) = Vf
        a, b = uf.find(e["n1"]), uf.find(e["n2"])
        if a == b:
            return None
        row = [sp.Integer(0)] * n_unk
        const = _rat(e["value"])
        for node, sign in ((a, 1), (b, -1)):
            if node in fixed:
                const -= sign * fixed[node]
            else:
                row[col[("v", node)]] += sign
        if all(x == 0 for x in row):
            return None  # diode directly across fixed nodes: current undetermined
        rows.append(row)
        rhs.append(const)
    if n_unk == 0:
        sol = []
    else:
        Amat, bvec = sp.Matrix(rows), sp.Matrix(rhs)
        if Amat.shape[0] != Amat.shape[1]:
            return None
        try:
            sol = list(Amat.LUsolve(bvec))
        except (ValueError, ZeroDivisionError):
            return None
        if any(x.has(sp.nan, sp.zoo, sp.oo) for x in sol):
            return None
    V = dict(fixed)
    I_on = {}
    for u, j in col.items():
        if u[0] == "v":
            V[u[1]] = sol[j]
        else:
            I_on[u[1]] = sol[j]
    return V, I_on, cond


def solve(netlist) -> dict:
    if any(e["kind"] in ("NPN", "OPAMP", "REG") for e in netlist):
        return solve_general(netlist)
    uf = _UF()
    for e in netlist:
        uf.find(e["n1"]); uf.find(e["n2"])
        if e["kind"] == "SW" and e["closed"]:
            uf.union(e["n1"], e["n2"])
    if uf.find(0) == uf.find(1):
        raise SympySolverError("battery short-circuited")
    batt = next(e for e in netlist if e["kind"] == "V")
    vbat = _rat(batt["value"])
    diodes = [e for e in netlist if e["kind"] in ("LED", "DIODE")]
    names = [d["name"] for d in diodes]
    consistent = []
    for states in itertools.product([False, True], repeat=len(diodes)):
        on = dict(zip(names, states))
        res = _solve_state(netlist, on, uf, vbat)
        if res is None:
            continue
        V, I_on, cond = res
        ok = True
        for d in diodes:
            vak = V[uf.find(d["n1"])] - V[uf.find(d["n2"])]
            if on[d["name"]] and I_on[d["name"]] < 0:
                ok = False
            if not on[d["name"]] and vak > _rat(d["value"]):
                ok = False
        if ok:
            consistent.append((on, V, I_on, cond))
    if len(consistent) != 1:
        raise SympySolverError(f"{len(consistent)} consistent diode states")
    on, V, I_on, cond = consistent[0]
    cond_r = {e["name"]: R for e, R in cond}
    cur, drop = {}, {}
    for e in netlist:
        if e["kind"] in ("V", "SW") and e["name"] not in cond_r:
            continue  # battery / closed switch currents are not node quantities here
        dv = V[uf.find(e["n1"])] - V[uf.find(e["n2"])]
        drop[e["name"]] = dv
        cur[e["name"]] = dv / cond_r[e["name"]] + I_on.get(e["name"], 0)
    plus = uf.find(1)
    supply = sp.Integer(0)
    for e in netlist:
        if e["kind"] == "V" or e["name"] not in cur:
            continue
        a, b = uf.find(e["n1"]), uf.find(e["n2"])
        if a == plus and b != plus:
            supply += cur[e["name"]]
        elif b == plus and a != plus:
            supply -= cur[e["name"]]
    return {
        "solver": "B-nodal-sympy-exact",
        "current": {k: float(v) for k, v in cur.items()},
        "drop": {k: float(v) for k, v in drop.items()},
        "supply_current": float(supply),
        "diode_on": on,
        "exact_supply_current": str(supply),
        "node_v": {str(n): float(V[uf.find(n)]) for n in sorted({e[k] for e in netlist for k in ("n1", "n2")})},
    }


# ---------------------------------------------------------------------------------------------------------
# Circuits with active parts (NPN, op-amp, 7805 regulator). Written independently of Solver A:
#   * exact rationals; closed switches merged into supernodes (as above)
#   * the regulator's state is decided directly from its rule, because its input is always the battery
#     node (known voltage); its output node then becomes a fixed-voltage node
#   * the circuit is split into independent sub-circuits at fixed-voltage nodes, and within each one
#     EVERY combination of diode / NPN / op-amp states is tried; exactly one must be self-consistent
ACTIVE = ("NPN", "OPAMP", "REG")
_STATES_B = {"LED": (False, True), "DIODE": (False, True), "NPN": ("off", "act", "sat"), "OPAMP": ("lin", "hi", "lo")}


def _terms(e):
    return [e[k] for k in ("n1", "n2", "n3", "n4") if k in e]


def _sub_solve(elems, comp_nodes, fixed, states):
    """Solve one sub-circuit for one state assignment. Returns (V, branch currents) or None."""
    free = sorted(comp_nodes)
    unk = [("v", n) for n in free]
    cons = []  # (current-unknown name, kind, data)
    cccs = []  # (controlling current unknown, from node, to node): beta * I flows from -> to
    leak = _rat(C.R_LEAK)
    cond = []  # (n1, n2, R, element name or None)
    for e in elems:
        k, n = e["kind"], e["name"]
        if k == "R":
            cond.append((e["n1"], e["n2"], _rat(e["value"]), n))
        elif k == "SW" and not e["closed"]:
            cond.append((e["n1"], e["n2"], leak, n))
        elif k in ("LED", "DIODE"):
            cond.append((e["n1"], e["n2"], leak, n))
            if states[n]:
                cons.append((n, "vsrc", (e["n1"], e["n2"], _rat(e["value"]))))
        elif k == "NPN":
            if states[n] == "sat":
                cons.append((n + ":be", "vsrc", (e["n3"], e["n2"], _rat(C.NPN_VBE))))
                cons.append((n + ":ce", "vsrc", (e["n1"], e["n2"], _rat(C.NPN_VCE_SAT))))
            elif states[n] == "act":
                cons.append((n + ":be", "vsrc", (e["n3"], e["n2"], _rat(C.NPN_VBE))))
                cccs.append((n + ":be", e["n1"], e["n2"]))  # beta * Ib from collector to emitter
                cond.append((e["n1"], e["n2"], leak, None))
            else:
                cond.append((e["n3"], e["n2"], leak, None))
                cond.append((e["n1"], e["n2"], leak, None))
        elif k == "OPAMP":
            st = states[n]
            if st == "lin":
                cons.append((n, "nullor", (e["n1"], e["n3"], e["n4"])))
            else:
                r = _rat(e["value"])
                cons.append((n, "vsrc", (e["n1"], e["n2"], r if st == "hi" else -r)))
    unk += [("i", c[0]) for c in cons]
    col = {u: j for j, u in enumerate(unk)}
    m = len(unk)

    def vterm(row, node, sign, const):
        """Add sign*V(node) to a row; returns the updated constant (fixed nodes move to the RHS)."""
        if node in fixed:
            return const - sign * fixed[node]
        row[col[("v", node)]] += sign
        return const

    rows, rhs = [], []
    for s in free:  # KCL: currents leaving node s sum to zero
        row = [sp.Integer(0)] * m
        const = sp.Integer(0)
        for a, b, R, _n in cond:
            for here, there in ((a, b), (b, a)):
                if here == s and here != there:
                    row[col[("v", s)]] += 1 / R
                    const = vterm(row, there, -1 / R, const)
        for name, kind, data in cons:
            if kind == "vsrc":
                a, b, _v = data
                if a == s:
                    row[col[("i", name)]] += 1   # source current leaves a ...
                if b == s:
                    row[col[("i", name)]] -= 1   # ... and enters b
            else:  # nullor: op-amp output pushes current i INTO its output node
                if data[0] == s:
                    row[col[("i", name)]] -= 1
        for ctrl, fr, to in cccs:
            if fr == s:
                row[col[("i", ctrl)]] += _rat(C.NPN_BETA)
            if to == s:
                row[col[("i", ctrl)]] -= _rat(C.NPN_BETA)
        rows.append(row)
        rhs.append(const)
    for name, kind, data in cons:
        row = [sp.Integer(0)] * m
        if kind == "vsrc":
            a, b, val = data
            const = vterm(row, a, 1, val)
            const = vterm(row, b, -1, const)
        else:
            _o, p, q = data
            const = vterm(row, p, 1, sp.Integer(0))
            const = vterm(row, q, -1, const)
        if all(x == 0 for x in row):
            return None
        rows.append(row)
        rhs.append(const)
    if m == 0:
        sol = []
    else:
        A = sp.Matrix(rows)
        if A.shape[0] != A.shape[1]:
            return None
        try:
            sol = list(A.LUsolve(sp.Matrix(rhs)))
        except (ValueError, ZeroDivisionError):
            return None
        if any(x.has(sp.nan, sp.zoo, sp.oo) for x in sol):
            return None
    V = dict(fixed)
    I = {}
    for u, j in col.items():
        (V if u[0] == "v" else I)[u[1]] = sol[j]
    return V, I


def _consistent(elems, states, V, I):
    for e in elems:
        k, n = e["kind"], e["name"]
        if k in ("LED", "DIODE"):
            vak = V[e["n1"]] - V[e["n2"]]
            if states[n] and I[n] < 0:
                return False
            if not states[n] and vak > _rat(e["value"]):
                return False
        elif k == "NPN":
            if states[n] == "sat":
                ib, ic = I[n + ":be"], I[n + ":ce"]
                if ib < 0 or ic < 0 or _rat(C.NPN_BETA) * ib < ic:
                    return False
            elif states[n] == "act":
                if I[n + ":be"] < 0 or V[e["n1"]] - V[e["n2"]] < _rat(C.NPN_VCE_SAT):
                    return False
            elif V[e["n3"]] - V[e["n2"]] > _rat(C.NPN_VBE):
                return False
        elif k == "OPAMP":
            r, vd, vo = _rat(e["value"]), V[e["n3"]] - V[e["n4"]], V[e["n1"]]
            st = states[n]
            if (st == "lin" and abs(vo) > r) or (st == "hi" and vd < 0) or (st == "lo" and vd > 0):
                return False
    return True


def solve_general(netlist) -> dict:
    uf = _UF()
    for e in netlist:
        for t in _terms(e):
            uf.find(t)
        if e["kind"] == "SW" and e["closed"]:
            uf.union(e["n1"], e["n2"])
    if uf.find(0) == uf.find(1):
        raise SympySolverError("battery short-circuited")
    net = [{**e, **{k: uf.find(e[k]) for k in ("n1", "n2", "n3", "n4") if k in e}} for e in netlist]
    batt = next(e for e in net if e["kind"] == "V")
    fixed = {uf.find(0): sp.Integer(0), batt["n1"]: _rat(batt["value"])}
    reg_state = {}
    for e in net:
        if e["kind"] == "REG":
            if e["n1"] not in fixed or e["n3"] not in fixed:
                raise SympySolverError("regulator input / ground not at a fixed voltage")
            vin = fixed[e["n1"]] - fixed[e["n3"]]
            if vin >= _rat(C.REG_MIN_IN):
                reg_state[e["name"]] = "reg"
                vout = fixed[e["n3"]] + _rat(C.REG_VOUT)
            else:
                reg_state[e["name"]] = "drop"
                vout = fixed[e["n1"]] - _rat(C.REG_DROPOUT)
            if e["n2"] in fixed and fixed[e["n2"]] != vout:
                raise SympySolverError("regulator output tied to another fixed voltage")
            fixed[e["n2"]] = vout
    # sub-circuits: union non-fixed terminals of each element
    sub = _UF()
    body = [e for e in net if e["kind"] not in ("V", "REG") and not (e["kind"] == "SW" and e["closed"])]
    for e in body:
        ts = [t for t in _terms(e) if t not in fixed]
        for t in ts:
            sub.find(t)
        for t in ts[1:]:
            sub.union(ts[0], t)
    groups = {}
    for e in body:
        ts = [t for t in _terms(e) if t not in fixed]
        key = sub.find(ts[0]) if ts else ("fixed", e["name"])
        groups.setdefault(key, []).append(e)
    V = dict(fixed)
    I = {}
    states = dict(reg_state)
    for key, elems in sorted(groups.items(), key=lambda kv: str(kv[0])):
        nodes = {t for e in elems for t in _terms(e) if t not in fixed}
        devs = [e for e in elems if e["kind"] in _STATES_B]
        found = []
        for combo in itertools.product(*[_STATES_B[e["kind"]] for e in devs]):
            st = {e["name"]: s for e, s in zip(devs, combo)}
            r = _sub_solve(elems, nodes, fixed, st)
            if r is None:
                continue
            if _consistent(elems, st, r[0], r[1]):
                found.append((st, r))
        if len(found) != 1:
            raise SympySolverError(f"sub-circuit {key}: {len(found)} consistent states")
        st, (Vs, Is) = found[0]
        states.update(st)
        V.update(Vs)
        I.update(Is)
    leak = _rat(C.R_LEAK)
    cur, drop = {}, {}
    for e in net:
        k, n = e["kind"], e["name"]
        if k in ("V", "NPN", "OPAMP", "REG") or (k == "SW" and e["closed"]):
            continue
        dv = V[e["n1"]] - V[e["n2"]]
        drop[n] = dv
        if k == "R":
            cur[n] = dv / _rat(e["value"])
        elif k in ("LED", "DIODE"):
            cur[n] = dv / leak + I.get(n, 0)
        else:
            cur[n] = dv / leak
    dev_cur = {}
    for e in net:
        k, n = e["kind"], e["name"]
        if k == "NPN":
            if states[n] == "sat":
                dev_cur[n] = {"ib": I[n + ":be"], "ic": I[n + ":ce"]}
            elif states[n] == "act":
                dev_cur[n] = {"ib": I[n + ":be"],
                              "ic": _rat(C.NPN_BETA) * I[n + ":be"] + (V[e["n1"]] - V[e["n2"]]) / leak}
            else:
                dev_cur[n] = {"ib": (V[e["n3"]] - V[e["n2"]]) / leak, "ic": (V[e["n1"]] - V[e["n2"]]) / leak}
        elif k == "OPAMP":
            dev_cur[n] = {"iout": I[n] if states[n] == "lin" else None}
    # current each element draws out of a node (two-terminal parts and active-part terminals)
    def leaving(node):
        tot = sp.Integer(0)
        for e in net:
            k, n = e["kind"], e["name"]
            if n in cur:
                if e["n1"] == node and e["n2"] != node:
                    tot += cur[n]
                elif e["n2"] == node and e["n1"] != node:
                    tot -= cur[n]
            elif k == "NPN":
                c = dev_cur[n]
                if e["n1"] == node:
                    tot += c["ic"]
                if e["n3"] == node:
                    tot += c["ib"]
                if e["n2"] == node:
                    tot -= c["ic"] + c["ib"]
        return tot

    for e in net:  # regulator: output current = what its output node delivers; input current is the same
        if e["kind"] == "REG":
            iout = leaving(e["n2"])
            if iout < 0:
                raise SympySolverError("regulator would have to sink current")
            dev_cur[e["name"]] = {"iout": iout}
    for e in net:  # op-amps that are clipped: output current from KCL at the output node
        if e["kind"] == "OPAMP" and dev_cur[e["name"]]["iout"] is None:
            dev_cur[e["name"]]["iout"] = leaving(e["n1"])
    supply = leaving(batt["n1"])
    for e in net:
        if e["kind"] == "REG" and e["n1"] == batt["n1"]:
            supply += dev_cur[e["name"]]["iout"]
        if e["kind"] == "REG" and e["n3"] == batt["n1"]:
            raise SympySolverError("unsupported regulator wiring")
    node_v = {str(n): float(V[uf.find(n)]) for n in sorted({t for e in netlist for t in _terms(e)})}
    return {
        "solver": "B-nodal-sympy-exact",
        "current": {k: float(v) for k, v in cur.items()},
        "drop": {k: float(v) for k, v in drop.items()},
        "supply_current": float(supply),
        "diode_on": {e["name"]: states[e["name"]] for e in net if e["kind"] in ("LED", "DIODE")},
        "device_state": {e["name"]: states[e["name"]] for e in net if e["kind"] in ACTIVE},
        "device_current": {n: {k: float(v) for k, v in d.items()} for n, d in dev_cur.items()},
        "node_v": node_v,
        "exact_supply_current": str(supply),
    }
