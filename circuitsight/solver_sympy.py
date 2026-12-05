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
    }
