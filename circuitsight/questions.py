"""Question templates. A question is identified by a *key* (skill + target); its reference
answer is a pure function of (spec, netlist, solver result), so the same key can be
re-answered on layout twins and minimal-pair variants."""
from __future__ import annotations

from collections import defaultdict

from . import config as C
from . import design as D

SKILLS = {
    "P1": ("component_count", "perception"),
    "P2": ("value_reading", "perception"),
    "P3": ("topology", "perception"),
    "P4": ("connectivity", "perception"),
    "R1": ("equivalent_resistance", "reasoning"),
    "R2": ("current_voltage", "reasoning"),
    "R3": ("led_logic_state", "reasoning"),
    "R4": ("fault_reversed_led", "reasoning"),
    "R5": ("output_voltage", "reasoning"),
    "R6": ("active_led_state", "reasoning"),
    "D1": ("led_missing_resistor", "design"),
    "D2": ("led_overcurrent", "design"),
    "D3": ("resistor_overpower", "design"),
    "D4": ("source_short", "design"),
    "D5": ("gpio_overvoltage", "design"),
}
D_SKILLS = ("D1", "D2", "D3", "D4", "D5")
YN_SKILLS = ("P4", "R6", "D4", "D5")

FMT_INT = "Answer with only an integer."
FMT_OHMS = "Answer with only a number in ohms (for example 4700), no units."
FMT_MA = "Answer with only a number in milliamperes (mA), no units."
FMT_V = "Answer with only a number in volts, no units."
FMT_ENUM = "Answer with exactly one word: series, parallel, or neither."
FMT_SET = "Answer with only the labels separated by commas (for example: D1, D3), or NONE if there are none."
FMT_RSET = "Answer with only the resistor labels separated by commas (for example: R1, R4), or NONE if there are none."
FMT_YN = "Answer with exactly one word: YES or NO."


# ------------------------------------------------------------------ helpers
def comps_of(spec, kind, include_stub=True):
    return [n for n, c in spec["components"].items()
            if c["kind"] == kind and (include_stub or not c.get("stub"))]


def has_led_or_diode(spec):
    return any(c["kind"] in ("LED", "DIODE") for c in spec["components"].values())


def led_lit(sol, name):
    return sol["current"][name] > C.LED_ON_THRESHOLD


def lit_set(spec, sol):
    return sorted((n for n in comps_of(spec, "LED") if led_lit(sol, n)), key=_lab)


def _lab(s):
    return (s[0], int(s[1:]))


# ------------------------------------------------------------------ topology (P3)
def relation_graph(net, a, b):
    """Series / parallel / neither from the wiring graph (the definition an engineer applies)."""
    elems = [dict(e) for e in net]
    changed = True
    while changed:  # prune dangling parts (e.g. a distractor stub): they carry no current
        changed = False
        deg = defaultdict(int)
        for e in elems:
            deg[e["n1"]] += 1
            deg[e["n2"]] += 1
        keep = [e for e in elems if deg[e["n1"]] > 1 and deg[e["n2"]] > 1]
        if len(keep) != len(elems):
            elems, changed = keep, True
    by = {e["name"]: e for e in elems}
    if a not in by or b not in by:
        return "neither"
    ea, eb = by[a], by[b]
    if {ea["n1"], ea["n2"]} == {eb["n1"], eb["n2"]}:
        return "parallel"
    deg = defaultdict(list)
    for e in elems:
        deg[e["n1"]].append(e["name"])
        deg[e["n2"]].append(e["name"])
    parent = {e["name"]: e["name"] for e in elems}

    def find(x):
        while parent[x] != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for node, names in deg.items():
        if len(names) == 2:  # a node joining exactly two parts -> those parts carry the same current
            parent[find(names[0])] = find(names[1])
    return "series" if find(a) == find(b) else "neither"


def relation_tree(tree, a, b):
    """Same relation, derived independently from the structure tree."""
    found = {"rel": "neither"}

    def walk(node):
        if node["t"] in ("L", "X"):
            return
        leaves = [c["n"] for c in node["c"] if c["t"] == "L"]
        if a in leaves and b in leaves:
            found["rel"] = {"S": "series", "P": "parallel"}.get(node["t"], "neither")
        for c in node["c"]:
            walk(c)

    walk(tree)
    return found["rel"]


