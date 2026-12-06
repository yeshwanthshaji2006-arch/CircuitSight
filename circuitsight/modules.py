"""Block-built schematics: GPIO dividers, NPN LED drivers, op-amp stages, 7805 regulators and L5 "boards".

Tree circuits (netlist.py) cover series / parallel / bridge structures. Real schematics also have
three-terminal parts, power rails drawn as net labels, signal wires that CROSS other wires (no dot =
not connected) and junction dots. Those circuits are built here from *blocks*:

    ledcol   rail -> [switch] -> R -> LED -> GND
    rcol     rail -> R -> R -> GND
    div      rail -> Ra -> node -> Rb -> GND, the node feeds a target (ESP32 GPIO pin or op-amp)
    npn      LED driver: rail -> Rc -> LED -> collector; base from a switch + Rb, or from a divider + Rb
    reg      7805: battery rail in, "+5V" rail out
    opamp    inverting / non-inverting stage on a divider signal, output node OUT with load RL
    mcu      ESP32 block with one GPIO input pin (3.3 V max), fed by a divider

The spec stores the blocks (not coordinates). `module_netlist(spec)` builds the netlist and
`module_prims(spec, layout, style)` draws it, so layout twins (mirror / column order) and minimal pairs
(changed value, flipped switch, added junction dot) re-use the same machinery as tree circuits.
"""
from __future__ import annotations

import copy
import random

from . import config as C
from .netlist import e12_values, format_ohms

TOP = 0.0          # rail level (net-label flag or rail wire)
HDR = -2.4         # end of the wire-only header zone; components start below it
SLOT = 3.0         # vertical component length
GND_Y = -12.6      # ground level
BANDS = (-0.9, -1.6)  # y of signal wires routed through the header zone (they cross column spines)
COLW = 4.6         # default column width

BLOCK_SIZES = {"ledcol": (2, 3), "rcol": (2, 2), "div": (2, 2), "npn_sw": (5, 5), "npn_div": (6, 6),
               "reg": (1, 1), "opamp_inv": (4, 4), "opamp_non": (4, 4), "mcu": (0, 0)}

# ------------------------------------------------------------------------------------------- generation
FAMILIES = ("gpio", "npn_led", "opamp", "regulator", "board")


def _rv(rng, lo, hi):
    return rng.choice(e12_values(lo, hi))


