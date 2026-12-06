"""Alternative drawings of the SAME circuit (layout-invariance twins) and visual style knobs.

A layout only changes how the circuit is drawn, never what it is:
  * order of children inside a series string (series parts commute)
  * order of branches inside a parallel group
  * swapping the two halves of a bridge
  * mirroring the whole drawing (battery on the right)
  * spacing / element length
Answers are recomputed from each layout's own netlist and must be identical; the factory
asserts this, which is a solver-level proof that the twins really are the same circuit.
"""
from __future__ import annotations

import copy
import json
import random


def permute_tree(tree, rng: random.Random, series=True, parallel=True):
    t = copy.deepcopy(tree)

    def walk(node):
        if node["t"] in ("L", "X"):
            return
        for ch in node["c"]:
            walk(ch)
        if node["t"] == "S" and series:
            rng.shuffle(node["c"])
        elif node["t"] == "P" and parallel:
            rng.shuffle(node["c"])
        elif node["t"] == "B" and rng.random() < 0.5:
            a, b, c, d, e = node["c"]
            node["c"] = [b, a, d, c, e]

    walk(t)
    return t


def base_layout() -> dict:
    return {"variant": 0, "mirror": False, "perm_seed": None, "spacing": 1.0}


def twin_layouts(tree, seed_str: str, count: int = 2) -> list[dict]:
    """Return `count` layouts that differ from the base drawing (deterministic)."""
    out = []
    seen = {(json.dumps(tree, sort_keys=True), False)}
    recipes = [
        {"mirror": True, "series": False, "parallel": True, "spacing": 1.0},
        {"mirror": False, "series": True, "parallel": True, "spacing": 1.25},
        {"mirror": True, "series": True, "parallel": True, "spacing": 1.15},
    ]
    for v, r in enumerate(recipes, start=1):
        if len(out) >= count:
            break
        for k in range(12):
            perm_seed = f"{seed_str}-v{v}-{k}"
            t = permute_tree(tree, random.Random(perm_seed), r["series"], r["parallel"])
            key = (json.dumps(t, sort_keys=True), r["mirror"])
            if key not in seen:
                seen.add(key)
                out.append({"variant": v, "mirror": r["mirror"], "perm_seed": perm_seed,
                            "series": r["series"], "parallel": r["parallel"], "spacing": r["spacing"]})
                break
    return out


def apply_layout(tree, layout: dict):
    if not layout.get("perm_seed"):
        return copy.deepcopy(tree)
    return permute_tree(tree, random.Random(layout["perm_seed"]), layout.get("series", True),
                        layout.get("parallel", True))


FONTS = ["DejaVu Sans", "DejaVu Serif", "DejaVu Sans Mono"]


NETLABEL_P = 0.45  # share of L3/L4 circuits drawn with net labels instead of some wires


STYLE_KINDS = ("clean", "kicad", "sketch", "scan")
_FORCE_R = {"sketch": 0.05, "scan": 0.2, "kicad": 0.3, "clean": 0.6}


def pick_style(rng: random.Random, tier: str, force: str | None = None) -> dict:
    """Visual style for a circuit (kept constant across its layout twins). `force` pins the style kind
    (used to guarantee that every tier appears in every style)."""
    r = rng.random()
    if force is not None:
        r = _FORCE_R[force]
    kicad = 0.27 <= r < 0.47
    style = {
        "lw": 1.0 if kicad else rng.choice([1.5, 2.0, 2.5]),
        "font": "DejaVu Sans" if kicad else rng.choice(FONTS),
        "fontsize": 11 if kicad else rng.choice([12, 13, 14]),
        "sketch": r < 0.15,                 # hand-drawn look (matplotlib path sketch)
        "scan": 0.15 <= r < 0.27,           # photocopy look: slight blur + grain
        "kicad": kicad,                     # EDA look: thin coloured lines, small sans font, R1/SW1/BT1 + value
        "elem_len": rng.choice([3.0, 3.0, 3.5]),
    }
    nl = tier in ("L3", "L4") and rng.random() < NETLABEL_P
    style["netlabels"] = nl
    style["net_split"] = nl and rng.random() < 0.6  # also break the drawing into two rows joined by N1
    return style


def module_twin_layouts(spec, seed_str: str, count: int = 2) -> list[dict]:
    """Twins of block-built circuits: mirrored drawing, and a different column order."""
    from .modules import column_order
    out = [{"variant": 1, "mirror": True, "perm_seed": None, "spacing": 1.0}]
    base = column_order(spec, {"perm_seed": None})
    for k in range(12):
        ps = f"{seed_str}-m2-{k}"
        if column_order(spec, {"perm_seed": ps}) != base:
            out.append({"variant": 2, "mirror": False, "perm_seed": ps, "spacing": 1.0})
            break
    return out[:count]


def style_name(style: dict) -> str:
    for k in ("kicad", "sketch", "scan"):
        if style.get(k):
            return k
    return "clean"