# ------------------------------------------------------------------ answers
def answer_for(key, spec, net, sol, method="primary"):
    """Reference answer. `method='independent'` uses the second, separately written derivation of the
    design rules (see design.py); for P/R skills both methods are the same function of the solution."""
    s = key["skill"]
    if s in D_SKILLS:
        return design_answer(s, spec, net, sol, method)
    if s == "P1":
        k = key["kind"]
        if k == "SW_CLOSED":
            return sum(1 for n in comps_of(spec, "SW") if spec["components"][n]["closed"])
        return len(comps_of(spec, k))
    if s == "P2":
        return int(spec["components"][key["target"]]["value"])
    if s == "P3":
        return relation_graph(net, key["a"], key["b"])
    if s == "P4":
        return D.tp_connected(spec, method)
    if s == "R5":
        v = D.node_voltage(spec, sol, key["node"], method)
        return 0.0 if abs(v) < 1e-9 else v
    if s == "R6":
        return "YES" if D.led_current_a(net, sol, key["target"], method) > C.LED_ON_THRESHOLD else "NO"
    if s == "R1":
        return spec["battery"]["volts"] / sol["supply_current"]
    if s == "R2":
        n = key["target"]
        i = abs(sol["current"][n])
        if i < C.I_SNAP:  # leakage-only current: the ideal circuit carries none
            return 0.0
        if key["quantity"] == "current":
            return i * 1000.0
        return abs(sol["drop"][n])
    if s == "R3":
        return lit_set(spec, sol)
    if s == "R4":
        return sorted((n for n in comps_of(spec, "LED") if spec["components"][n].get("rev")), key=_lab)
    raise ValueError(s)


def design_answer(s, spec, net, sol, method="primary"):
    indep = method == "independent"
    if s == "D1":
        return D.unprotected_leds_tree(spec) if indep else D.unprotected_leds_graph(net)
    if s == "D2":
        return D.leds_over_current_indep(net, sol) if indep else D.leds_over_current(spec, sol)
    if s == "D3":
        return D.resistors_over_power_indep(net, sol) if indep else D.resistors_over_power(spec, sol)
    if s == "D4":
        short = D.source_shorted_tree(spec) if indep else D.source_shorted_graph(net)
        return "YES" if short else "NO"
    if s == "D5":
        return "YES" if D.node_voltage(spec, sol, "GPIO", method) > C.GPIO_MAX_V else "NO"
    raise ValueError(s)


def is_no_fault(answer):
    return answer == [] or answer == "NO"


def answer_meta(key):
    s = key["skill"]
    if s in YN_SKILLS:
        return {"answer_type": "enum", "unit": None, "tolerance": None, "choices": ["YES", "NO"]}
    if s == "R5":
        return {"answer_type": "float", "unit": "V", "tolerance": {"rel": C.TOL_IV, "abs": C.ABS_FLOOR_V}}
    if s == "P1":
        return {"answer_type": "int", "unit": None, "tolerance": {"rel": 0.0, "abs": 0.0}}
    if s == "P2":
        return {"answer_type": "float", "unit": "ohm", "tolerance": {"rel": 0.0, "abs": 1e-6}}
    if s == "P3":
        return {"answer_type": "enum", "unit": None, "tolerance": None,
                "choices": ["series", "parallel", "neither"]}
    if s == "R1":
        return {"answer_type": "float", "unit": "ohm", "tolerance": {"rel": C.TOL_REQ, "abs": 0.0}}
    if s == "R2":
        if key["quantity"] == "current":
            return {"answer_type": "float", "unit": "mA", "tolerance": {"rel": C.TOL_IV, "abs": C.ABS_FLOOR_MA}}
        return {"answer_type": "float", "unit": "V", "tolerance": {"rel": C.TOL_IV, "abs": C.ABS_FLOOR_V}}
    return {"answer_type": "labelset", "unit": None, "tolerance": None}


def short_question(key):
    """One plain-English line for people browsing the benchmark (web app cards). The model never sees it:
    it always gets the full question_text, with every assumption and the answer format."""
    s = key["skill"]
    if s == "P1":
        return {"R": "How many resistors are drawn?", "LED": "How many LEDs are there?",
                "SW": "How many switches are there?", "SW_CLOSED": "How many switches are closed?"}[key["kind"]]
    if s == "P2":
        return f"What is the value of {key['target']}?"
    if s == "P3":
        return f"Are {key['a']} and {key['b']} in series or in parallel?"
    if s == "P4":
        return "Are test points TP1 and TP2 connected?"
    if s == "R5":
        return {"OUT": "What is the voltage at OUT?", "GPIO": "What voltage reaches the ESP32 pin?",
                "+5V": "What voltage is on the +5V rail?"}[key["node"]]
    if s == "R6":
        return f"Is LED {key['target']} on?"
    if s == "D5":
        return "Does the ESP32 pin exceed 3.3 V?"
    if s == "R1":
        return "What total resistance does the battery see?"
    if s == "R2":
        if key["quantity"] == "current":
            return f"How much current flows through {key['target']}?"
        return f"What voltage is across {key['target']}?"
    if s == "R3":
        return "Which LEDs are lit?"
    if s == "R4":
        return "Which LEDs are wired backwards?"
    if s == "D1":
        return "Which LEDs have no current-limiting resistor of their own?"
    if s == "D2":
        return f"Which LEDs carry more than {C.LED_MAX_MA:g} mA?"
    if s == "D3":
        return f"Which resistors dissipate more than {C.R_MAX_W:g} W?"
    if s == "D4":
        return "Is the battery short-circuited?"
    raise ValueError(s)