def generate_module_spec(rng: random.Random, tier: str, circuit_id: str, family: str | None = None) -> dict:
    """Draw a block-built circuit for the tier (L2-L5)."""
    if family is None:
        family = "board" if tier == "L5" else rng.choice(["gpio", "npn_led", "opamp", "regulator"])
    volts = rng.choice([5.0, 6.0, 9.0, 12.0] if family in ("regulator", "board") else [5.0, 9.0, 12.0])
    if family == "board":
        volts = rng.choice([9.0, 12.0])
    blocks = []
    uid = [0]

    def add(t, **kw):
        uid[0] += 1
        b = {"id": f"b{uid[0]}", "type": t, "rail": "VIN", **kw}
        blocks.append(b)
        return b

    def div_for(target, rail="VIN"):
        return add("div", target=target, rail=rail)

    want = {"L2": (4, 5), "L3": (6, 8), "L4": (9, 12), "L5": (20, 30)}[tier]
    if family == "gpio":
        div_for("mcu")
        add("mcu")
    elif family == "npn_led":
        add("npn_div" if rng.random() < 0.6 else "npn_sw")
    elif family == "opamp":
        div_for("opamp")
        add("opamp_inv" if rng.random() < 0.5 else "opamp_non")
    elif family == "regulator":
        add("reg")
        add("ledcol", rail="5V", sw=rng.random() < 0.4)
    else:  # board: regulator + mixed blocks on two rails, always a GPIO divider and crossings
        add("reg")
        div_for("mcu", rail=rng.choice(["VIN", "5V"]))
        add("mcu")
        pool = ["npn_div", "npn_sw", "ledcol", "ledcol", "rcol", "opamp"]
        rng.shuffle(pool)
        for t in pool:
            if t == "opamp":
                div_for("opamp", rail=rng.choice(["VIN", "5V"]))
                add("opamp_inv" if rng.random() < 0.5 else "opamp_non")
            else:
                add(t, rail=rng.choice(["VIN", "5V"]), sw=(t == "ledcol" and rng.random() < 0.5))
            if count_parts(blocks) >= want[0]:
                break
    # pad with passive columns until the part count reaches the tier range
    for _ in range(12):
        n = count_parts(blocks)
        if n >= want[0]:
            break
        room = want[1] - n
        rail = rng.choice(["VIN", "5V"]) if any(b["type"] == "reg" for b in blocks) else "VIN"
        if room >= 3 and rng.random() < 0.5:
            add("ledcol", rail=rail, sw=True)
        elif room >= 2:
            add(rng.choice(["ledcol", "rcol"]), rail=rail, sw=False)
        else:
            break
    if any(b["type"] == "reg" for b in blocks) and not any(
            b.get("rail") == "5V" for b in blocks if b["type"] not in ("reg", "mcu")):
        cand = [b for b in blocks if b["type"] not in ("reg", "mcu")]
        if not cand:
            return None
        rng.choice(cand)["rail"] = "5V"   # the +5V rail must feed something
    if not (want[0] <= count_parts(blocks) <= want[1]):
        return None
    comps = {}
    counters = {"R": 0, "D": 0, "S": 0, "Q": 0, "U": 0}

    def name(prefix):
        counters[prefix] += 1
        return f"{prefix}{counters[prefix]}"

    notation = rng.choice(["kohm", "rkm", "plain"])

    def R(lo, hi):
        n = name("R")
        v = _rv(rng, lo, hi)
        st = rng.choice(["kohm", "rkm", "plain"]) if tier in ("L4", "L5") else notation
        comps[n] = {"kind": "R", "value": v, "label": format_ohms(v, st), "label_style": st}
        return n

    for b in blocks:
        t = b["type"]
        if t == "ledcol":
            if b.get("sw"):
                b["sw_name"] = name("S")
                comps[b["sw_name"]] = {"kind": "SW", "closed": rng.random() < 0.5}
            b["r"] = R(150, 1000)
            b["led"] = name("D")
            comps[b["led"]] = {"kind": "LED", "vf": C.LED_VF, "rev": False}
        elif t == "rcol":
            b["r1"], b["r2"] = R(220, 22000), R(220, 22000)
        elif t == "div":
            b["ra"], b["rb"] = R(1000, 47000), R(1000, 47000)
        elif t in ("npn_sw", "npn_div"):
            if t == "npn_sw":
                b["sw_name"] = name("S")
                comps[b["sw_name"]] = {"kind": "SW", "closed": rng.random() < 0.55}
            else:
                b["ra"], b["rb2"] = R(1000, 47000), R(1000, 47000)
            b["rb"] = R(1000, 47000)
            b["rc"] = R(150, 1000)
            b["led"] = name("D")
            comps[b["led"]] = {"kind": "LED", "vf": C.LED_VF, "rev": False}
            b["q"] = name("Q")
            comps[b["q"]] = {"kind": "NPN"}
        elif t == "reg":
            b["u"] = name("U")
            comps[b["u"]] = {"kind": "REG", "part": "7805"}
        elif t in ("opamp_inv", "opamp_non"):
            b["r_in"], b["r_f"] = R(1000, 47000), R(1000, 100000)
            b["rl"] = R(1000, 10000)
            b["u"] = name("U")
            comps[b["u"]] = {"kind": "OPAMP", "rail": C.OPAMP_RAIL}
    # link dividers to their targets
    mcu = next((b for b in blocks if b["type"] == "mcu"), None)
    opamps = [b for b in blocks if b["type"] in ("opamp_inv", "opamp_non")]
    for b in blocks:
        if b["type"] == "div":
            if b["target"] == "mcu":
                b["target"] = mcu["id"]
            else:
                b["target"] = opamps.pop(0)["id"]
    comps = {k: comps[k] for k in sorted(comps, key=lambda s: (s[0], int(s[1:])))}
    spec = {
        "circuit_id": circuit_id, "module": True, "family": family, "profile": "module",
        "tier": tier, "n_components": len(comps), "has_distractor": False, "low_ohm": False, "bypass": None,
        "battery": {"name": "V1", "volts": volts}, "components": comps, "blocks": blocks, "dots": [],
        "rails_as_labels": family == "board" or rng.random() < 0.4, "tree": None,
    }
    spec["testpoints"] = choose_testpoints(spec, rng)
    return spec


def count_parts(blocks):
    n = 0
    for b in blocks:
        lo, hi = BLOCK_SIZES[b["type"]]
        n += hi if b["type"] != "ledcol" else (3 if b.get("sw") else 2)
    return n


