"""Design-review rules (skills D1-D4).

Every rule has two independently written derivations; the factory uses the *primary* one for the
reference answer and validation re-derives it with the *independent* one (mutation tests inject bugs
into one derivation and show the other catches them):

  D1  LED without its own current-limiting resistor
        primary      wiring graph: parts joined by a node of degree 2 carry the same current; an LED is
                     protected iff a resistor is in its same-current class
        independent  structure tree: an LED is protected iff a resistor is a sibling in its series string
  D2  LED current above the rating (20 mA)       primary: Solver B currents in A vs 0.020 A
                                                 independent: Solver A currents converted to mA vs 20
  D3  resistor power above the rating (0.25 W)   primary: P = |I * V| from Solver B
                                                 independent: P = V^2 / R from Solver A's voltage drop only
  D4  short circuit across the source, switches as drawn
        primary      union-find over closed switches: battery terminals in one set?
        independent  structure tree: is the whole load a zero-ohm path (closed switches only)?
        electrical   (stored as evidence) supply current with closed switches as 1 mOhm parts
"""
from __future__ import annotations

import copy
from collections import defaultdict

from . import config as C


def _lab(s):
    return (s[0], int(s[1:]))


# ------------------------------------------------------------------ shared graph helpers
def prune_dangling(net):
    """Drop parts that hang from a single node (distractor stubs): they never carry current."""
    elems = [dict(e) for e in net]
    changed = True
    while changed:
        changed = False
        deg = defaultdict(int)
        for e in elems:
            deg[e["n1"]] += 1
            deg[e["n2"]] += 1
        keep = [e for e in elems if deg[e["n1"]] > 1 and deg[e["n2"]] > 1]
        if len(keep) != len(elems):
            elems, changed = keep, True
    return elems


def same_current_classes(net, max_degree=2):
    """Union parts that meet at a node joining exactly two parts (they carry the same current)."""
    elems = prune_dangling(net)
    parent = {e["name"]: e["name"] for e in elems}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    at = defaultdict(list)
    for e in elems:
        at[e["n1"]].append(e["name"])
        at[e["n2"]].append(e["name"])
    for names in at.values():
        if 2 <= len(names) <= max_degree:
            for o in names[1:]:
                parent[find(o)] = find(names[0])
    kinds = {e["name"]: e["kind"] for e in elems}
    return find, kinds


# ------------------------------------------------------------------ D1
def unprotected_leds_graph(net, max_degree=2):
    find, kinds = same_current_classes(net, max_degree)
    leds = [n for n, k in kinds.items() if k == "LED"]
    out = []
    for led in leds:
        if not any(kinds[o] == "R" and find(o) == find(led) for o in kinds):
            out.append(led)
    return sorted(out, key=_lab)


def unprotected_leds_tree(spec):
    comps = spec["components"]
    out = []

    def walk(node, parent):
        if node["t"] == "L":
            if comps[node["n"]]["kind"] == "LED":
                prot = parent is not None and parent["t"] == "S" and any(
                    c["t"] == "L" and comps[c["n"]]["kind"] == "R" for c in parent["c"])
                if not prot:
                    out.append(node["n"])
            return
        if node["t"] == "X":
            return
        for ch in node["c"]:
            walk(ch, node)

    walk(spec["tree"], None)
    return sorted(out, key=_lab)


# ------------------------------------------------------------------ D2 / D3
def leds_over_current(spec, sol):
    lim = C.LED_MAX_MA / 1000.0
    return sorted((n for n, c in spec["components"].items()
                   if c["kind"] == "LED" and sol["current"][n] > lim), key=_lab)


def leds_over_current_indep(net, sol):
    return sorted((e["name"] for e in net
                   if e["kind"] == "LED" and 1000.0 * sol["current"][e["name"]] > C.LED_MAX_MA), key=_lab)


def resistors_over_power(spec, sol):
    return sorted((n for n, c in spec["components"].items()
                   if c["kind"] == "R" and abs(sol["current"][n] * sol["drop"][n]) > C.R_MAX_W), key=_lab)


def resistors_over_power_indep(net, sol):
    return sorted((e["name"] for e in net
                   if e["kind"] == "R" and sol["drop"][e["name"]] ** 2 / e["value"] > C.R_MAX_W), key=_lab)


def led_currents_ma(spec, sol):
    return {n: 1000.0 * sol["current"][n] for n, c in spec["components"].items() if c["kind"] == "LED"}


def resistor_powers(spec, sol):
    return {n: abs(sol["current"][n] * sol["drop"][n]) for n, c in spec["components"].items() if c["kind"] == "R"}


def d2_ambiguous(spec, sol):
    lo, hi = C.D2_AMBIG_MA
    return any(lo < i < hi for i in led_currents_ma(spec, sol).values())


def d3_ambiguous(spec, sol):
    lo, hi = C.D3_AMBIG_W
    return any(lo < p < hi for p in resistor_powers(spec, sol).values())


# ------------------------------------------------------------------ D4
def source_shorted_graph(net):
    parent = {}

    def find(x):
        parent.setdefault(x, x)
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for e in net:
        if e["kind"] == "SW" and e["closed"]:
            parent[find(e["n1"])] = find(e["n2"])
    return find(1) == find(0)


def source_shorted_tree(spec):
    comps = spec["components"]

    def zero(node):
        t = node["t"]
        if t == "L":
            c = comps[node["n"]]
            return c["kind"] == "SW" and bool(c["closed"])
        if t == "X":
            return False
        if t == "S":
            return all(zero(ch) for ch in node["c"] if ch["t"] != "X")
        if t == "P":
            return any(zero(ch) for ch in node["c"])
        if t == "B":
            a, b, c, d, e = (zero(ch) for ch in node["c"])
            return (a and c) or (b and d) or (a and e and d) or (b and e and c)
        raise ValueError(t)

    return zero(spec["tree"])


def short_check_current(net):
    """Electrical cross-check: supply current with every closed switch replaced by 1 mOhm."""
    from . import solver_mna
    n2 = copy.deepcopy(net)
    for e in n2:
        if e["kind"] == "SW" and e["closed"]:
            e.update(kind="R", value=C.SHORT_CHECK_OHMS, closed=None)
    return solver_mna.solve(n2)["supply_current"]


SHORT_CURRENT_A = 10.0  # a real (non-shorted) circuit here draws < 0.5 A; a short through 1 mOhm draws kA