def question_text(key, spec):
    s = key["skill"]
    if s == "P1":
        what = {"R": "resistors are drawn in this schematic? Count every resistor symbol, including any "
                     "that is not connected at both ends.",
                "LED": "LEDs (light-emitting diodes) are in this schematic?",
                "SW": "switches are in this schematic?",
                "SW_CLOSED": "switches in this schematic are drawn in the closed position?"}[key["kind"]]
        return f"How many {what} {FMT_INT}"
    if s == "P2":
        return f"What is the resistance of {key['target']}, in ohms? {FMT_OHMS}"
    if s == "P3":
        return (f"Look at how {key['a']} and {key['b']} are wired, regardless of switch positions. "
                f"Are they connected in series, in parallel, or neither? {FMT_ENUM}")
    if s == "P4":
        return ("Look at test points TP1 and TP2. Are they electrically connected by wires alone, that is, on "
                "the same net? Wires that cross without a junction dot are NOT connected; a dot marks a "
                f"connection. {FMT_YN}")
    if s == "R5":
        where = {"OUT": "the node labelled OUT", "GPIO": "the ESP32 GPIO pin", "+5V": "the +5V rail"}[key["node"]]
        return (f"With the switches exactly as drawn, what is the voltage at {where}, measured from GND, in volts? "
                f"It may be negative. {C.ACTIVE_ASSUMPTIONS_TEXT} {FMT_V}")
    if s == "R6":
        return (f"With the switches exactly as drawn, is LED {key['target']} lit? {C.ACTIVE_ASSUMPTIONS_TEXT} "
                f"{FMT_YN}")
    if s == "D5":
        return ("Design review: the ESP32 GPIO pin tolerates at most 3.3 V. With the switches exactly as drawn, "
                f"does the voltage at that pin exceed 3.3 V? {C.ACTIVE_ASSUMPTIONS_TEXT} {FMT_YN}")
    if s == "R1":
        return ("What is the total equivalent resistance seen by the battery, in ohms, with the switches "
                "exactly as drawn? Treat a closed switch as a wire and an open switch as a break. "
                f"{FMT_OHMS}")
    if s == "R2":
        n = key["target"]
        tail = C.ASSUMPTIONS_TEXT if has_led_or_diode(spec) else (
            "Assume ideal wires; a closed switch is a wire and an open switch is a break.")
        if key["quantity"] == "current":
            return (f"With the switches exactly as drawn, what is the magnitude of the current through {n}, "
                    f"in milliamperes? {tail} {FMT_MA}")
        return (f"With the switches exactly as drawn, what is the magnitude of the voltage across {n}, "
                f"in volts? {tail} {FMT_V}")
    if s == "R3":
        return (f"With the switches exactly as drawn, which LEDs are lit? {C.ASSUMPTIONS_TEXT} "
                f"Plain diodes are not LEDs. {FMT_SET}")
    if s == "R4":
        return ("Which LEDs are connected backwards, that is, with the anode facing the battery's negative "
                "side so the battery can never push forward current through them? Plain diodes are not "
                f"LEDs. {FMT_SET}")
    if s == "D1":
        return ("Design review: every LED needs its own current-limiting resistor, that is, a resistor wired "
                "in series with that LED alone so that it always carries exactly the same current as the LED. "
                "Ignore the switch positions. Which LEDs have no such resistor? Plain diodes are not LEDs. "
                f"{FMT_SET}")
    if s == "D2":
        return (f"Design review: every LED is rated for a maximum forward current of {C.LED_MAX_MA:g} mA. "
                f"With the switches exactly as drawn, which LEDs carry more than {C.LED_MAX_MA:g} mA? "
                f"{C.ASSUMPTIONS_TEXT} Plain diodes are not LEDs. {FMT_SET}")
    if s == "D3":
        tail = C.ASSUMPTIONS_TEXT if has_led_or_diode(spec) else (
            "Assume ideal wires; a closed switch is a wire and an open switch is a break.")
        return (f"Design review: every resistor is rated {C.R_MAX_W:g} W. With the switches exactly as drawn, "
                f"which resistors dissipate more than {C.R_MAX_W:g} W? {tail} {FMT_RSET}")
    if s == "D4":
        return ("Design review: with the switches exactly as drawn, is there a short circuit across the "
                "battery, that is, a path from one battery terminal to the other made only of wires and "
                f"closed switches, with no resistor, LED or diode in it? {FMT_YN}")
    raise ValueError(s)