# ------------------------------------------------------------------------------------------- netlist
def _node_plan(spec):
    """Deterministic node numbers: 0 GND, 1 battery +, then the +5V rail and block nodes in block order.
    Junction dots added by a minimal-pair mutation merge two nets (signal net into the crossed net)."""
    nodes = {"GND": 0, "VIN": 1}
    nxt = [2]

    def new(key):
        nodes[key] = nxt[0]
        nxt[0] += 1
        return nodes[key]

    if any(b["type"] == "reg" for b in spec["blocks"]):
        new("5V")
    for b in spec["blocks"]:
        t, i = b["type"], b["id"]
        if t == "ledcol":
            if b.get("sw_name"):
                new(i + ":a")
            new(i + ":b")
        elif t == "rcol":
            new(i + ":m")
        elif t == "div":
            new(i + ":g")
        elif t in ("npn_sw", "npn_div"):
            new(i + ":a")      # switch output or divider node
            new(i + ":base")
            new(i + ":led_a")
            new(i + ":col")
        elif t in ("opamp_inv", "opamp_non"):
            new(i + ":m")      # inverting input node
            new(i + ":out")
    alias = {}
    for d in spec.get("dots", []):
        alias[d["signal_net"]] = d["other_net"]

    def resolve(key):
        seen = set()
        while key in alias and key not in seen:
            seen.add(key)
            key = alias[key]
        return nodes[key]

    return nodes, resolve


def rail_key(b):
    return "5V" if b.get("rail") == "5V" else "VIN"


def module_netlist(spec) -> list[dict]:
    comps = spec["components"]
    _nodes, N = _node_plan(spec)
    blocks = {b["id"]: b for b in spec["blocks"]}
    els = [{"name": spec["battery"]["name"], "kind": "V", "n1": 1, "n2": 0,
            "value": float(spec["battery"]["volts"]), "closed": None}]

    def R(n, a, b):
        els.append({"name": n, "kind": "R", "n1": a, "n2": b, "value": float(comps[n]["value"]), "closed": None})

    def LED(n, a, b):
        els.append({"name": n, "kind": "LED", "n1": a, "n2": b, "value": comps[n]["vf"], "closed": None})

    def SW(n, a, b):
        els.append({"name": n, "kind": "SW", "n1": a, "n2": b, "value": 0.0, "closed": comps[n]["closed"]})

    for b in spec["blocks"]:
        t, i = b["type"], b["id"]
        rail = N(rail_key(b))
        if t == "ledcol":
            top = rail
            if b.get("sw_name"):
                SW(b["sw_name"], rail, N(i + ":a"))
                top = N(i + ":a")
            R(b["r"], top, N(i + ":b"))
            LED(b["led"], N(i + ":b"), 0)
        elif t == "rcol":
            R(b["r1"], rail, N(i + ":m"))
            R(b["r2"], N(i + ":m"), 0)
        elif t == "div":
            R(b["ra"], rail, N(i + ":g"))
            R(b["rb"], N(i + ":g"), 0)
        elif t in ("npn_sw", "npn_div"):
            a = N(i + ":a")
            if t == "npn_sw":
                SW(b["sw_name"], rail, a)
            else:
                R(b["ra"], rail, a)
                R(b["rb2"], a, 0)
            R(b["rb"], a, N(i + ":base"))
            R(b["rc"], rail, N(i + ":led_a"))
            LED(b["led"], N(i + ":led_a"), N(i + ":col"))
            els.append({"name": b["q"], "kind": "NPN", "n1": N(i + ":col"), "n2": 0, "n3": N(i + ":base"),
                        "value": C.NPN_BETA, "closed": None})
        elif t == "reg":
            els.append({"name": b["u"], "kind": "REG", "n1": N("VIN"), "n2": N("5V"), "n3": 0,
                        "value": C.REG_VOUT, "closed": None})
        elif t in ("opamp_inv", "opamp_non"):
            src = next(x for x in spec["blocks"] if x["type"] == "div" and x["target"] == i)
            g, m, out = N(src["id"] + ":g"), N(i + ":m"), N(i + ":out")
            if t == "opamp_inv":
                R(b["r_in"], g, m)
                inp, inn = 0, m
            else:
                R(b["r_in"], m, 0)   # R_in is the gain resistor from the inverting input to GND
                inp, inn = g, m
            R(b["r_f"], m, out)
            R(b["rl"], out, 0)
            els.append({"name": b["u"], "kind": "OPAMP", "n1": out, "n2": 0, "n3": inp, "n4": inn,
                        "value": C.OPAMP_RAIL, "closed": None})
    return els


