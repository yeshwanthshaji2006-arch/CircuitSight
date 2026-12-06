"""Seeded random circuit generator.

A circuit is described by a *spec*: a battery, a dict of components and a structure tree.
The tree says how parts are wired (series / parallel / bridge / dangling stub). Everything
else is derived from the spec:

    spec --to_netlist()--> netlist  --solvers-->  reference answers
    spec --render()------> image

Tree node types (JSON-serialisable dicts):
    {"t": "L", "n": "R1"}                  a single component (leaf)
    {"t": "S", "c": [...]}                 children in series (left to right = from + side)
    {"t": "P", "c": [...]}                 children in parallel (top to bottom)
    {"t": "B", "c": [a, b, c, d, e]}       Wheatstone bridge: a=L-T, b=L-Bot, c=T-R, d=Bot-R, e=T-Bot
    {"t": "X", "n": "R9"}                  distractor stub: resistor hanging from a junction, far end open
"""
from __future__ import annotations

import copy
import random

from . import config as C

FAMILIES_BY_TIER = {
    "L1": ["series", "parallel"],
    "L2": ["series", "parallel", "series_parallel", "switch_led"],
    "L3": ["series_parallel", "ladder", "bridge", "switch_led"],
    "L4": ["series_parallel", "ladder", "bridge", "switch_led"],
}
LED_FAMILIES = {"switch_led"}
LED_R_RANGE = (33, 1000)  # LED circuits: low enough that some LEDs exceed their 20 mA rating (D2)
LOW_OHM_P = 0.35  # share of resistive circuits built from 22-1000 ohm parts (power-rating faults)
BYPASS_P = 0.3  # share of L2-L4 circuits with a bypass switch (source short when closed across the load)


# ---------------------------------------------------------------- value helpers
def e12_values(lo: int, hi: int) -> list[int]:
    vals = []
    for dec in range(1, 7):
        for m in C.E12:
            v = int(round(m * 10 ** dec))
            if lo <= v <= hi:
                vals.append(v)
    return sorted(set(vals))


def _trim(x: float) -> str:
    s = f"{x:.3f}".rstrip("0").rstrip(".")
    return s


def format_ohms(v: int, style: str) -> str:
    """Render a resistance in one of three common schematic notations."""
    if v >= 1000:
        k = _trim(v / 1000)
        if style == "kohm":
            return f"{k}kΩ"
        if style == "rkm":  # IEC 60062 'RKM' code, e.g. 4k7
            return k.replace(".", "k") if "." in k else f"{k}k"
        return f"{v} Ω"
    if style == "kohm":
        return f"{v}Ω"
    if style == "rkm":
        return f"{v}R"
    return f"{v} Ω"


# ---------------------------------------------------------------- builder
class Builder:
    def __init__(self, rng: random.Random, profile: str, low_ohm: bool = False):
        self.rng = rng
        self.profile = profile
        self.low_ohm = low_ohm  # small resistors: some will dissipate more than 0.25 W (design rule D3)
        self.comps: dict[str, dict] = {}
        self._n = 0

    def _name(self, prefix):
        self._n += 1
        return f"_{prefix}{self._n}"  # temporary; renamed in drawing order later

    def R(self):
        lo, hi = LED_R_RANGE if self.profile == "led" else ((22, 1000) if self.low_ohm else (100, 47000))
        name = self._name("R")
        self.comps[name] = {"kind": "R", "value": self.rng.choice(e12_values(lo, hi))}
        return {"t": "L", "n": name}

    def LED(self):
        name = self._name("D")
        self.comps[name] = {"kind": "LED", "vf": C.LED_VF, "rev": False}
        return {"t": "L", "n": name}

    def DIODE(self):
        name = self._name("D")
        self.comps[name] = {"kind": "DIODE", "vf": C.DIODE_VF, "rev": False}
        return {"t": "L", "n": name}

    def SW(self):
        name = self._name("S")
        self.comps[name] = {"kind": "SW", "closed": self.rng.random() < 0.5}
        return {"t": "L", "n": name}


def _split(rng, n, k):
    cuts = sorted(rng.sample(range(1, n), k - 1))
    return [b - a for a, b in zip([0] + cuts, cuts + [n])]