def display(answer, key):
    s = key["skill"]
    if isinstance(answer, list):
        return ", ".join(answer) if answer else "NONE"
    if s in ("P1", "P2", "P3") + YN_SKILLS:
        return str(answer)
    if s == "R1":
        return f"{answer:.4g}" if answer < 1e5 else f"{answer:.0f}"
    return f"{answer:.4g}"


# ------------------------------------------------------------------ candidate keys
def candidate_keys(spec, net, sol, shorted=False) -> dict[str, list[dict]]:
    """All askable keys per skill for this circuit (unambiguous and well-defined only).
    A circuit whose source is shorted has no finite solution: only perception, D1 and D4 apply."""
    out = {k: [] for k in SKILLS}
    if spec.get("module"):
        return module_candidate_keys(spec, net, sol, out)
    rs = comps_of(spec, "R", include_stub=False)
    all_rs = comps_of(spec, "R")
    leds = comps_of(spec, "LED")
    sws = comps_of(spec, "SW")
    if leds:
        out["D1"].append({"skill": "D1"})
    if sws:
        out["D4"].append({"skill": "D4"})
    if not shorted:
        if leds and not D.d2_ambiguous(spec, sol):
            out["D2"].append({"skill": "D2"})
        if not D.d3_ambiguous(spec, sol):
            out["D3"].append({"skill": "D3"})
    out["P1"].append({"skill": "P1", "kind": "R"})
    if leds:
        out["P1"].append({"skill": "P1", "kind": "LED"})
    if sws:
        out["P1"].append({"skill": "P1", "kind": "SW"})
        out["P1"].append({"skill": "P1", "kind": "SW_CLOSED"})
    for r in all_rs:
        out["P2"].append({"skill": "P2", "target": r})
    for i, a in enumerate(rs):
        for b in rs[i + 1:]:
            rg = relation_graph(net, a, b)
            if rg == relation_tree(spec["tree"], a, b):
                out["P3"].append({"skill": "P3", "a": a, "b": b, "_rel": rg})
    if shorted:
        return out
    if not has_led_or_diode(spec) and sol["supply_current"] > 1e-6:
        out["R1"].append({"skill": "R1"})
    for r in all_rs:
        out["R2"].append({"skill": "R2", "target": r, "quantity": "current"})
        out["R2"].append({"skill": "R2", "target": r, "quantity": "voltage"})
    if leds:
        out["R3"].append({"skill": "R3"})
        out["R4"].append({"skill": "R4"})
    return out


def module_candidate_keys(spec, net, sol, out):
    """Askable questions on block-built circuits (GPIO, NPN, op-amp, regulator, boards)."""
    from .modules import named_nodes
    leds = comps_of(spec, "LED")
    sws = comps_of(spec, "SW")
    rs = comps_of(spec, "R")
    out["P1"].append({"skill": "P1", "kind": "R"})
    if leds:
        out["P1"].append({"skill": "P1", "kind": "LED"})
    if sws:
        out["P1"].append({"skill": "P1", "kind": "SW_CLOSED"})
    for r in rs:
        out["P2"].append({"skill": "P2", "target": r})
    if any("name" in t for t in spec.get("testpoints", [])):
        out["P4"].append({"skill": "P4"})
    nodes = named_nodes(spec)
    for name in sorted(nodes):
        v = D.node_voltage(spec, sol, name)
        if name == "GPIO" and C.D5_AMBIG_V[0] < v < C.D5_AMBIG_V[1]:
            continue
        out["R5"].append({"skill": "R5", "node": name})
    for r in rs:
        if abs(sol["current"][r]) > 1e-5:
            out["R2"].append({"skill": "R2", "target": r, "quantity": "current"})
    driven = D.active_driven_leds(spec)
    for n in leds:
        if n in driven:
            out["R6"].append({"skill": "R6", "target": n})
    if leds:
        out["R3"].append({"skill": "R3"})
        if not D.d2_ambiguous(spec, sol):
            out["D2"].append({"skill": "D2"})
    if not D.d3_ambiguous(spec, sol):
        out["D3"].append({"skill": "D3"})
    if "GPIO" in nodes:
        v = D.node_voltage(spec, sol, "GPIO")
        if not (C.D5_AMBIG_V[0] < v < C.D5_AMBIG_V[1]):
            out["D5"].append({"skill": "D5"})
    return out


def depends_on(key, spec):
    """Labels that must be visible in the image for the question to be answerable."""
    s = key["skill"]
    if s == "P4":
        return ["tp:TP1", "tp:TP2"]
    if s == "P2":
        return [key["target"]]
    if s == "P3":
        return [key["a"], key["b"]]
    if s == "P1":
        kind = "SW" if key["kind"] == "SW_CLOSED" else key["kind"]
        return comps_of(spec, kind)
    return list(spec["components"]) + [spec["battery"]["name"]]


def clean_key(key):
    return {k: v for k, v in key.items() if not k.startswith("_")}