def named_nodes(spec) -> dict:
    """Node names shown in the drawing that questions may ask about."""
    _nodes, N = _node_plan(spec)
    out = {}
    for b in spec["blocks"]:
        if b["type"] == "mcu":
            src = next(x for x in spec["blocks"] if x["type"] == "div" and x["target"] == b["id"])
            out["GPIO"] = N(src["id"] + ":g")
        if b["type"] in ("opamp_inv", "opamp_non"):
            out["OUT"] = N(b["id"] + ":out")
        if b["type"] == "reg":
            out["+5V"] = N("5V")
    return out


# ------------------------------------------------------------------------------------------- drawing
def default_order(spec):
    """Left-to-right column order: VIN blocks, regulator, +5V blocks; the ESP32 block last;
    each op-amp right after its divider when the divider is not on the far side."""
    return [b["id"] for b in spec["blocks"]]


def column_order(spec, layout):
    blocks = {b["id"]: b for b in spec["blocks"]}
    ids = [b["id"] for b in spec["blocks"] if b["type"] not in ("mcu",)]
    perm_seed = layout.get("perm_seed")
    rng = random.Random(perm_seed) if perm_seed is not None else None
    if not spec.get("rails_as_labels"):
        # continuous rails: VIN columns left of the regulator, +5V columns right of it
        vin = [i for i in ids if blocks[i]["type"] != "reg" and rail_key(blocks[i]) == "VIN"]
        reg = [i for i in ids if blocks[i]["type"] == "reg"]
        v5 = [i for i in ids if blocks[i]["type"] != "reg" and rail_key(blocks[i]) == "5V"]
        if rng:
            rng.shuffle(vin)
            rng.shuffle(v5)
        ids = vin + reg + v5
    elif rng:
        rng.shuffle(ids)
    # targets must sit to the right of their divider: move each op-amp after its divider
    for b in spec["blocks"]:
        if b["type"] == "div" and blocks[b["target"]]["type"] != "mcu":
            tgt = b["target"]
            if ids.index(tgt) < ids.index(b["id"]):
                ids.remove(tgt)
                ids.insert(ids.index(b["id"]) + 1, tgt)
    mcu = [b["id"] for b in spec["blocks"] if b["type"] == "mcu"]
    return ids + mcu


class _Canvas:
    def __init__(self, spec, style):
        self.spec = spec
        self.prims = []
        self.labels_mode = spec.get("rails_as_labels")
        self.rail_text = {"VIN": f"{spec['battery']['volts']:g}V", "5V": "+5V"}
        self.spines = []     # (x, y_top, y_bottom, net_key, block_id): vertical wires in the header zone
        self.signals = []    # (net_key, y, x_from, x_to, source_block, target_block)
        self.anchor = {}     # named connection points for signals

    def add(self, kind, p1, p2=None, **kw):
        self.prims.append({"kind": kind, "p1": tuple(p1), "p2": tuple(p2 if p2 is not None else p1), **kw})

    def wire(self, a, b):
        if tuple(a) != tuple(b):
            self.add("wire", a, b)

    def part(self, kind, name, a, b, side="right"):
        self.add(kind, a, b, name=name, label_side=side)

    def rail_top(self, x, key, bid):
        """Connect a column to its supply rail at the top: net-label flag or rail wire tap."""
        if self.labels_mode:
            self.add("netflag", (x, TOP), text=self.rail_text[key], dir="up")
        else:
            self.add("railtap", (x, TOP), net=key)
        self.spines.append((x, TOP, HDR, key, bid))
        self.wire((x, TOP), (x, HDR))

    def gnd_bottom(self, x, y_from):
        self.wire((x, y_from), (x, GND_Y))
        if self.labels_mode:
            self.add("gnd", (x, GND_Y), text="GND", dir="down")
        else:
            self.add("railtap", (x, GND_Y), net="GND")