def _series(children):
    flat = []
    for ch in children:
        if ch["t"] == "S":
            flat.extend(ch["c"])
        else:
            flat.append(ch)
    return flat[0] if len(flat) == 1 else {"t": "S", "c": flat}


def _parallel(children):
    flat = []
    for ch in children:
        if ch["t"] == "P":
            flat.extend(ch["c"])
        else:
            flat.append(ch)
    return {"t": "P", "c": flat}


def branch(b: Builder, size: int):
    """A series string of `size` parts that always contains a resistor (so no short circuits)."""
    leaves = [b.R()]
    has = {"LED": False, "SW": False, "DIODE": False}
    for _ in range(size - 1):
        r = b.rng.random()
        if b.profile == "led" and not has["LED"] and r < 0.40:
            leaves.append(b.LED()); has["LED"] = True
        elif not has["SW"] and r < 0.62:
            leaves.append(b.SW()); has["SW"] = True
        elif b.profile == "led" and not has["DIODE"] and r < 0.70:
            leaves.append(b.DIODE()); has["DIODE"] = True
        else:
            leaves.append(b.R())
    b.rng.shuffle(leaves)
    return _series(leaves)


def gen_series(b, n):
    return branch(b, n) if n > 1 else b.R()


def gen_parallel(b, n):
    k = min(n, b.rng.randint(2, 4))
    if n >= 3 and k >= 3 and b.rng.random() < 0.5:
        # two lone resistors side by side: a genuine parallel pair (keeps the topology question balanced)
        rest_n, rest_k = n - 2, min(k - 2, n - 2)
        return _parallel([b.R(), b.R()] + [branch(b, p) for p in _split(b.rng, rest_n, rest_k)])
    return _parallel([branch(b, p) for p in _split(b.rng, n, k)])


def gen_sp(b, n, depth=0):
    if n <= 2 or (depth >= 1 and b.rng.random() < 0.45) or depth >= 3:
        return branch(b, n)
    k = b.rng.randint(2, min(3, n))
    parts = _split(b.rng, n, k)
    kids = [gen_sp(b, p, depth + 1) for p in parts]
    return _series(kids) if b.rng.random() < 0.5 else _parallel(kids)


def gen_ladder(b, n):
    if n == 1:
        return b.R()
    if n == 2:
        return _series([b.R(), b.R()])
    return _series([b.R(), _parallel([b.R(), gen_ladder(b, n - 2)])])


def gen_bridge(b, n):
    core = {"t": "B", "c": [b.R() for _ in range(5)]}
    extra = n - 5
    before = [b.R() for _ in range(b.rng.randint(0, extra))]
    after = []
    for _ in range(extra - len(before)):
        after.append(b.SW() if (not after and b.rng.random() < 0.3) else b.R())
    return _series(before + [core] + after) if extra else core


BARE_LED_P = 0.5  # share of switch/LED circuits with one LED branch lacking its own resistor (D1 fault)


def gen_switch_led(b, n):
    def led_branch(bare=False):
        parts = [b.SW(), b.LED()] if bare else [b.SW(), b.R(), b.LED()]
        b.rng.shuffle(parts)
        return _series(parts)

    # A 'bare' LED branch has no resistor of its own; its resistor moves upstream (in series with the
    # whole group) so the part count is unchanged and the circuit stays solvable. At most one bare
    # branch per group: two ideal LEDs straight in parallel would be ill-posed.
    bare = n >= 4 and b.rng.random() < BARE_LED_P
    if n <= 5:
        if bare:
            kids = [led_branch(True)] + [branch(b, 1) for _ in range(n - 3)]
            return _series([b.R(), _parallel(kids)])
        kids = [led_branch()] + [branch(b, 1) for _ in range(n - 3)]
        return _parallel(kids) if len(kids) > 1 else kids[0]
    k = n // 3
    rem = n - 3 * k + (1 if bare else 0)
    kids = [led_branch(bare and i == 0) for i in range(k)]
    b.rng.shuffle(kids)
    par = _parallel(kids)
    return _series([b.R() for _ in range(rem)] + [par]) if rem else par