def _draw_block(cv: _Canvas, b, x, spec):
    """Draw one block with its left edge at x. Returns the block width."""
    t, i = b["type"], b["id"]
    key = rail_key(b)
    y1, y2, y3 = HDR, HDR - SLOT, HDR - 2 * SLOT
    if t == "ledcol":
        c = x + 1.0
        cv.rail_top(c, key, i)
        y = y1
        if b.get("sw_name"):
            cv.part("SW", b["sw_name"], (c, y), (c, y - SLOT))
            y -= SLOT
        cv.part("R", b["r"], (c, y), (c, y - SLOT))
        y -= SLOT
        cv.part("LED", b["led"], (c, y), (c, y - SLOT))
        y -= SLOT
        cv.gnd_bottom(c, y)
        return COLW
    if t == "rcol":
        c = x + 1.0
        cv.rail_top(c, key, i)
        cv.part("R", b["r1"], (c, y1), (c, y2))
        cv.part("R", b["r2"], (c, y2 + 0.0), (c, y3))
        cv.gnd_bottom(c, y3)
        return COLW
    if t == "div":
        c = x + 1.0
        cv.rail_top(c, key, i)
        cv.part("R", b["ra"], (c, y1), (c, y2))
        cv.part("R", b["rb"], (c, y2), (c, y3))
        cv.gnd_bottom(c, y3)
        cv.add("dot", (c, y2))
        cv.anchor[i + ":g"] = (c, y2)
        return COLW
    if t in ("npn_sw", "npn_div"):
        xb = x + 1.0           # drive column
        xc = x + 7.4           # collector column
        cv.rail_top(xb, key, i)
        if t == "npn_sw":
            cv.part("SW", b["sw_name"], (xb, y1), (xb, y2))
            cv.wire((xb, y2), (xb, y2 - 0.6))
            ya = y2 - 0.6
        else:
            cv.part("R", b["ra"], (xb, y1), (xb, y2))
            cv.part("R", b["rb2"], (xb, y2), (xb, y3))
            cv.gnd_bottom(xb, y3)
            cv.add("dot", (xb, y2))
            ya = y2
        # base: Rb horizontal into the transistor base
        yq = y3 - 0.9          # base height
        xbase = xc - 0.752
        if t == "npn_sw":
            cv.wire((xb, ya), (xb, yq))
            cv.part("R", b["rb"], (xb, yq), (xb + 3.0, yq), side="top")
        else:
            cv.wire((xb, ya), (xb + 1.9, ya))
            cv.wire((xb + 1.9, ya), (xb + 1.9, yq))
            cv.part("R", b["rb"], (xb + 1.9, yq), (xb + 4.9, yq), side="top")
        x_after = xb + (3.0 if t == "npn_sw" else 4.9)
        cv.wire((x_after, yq), (xbase, yq))
        cv.rail_top(xc, key, i)
        cv.part("R", b["rc"], (xc, y1), (xc, y2))
        cv.part("LED", b["led"], (xc, y2), (xc, y3))
        cv.wire((xc, y3), (xc, yq + 0.697))
        cv.add("npn", (xbase, yq), name=b["q"])
        cv.gnd_bottom(xc, yq - 0.697)
        return 9.8
    if t == "reg":
        xi = x + 1.0
        yr = HDR - 1.6
        cv.rail_top(xi, "VIN", i)
        cv.wire((xi, HDR), (xi, yr))
        cv.wire((xi, yr), (xi + 0.8, yr))
        cv.add("ic", (xi + 0.8, yr), name=b["u"], ic="reg")
        xo = xi + 0.8 + 3.5
        cv.wire((xo, yr), (xo + 0.8, yr))
        if cv.labels_mode:
            cv.wire((xo + 0.8, yr), (xo + 0.8, TOP))
            cv.add("netflag", (xo + 0.8, TOP), text="+5V", dir="up")
        else:
            cv.wire((xo + 0.8, yr), (xo + 0.8, TOP))
            cv.add("railtap", (xo + 0.8, TOP), net="5V")
        cv.spines.append((xo + 0.8, TOP, HDR, "5V", i))
        xg = xi + 0.8 + 1.75
        cv.gnd_bottom(xg, yr - 1.25)
        cv.reg_x = (xi, xo + 0.8)
        return 7.4
    if t in ("opamp_inv", "opamp_non"):
        # input arrives at (x + 0.4, y_in); op-amp output at xo
        xo = x + 7.4
        yo = HDR - 4.6
        in1 = (xo - 2.165, yo + 0.625)   # inverting input (top)
        in2 = (xo - 2.165, yo - 0.625)   # non-inverting input (bottom)
        xm = in1[0] - 0.6
        cv.add("opamp", (xo, yo), name=b["u"])
        cv.add("rail", (xo - 1.443, yo + 0.84), text=f"+{C.OPAMP_RAIL:g}V", dir="up")
        cv.add("rail", (xo - 1.443, yo - 0.84), text=f"-{C.OPAMP_RAIL:g}V", dir="down")
        cv.wire(in1, (xm, in1[1]))
        yf = yo + 3.2
        cv.wire((xm, in1[1]), (xm, yf))
        cv.part("R", b["r_f"], (xm, yf), (xm + 3.0, yf), side="top")
        cv.wire((xm + 3.0, yf), (xo + 0.8, yf))
        cv.wire((xo + 0.8, yf), (xo + 0.8, yo))
        cv.wire((xo, yo), (xo + 0.8, yo))
        cv.add("dot", (xo + 0.8, yo))
        cv.add("dot", (xm, in1[1]))
        cv.wire((xo + 0.8, yo), (xo + 1.6, yo))
        cv.add("tag", (xo + 1.6, yo), text="OUT", dir="right")
        cv.wire((xo + 0.8, yo), (xo + 0.8, yo - 0.9))
        cv.part("R", b["rl"], (xo + 0.8, yo - 0.9), (xo + 0.8, yo - 3.9))
        cv.gnd_bottom(xo + 0.8, yo - 3.9)
        if t == "opamp_inv":
            # R_in horizontal from the signal entry to the inverting-input node; + input to ground
            cv.part("R", b["r_in"], (xm - 3.4, in1[1]), (xm, in1[1]), side="top")
            cv.anchor[i + ":in"] = (xm - 3.4, in1[1])
            cv.wire(in2, (in2[0] - 0.4, in2[1]))
            cv.add("ground", (in2[0] - 0.4, in2[1]))
        else:
            # gain resistor from the inverting-input node down to ground; signal into + input
            cv.wire((xm, in1[1]), (xm - 1.2, in1[1]))
            cv.part("R", b["r_in"], (xm - 1.2, in1[1]), (xm - 1.2, in1[1] - 3.0), side="left")
            cv.add("ground", (xm - 1.2, in1[1] - 3.0))
            cv.wire(in2, (in2[0] - 0.3, in2[1]))
            cv.wire((in2[0] - 0.3, in2[1]), (in2[0] - 0.3, yo - 3.9))
            cv.wire((in2[0] - 0.3, yo - 3.9), (xm - 3.4, yo - 3.9))
            cv.anchor[i + ":in"] = (xm - 3.4, yo - 3.9)
        return 11.2
    if t == "mcu":
        yp = HDR - 4.0
        cv.add("ic", (x + 1.4, yp), name="ESP32", ic="mcu")
        cv.anchor[i + ":in"] = (x + 1.4, yp)
        return 6.0
    raise ValueError(t)


def module_prims(spec, layout, style):
    """Coordinates for every wire, part, label and dot; also records crossings and signal routes."""
    cv = _Canvas(spec, style)
    blocks = {b["id"]: b for b in spec["blocks"]}
    order = column_order(spec, layout)
    # battery column
    yb = GND_Y + 2.0
    cv.add("battery", (0, yb), (0, yb + 3.0), name=spec["battery"]["name"],
           text=f"{spec['battery']['volts']:g} V", label_side="left")
    if cv.labels_mode:
        cv.wire((0, yb + 3.0), (0, TOP))
        cv.add("netflag", (0, TOP), text=cv.rail_text["VIN"], dir="up")
        cv.wire((0, yb), (0, GND_Y))
        cv.add("gnd", (0, GND_Y), text="GND", dir="down")
    else:
        cv.wire((0, yb + 3.0), (0, TOP))
        cv.wire((0, yb), (0, GND_Y))
        cv.add("ground", (0, GND_Y))
    xs = {}
    x = 2.0
    for bid in order:
        xs[bid] = x
        x += _draw_block(cv, blocks[bid], x, spec) + 0.6
    x_end = x
    # continuous rails: one wire per rail segment, joining the taps
    if not cv.labels_mode:
        taps = {"VIN": [0.0], "5V": [], "GND": [0.0]}
        for p in cv.prims:
            if p["kind"] == "railtap":
                taps[p["net"]].append(p["p1"][0])
        for net, y in (("VIN", TOP), ("5V", TOP), ("GND", GND_Y)):
            if len(taps[net]) >= 2:
                lo, hi = min(taps[net]), max(taps[net])
                cv.wire((lo, y), (hi, y))
                for xt in taps[net]:
                    if lo < xt < hi:
                        cv.add("dot", (xt, y))
    # signals: divider node -> target input, through the header band when other columns are between
    band_i = 0
    crossings = []
    for b in spec["blocks"]:
        if b["type"] != "div":
            continue
        tgt = b["target"]
        g = cv.anchor[b["id"] + ":g"]
        dst = cv.anchor[tgt + ":in"]
        between = order.index(tgt) - order.index(b["id"]) > 1
        xr = g[0] + 1.6
        if not between:
            cv.wire(g, (xr, g[1]))
            cv.wire((xr, g[1]), (xr, dst[1]))
            cv.wire((xr, dst[1]), dst)
            continue
        yb_ = BANDS[band_i % len(BANDS)]
        band_i += 1
        xl = dst[0] - 0.6
        cv.wire(g, (xr, g[1]))
        cv.wire((xr, g[1]), (xr, yb_))
        cv.wire((xr, yb_), (xl, yb_))
        cv.wire((xl, yb_), (xl, dst[1]))
        cv.wire((xl, dst[1]), dst)
        net = b["id"] + ":g"
        cv.signals.append((net, yb_, xr, xl, b["id"], tgt))
        for (sx, st, sb, skey, sbid) in cv.spines:
            if xr < sx < xl and sb <= yb_ <= st:
                cid = f"{b['id']}x{sbid}@{skey}"
                crossings.append({"id": cid, "pt": (sx, yb_), "signal_net": net, "other_net": skey})
    # vertical signal legs can cross other signals' band wires
    for (net1, y1_, xa1, xb1, s1, t1) in cv.signals:
        for (net2, y2_, xa2, xb2, s2, t2) in cv.signals:
            if net1 == net2:
                continue
            for xv in (xa2, xb2):
                lo, hi = sorted((y2_, cv.anchor[s2 + ":g"][1] if xv == xa2 else cv.anchor[t2 + ":in"][1]))
                if xa1 < xv < xb1 and lo < y1_ < hi:
                    crossings.append({"id": f"{s1}x{s2}@sig", "pt": (xv, y1_), "signal_net": net1,
                                      "other_net": net2})
    for d in spec.get("dots", []):
        for c in crossings:
            if c["id"] == d["id"]:
                cv.add("dot", c["pt"])
    tps = []
    for tp in spec.get("testpoints", []):
        if "name" not in tp:
            continue
        pt = _tp_point(tp, cv, crossings, xs)
        if pt is not None:
            cv.add("tp", pt, text=tp["name"], dir=tp.get("side", "right"))
            tps.append({**tp, "pt": pt})
    prims = cv.prims
    if layout.get("mirror"):
        flip = {"left": "right", "right": "left"}
        for p in prims:
            p["p1"] = (-p["p1"][0], p["p1"][1])
            p["p2"] = (-p["p2"][0], p["p2"][1])
            p["mirrored"] = True
            if p.get("label_side") in flip:
                p["label_side"] = flip[p["label_side"]]
            if p.get("dir") in flip:
                p["dir"] = flip[p["dir"]]
        for c in crossings:
            c["pt"] = (-c["pt"][0], c["pt"][1])
    prims = [p for p in prims if p["kind"] != "railtap"]
    return prims, {"crossings": crossings, "order": order, "testpoints": tps}