def _r_leaf_paths(node, path=()):
    """Paths to resistor leaves that may be wrapped (not bridge arms)."""
    if node["t"] == "L":
        return [path] if node["n"].startswith("_R") else []
    if node["t"] in ("X", "B"):
        return []
    out = []
    for i, ch in enumerate(node["c"]):
        out.extend(_r_leaf_paths(ch, path + (i,)))
    return out


def add_bypass(b, tree, mode):
    """A switch wired across the whole load ('whole': closed = short across the source) or across one
    resistor ('local': closed = that resistor bypassed). Design-review fodder for D4."""
    sw = b.SW()
    if mode == "whole":
        return _parallel([tree, sw])
    paths = _r_leaf_paths(tree)
    if not paths:
        return _parallel([tree, sw])
    path = b.rng.choice(paths)
    if not path:
        return _parallel([tree, sw])
    node = tree
    for i in path[:-1]:
        node = node["c"][i]
    if node["t"] == "P":  # resistor is itself a parallel branch: the switch joins that group
        node["c"].append(sw)
        return tree
    leaf = node["c"][path[-1]]
    node["c"][path[-1]] = {"t": "P", "c": [leaf, sw]}
    return tree


GENERATORS = {
    "series": gen_series,
    "parallel": gen_parallel,
    "series_parallel": gen_sp,
    "ladder": gen_ladder,
    "bridge": gen_bridge,
    "switch_led": gen_switch_led,
}


# ---------------------------------------------------------------- tree utilities
def iter_leaves(tree):
    """Yield component names in drawing (depth-first, left-to-right, top-to-bottom) order."""
    t = tree["t"]
    if t in ("L", "X"):
        yield tree["n"]
    else:
        for ch in tree["c"]:
            yield from iter_leaves(ch)


def rename_tree(tree, mapping):
    t = copy.deepcopy(tree)

    def walk(node):
        if node["t"] in ("L", "X"):
            node["n"] = mapping[node["n"]]
        else:
            for ch in node["c"]:
                walk(ch)

    walk(t)
    return t


def _has_types(tree, types):
    found = set()

    def walk(node):
        found.add(node["t"])
        for ch in node.get("c", []):
            walk(ch)

    walk(tree)
    return types <= found


# ---------------------------------------------------------------- top level
def tier_for(n):
    for tier, (lo, hi) in C.TIERS.items():
        if lo <= n <= hi:
            return tier
    raise ValueError(n)