# ------------------------------------------------------------------------------------------- test points
def _tp_point(tp, cv, crossings, xs):
    """Resolve a test point description to a drawing coordinate on a wire."""
    where = tp["where"]
    if where["on"] == "signal":
        for (net, y, xa, xb, s, t) in cv.signals:
            if net == where["net"]:
                f = where.get("frac", 0.5)
                # stay away from crossings: snap to the middle of a crossing-free stretch
                xs_c = sorted([xa] + [c["pt"][0] for c in crossings if c["signal_net"] == net] + [xb])
                gaps = [(xs_c[k + 1] - xs_c[k], k) for k in range(len(xs_c) - 1)]
                gaps.sort(key=lambda g: (-g[0], g[1]))
                k = gaps[0][1] if f >= 0.5 else min(gaps, key=lambda g: g[1])[1]
                return ((xs_c[k] + xs_c[k + 1]) / 2, y)
        return None
    if where["on"] == "spine":
        for (sx, st, sb, key, bid) in cv.spines:
            if bid == where["block"] and key == where["net"]:
                return (sx, st - 0.35 if where.get("above", True) else sb + 0.35)
        return None
    if where["on"] == "anchor":
        a = cv.anchor.get(where["anchor"])
        return a
    return None


def choose_testpoints(spec, rng):
    """For circuits with a signal routed across other columns: TP1 on the signal wire, TP2 either on a
    column spine the signal crosses without a dot (not connected) or at the signal's own divider node
    (connected). The P4 answer comes from the netlist; validation re-derives it from the drawing."""
    lay = {"mirror": False}
    tmp = dict(spec)
    tmp["testpoints"] = []
    _prims, info = module_prims(tmp, lay, {})
    crossings = [c for c in info["crossings"] if not c["id"].endswith("@sig")]
    if not crossings:
        return []
    c = rng.choice(crossings)
    tp1 = {"name": "TP1", "where": {"on": "signal", "net": c["signal_net"], "frac": 0.5}, "side": "up"}
    if rng.random() < 0.5:
        bid, key = c["id"].split("x", 1)[1].split("@")
        tp2 = {"name": "TP2", "where": {"on": "spine", "block": bid, "net": key, "above": True}, "side": "right"}
    else:
        tp2 = {"name": "TP2", "where": {"on": "anchor", "anchor": c["signal_net"]}, "side": "left"}
    return [tp1, tp2, {"crossing": c["id"]}]