def generate_spec(rng: random.Random, tier: str, circuit_id: str, family: str | None = None) -> dict:
    """Draw one random circuit spec for the tier. Deterministic given the rng state."""
    lo, hi = C.TIERS[tier]
    family = family or rng.choice(FAMILIES_BY_TIER[tier])
    if family == "bridge":
        lo = max(lo, 5)
    if family == "switch_led":
        lo = max(lo, 4) if tier != "L1" else lo
    with_stub = tier == "L4" and rng.random() < 0.6
    n = rng.randint(lo, hi)
    bypass = None
    if tier != "L1" and rng.random() < BYPASS_P:
        bypass = "whole" if rng.random() < 0.6 else "local"
    core_n = n - (1 if with_stub else 0) - (1 if bypass else 0)
    if family == "bridge":
        core_n = max(core_n, 5)
    if family == "switch_led":
        core_n = max(core_n, 3)
    if family == "switch_led":
        profile = "led"
    elif family in ("series", "parallel", "series_parallel"):
        profile = "led" if rng.random() < 0.65 else "resistive"
    else:
        profile = "resistive"

    low_ohm = profile == "resistive" and rng.random() < LOW_OHM_P
    for _attempt in range(20):
        b = Builder(rng, profile, low_ohm)
        tree = GENERATORS[family](b, core_n)
        if family == "series_parallel" and not _has_types(tree, {"S", "P"}):
            continue
        break

    # optional reversed LED (a "fault")
    leds = [k for k, c in b.comps.items() if c["kind"] == "LED"]
    if leds and rng.random() < 0.45:
        b.comps[rng.choice(leds)]["rev"] = True
    diodes = [k for k, c in b.comps.items() if c["kind"] == "DIODE"]
    if diodes and rng.random() < 0.2:
        b.comps[rng.choice(diodes)]["rev"] = True
    if bypass:
        # local bypasses only in resistive circuits: across an LED's resistor it would blur rule D1
        tree = add_bypass(b, tree, bypass if profile == "resistive" else "whole")

    if with_stub:
        stub_name = b._name("R")
        b.comps[stub_name] = {"kind": "R", "value": rng.choice(e12_values(100, 47000)), "stub": True}
        stub = {"t": "X", "n": stub_name}
        if tree["t"] == "S":
            tree["c"].insert(rng.randint(1, len(tree["c"]) - 1), stub)
        else:
            tree = {"t": "S", "c": [tree, stub]}

    # rename in drawing order: R1.., D1.. (LEDs and diodes share D so the name never reveals the type), S1..
    counters = {"R": 0, "D": 0, "S": 0}
    mapping = {}
    for tmp in iter_leaves(tree):
        prefix = tmp[1]
        counters[prefix] += 1
        mapping[tmp] = f"{prefix}{counters[prefix]}"
    tree = rename_tree(tree, mapping)
    comps = {mapping[k]: v for k, v in b.comps.items()}
    comps = {k: comps[k] for k in sorted(comps, key=lambda s: (s[0], int(s[1:])))}

    # value labels: one notation per circuit, mixed notations for L3/L4
    circuit_style = rng.choice(["kohm", "rkm", "plain"])
    for name, c in comps.items():
        if c["kind"] == "R":
            style = rng.choice(["kohm", "rkm", "plain"]) if tier in ("L3", "L4") else circuit_style
            c["label"] = format_ohms(c["value"], style)
            c["label_style"] = style

    volts = rng.choice(C.BATTERY_VOLTS if profile == "resistive" else [5, 9, 12, 12])
    n_drawn = sum(1 for _ in iter_leaves(tree))
    return {
        "circuit_id": circuit_id,
        "family": family,
        "profile": profile,
        "tier": tier_for(n_drawn) if n_drawn >= 2 else "L1",
        "n_components": n_drawn,
        "has_distractor": with_stub,
        "low_ohm": low_ohm,
        "bypass": (bypass if profile == "resistive" else "whole") if bypass else None,
        "battery": {"name": "V1", "volts": float(volts)},
        "components": comps,
        "tree": tree,
    }


def to_netlist(spec: dict) -> list[dict]:
    """Flatten a spec into a netlist. Node 0 = ground (battery -), node 1 = battery +.

    Element fields: name, kind (V/R/LED/DIODE/SW), n1, n2, value, closed.
    For diodes n1 = anode, n2 = cathode. For V, n1 = + terminal.
    """
    if spec.get("module"):
        from .modules import module_netlist
        return module_netlist(spec)
    comps = spec["components"]
    elements = [{"name": spec["battery"]["name"], "kind": "V", "n1": 1, "n2": 0,
                 "value": spec["battery"]["volts"], "closed": None}]
    counter = [1]

    def new():
        counter[0] += 1
        return counter[0]

    def add(name, a, b):
        c = comps[name]
        k = c["kind"]
        if k in ("LED", "DIODE"):
            an, ca = (b, a) if c.get("rev") else (a, b)
            elements.append({"name": name, "kind": k, "n1": an, "n2": ca, "value": c["vf"], "closed": None})
        elif k == "SW":
            elements.append({"name": name, "kind": k, "n1": a, "n2": b, "value": 0.0, "closed": c["closed"]})
        else:
            elements.append({"name": name, "kind": k, "n1": a, "n2": b, "value": float(c["value"]), "closed": None})

    def build(node, a, b):
        t = node["t"]
        if t == "L":
            add(node["n"], a, b)
        elif t == "S":
            real = [ch for ch in node["c"] if ch["t"] != "X"]
            cur, seen = a, 0
            for ch in node["c"]:
                if ch["t"] == "X":
                    add(ch["n"], cur, new())  # dangling stub: far node has no other connection
                    continue
                seen += 1
                end = b if seen == len(real) else new()
                build(ch, cur, end)
                cur = end
        elif t == "P":
            for ch in node["c"]:
                build(ch, a, b)
        elif t == "B":
            top, bot = new(), new()
            ra, rb, rc, rd, re_ = node["c"]
            build(ra, a, top); build(rb, a, bot); build(rc, top, b); build(rd, bot, b); build(re_, top, bot)
        else:
            raise ValueError(t)

    build(spec["tree"], 1, 0)
    return elements