def tp_nodes(spec):
    """Netlist nodes of TP1 / TP2 (primary derivation of P4)."""
    _n, N = _node_plan(spec)
    out = {}
    for tp in spec.get("testpoints", []):
        if "name" not in tp:
            continue
        w = tp["where"]
        if w["on"] == "signal" or w["on"] == "anchor":
            out[tp["name"]] = N(w.get("net") or w["anchor"])
        elif w["on"] == "spine":
            out[tp["name"]] = N(w["net"])
    return out


def tp_connected_geometric(prims, tps):
    """Independent derivation of P4 from the drawing alone: wires join at shared end points, at an end
    point lying on another wire (a T-junction) and at dots; two wires that merely cross do NOT join.
    Returns True if TP1 and TP2 lie on the same wire network."""
    segs = [(p["p1"], p["p2"]) for p in prims if p["kind"] == "wire"]
    dots = [p["p1"] for p in prims if p["kind"] == "dot"]
    parent = list(range(len(segs)))

    def f(a):
        while parent[a] != a:
            parent[a] = parent[parent[a]]
            a = parent[a]
        return a

    def on_seg(pt, s, interior=False):
        (x1, y1), (x2, y2) = s
        px, py = pt
        eps = 1e-6
        if abs(x1 - x2) < eps:
            if abs(px - x1) > eps:
                return False
            lo, hi = sorted((y1, y2))
            return (lo + eps < py < hi - eps) if interior else (lo - eps <= py <= hi + eps)
        if abs(y1 - y2) < eps:
            if abs(py - y1) > eps:
                return False
            lo, hi = sorted((x1, x2))
            return (lo + eps < px < hi - eps) if interior else (lo - eps <= px <= hi + eps)
        return False

    def same(p, q):
        return abs(p[0] - q[0]) < 1e-6 and abs(p[1] - q[1]) < 1e-6

    for i, a in enumerate(segs):
        for j in range(i + 1, len(segs)):
            b = segs[j]
            join = any(same(p, q) for p in a for q in b)
            join = join or any(on_seg(p, b) for p in a) or any(on_seg(q, a) for q in b)
            if not join:
                # crossing interiors join only at a dot
                for d in dots:
                    if on_seg(d, a) and on_seg(d, b):
                        join = True
                        break
            if join:
                parent[f(i)] = f(j)
    pts = {t["name"]: t["pt"] for t in tps if "name" in t}
    if "TP1" not in pts or "TP2" not in pts:
        return None

    def comp(pt):
        hits = {f(i) for i, s in enumerate(segs) if on_seg(pt, s)}
        return hits

    return bool(comp(pts["TP1"]) & comp(pts["TP2"]))


def add_dot_mutation(spec):
    """Minimal pair for P4: put a junction dot on the crossing TP1 / TP2 sit on (connects the nets)."""
    cross = next((t["crossing"] for t in spec.get("testpoints", []) if "crossing" in t), None)
    if cross is None:
        return None
    s2 = copy.deepcopy(spec)
    lay = {"mirror": False}
    _p, info = module_prims(s2, lay, {})
    c = next((c for c in info["crossings"] if c["id"] == cross), None)
    if c is None:
        return None
    s2["dots"] = s2.get("dots", []) + [{"id": c["id"], "signal_net": c["signal_net"], "other_net": c["other_net"]}]
    return s2, {"type": "add_dot", "target": cross}
