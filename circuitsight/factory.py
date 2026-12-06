"""Task factory: seed -> circuits -> verified images, questions and reference answers.

    python -m circuitsight generate --n 150 --seed 42 --out tasks

Per circuit:
  1. draw a random spec for the tier; build its netlist
  2. solve with Solver A and Solver B; reject unless they agree (drop rate is reported)
  3. reject ambiguous circuits (LED current near the 1 mA threshold, inconsistent orientation)
  4. render; reject unless every label is visible (evidence check)
  5. ask one perception and one reasoning question (skills balanced across the set)
  6. ~30 %: draw 2 layout twins, re-solve each, assert answers are identical
  7. ~30 %: make a minimal-pair variant (one switch / value / LED flipped) whose answer must change
Reference answers come from Solver B's exact rational arithmetic, so they are identical on every
machine; Solver A's float results are the independent check.
"""
from __future__ import annotations

import argparse
import copy
import hashlib
import json
import os
import random
import shutil
import time
from collections import Counter, defaultdict

from . import config as C
from . import design as D
from . import layouts as LY
from . import modules as M
from . import netlist as NL
from . import questions as Q
from . import solver_mna
from .evidence import all_labels_ok, check_visibility, ocr_available, ocr_check
from .render import render
from .solve import solve_checked

SCHEMA_VERSION = "1.1"

# Circuit schedule (repeats): tree circuits L1-L4 and block-built circuits (active parts, GPIO, boards).
# Gives L3-L5 > 50 % of circuits and one L5 board in every eight.
SCHEDULE = [("L1", "tree"), ("L2", "tree"), ("L3", "tree"), ("L4", "tree"),
            ("L3", "module"), ("L4", "module"), ("L5", "module"), ("L2", "module")]


def r10(x):
    return float(f"{x:.10g}")


def _round_answer(a):
    if isinstance(a, float):
        return r10(a)
    return a


def sha256(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


# ------------------------------------------------------------------ circuit validity
def analyse(spec, net=None):
    """Solve a circuit, or - if a closed-switch path shorts the battery, where no finite solution
    exists - prove the short three ways (wiring graph, structure tree, 1 mOhm solve) instead."""
    net = net if net is not None else NL.to_netlist(spec)
    if not spec.get("module") and D.source_shorted_graph(net):
        try:
            cur = D.short_check_current(net)
        except Exception:  # noqa: BLE001
            cur = None
        return {"ok": True, "shorted": True, "A": None, "B": None, "diffs": [], "spice": None,
                "short_tree": D.source_shorted_tree(spec), "short_current_1mohm": cur}
    res = solve_checked(net)
    res["shorted"] = False
    return res


ALL_OPEN_CAP = 0.07  # at most 7 % of circuits may have every switch open (nothing-happens circuits)
P4_PAIR_RATE = 0.8  # share of "not connected" P4 questions that get a one-dot minimal pair


def all_switches_open(net):
    sw = [e for e in net if e["kind"] == "SW"]
    return bool(sw) and not any(e["closed"] for e in sw)


def circuit_ok(spec, res):
    if res.get("shorted"):
        cur = res["short_current_1mohm"]
        if not res["short_tree"] or cur is None or cur < D.SHORT_CURRENT_A:
            return False, "short_check_failed"
        return True, ""
    if not res["ok"]:
        failed = any("failed" in d for d in res["diffs"])
        return False, "solver_failed" if failed else "solver_disagree"
    sol = res["B"]
    lo, hi = C.LED_AMBIGUOUS_BAND
    for n, c in spec["components"].items():
        if c["kind"] == "LED":
            i = sol["current"][n]
            if lo < i < hi:
                return False, "led_near_threshold"
            # independent electrical check of the 'connected backwards' ground truth
            if c.get("rev") and sol["drop"][n] > 1e-6:
                return False, "orientation_inconsistent"
            if not c.get("rev") and sol["drop"][n] < -1e-6:
                return False, "orientation_inconsistent"
    if sol["supply_current"] > 0.5:
        return False, "unrealistic_current"
    if spec.get("module"):
        return module_ok(spec, res)
    return True, ""


def module_ok(spec, res):
    """Ambiguity guards for active parts: only clearly-off or clearly-saturated transistors, op-amps well
    inside the rails (or clipped), regulators away from the 7 V threshold."""
    sol = res["B"]
    nv = sol["node_v"]
    for e in NL.to_netlist(spec):
        n, k = e["name"], e["kind"]
        st = sol.get("device_state", {}).get(n)
        if k == "NPN":
            ib, ic = sol["device_current"][n]["ib"], sol["device_current"][n]["ic"]
            if st == "sat" and C.NPN_BETA * ib < C.NPN_SAT_MARGIN * ic:
                return False, "npn_near_active"
            if st == "act" and ib > C.I_SNAP:
                return False, "npn_active_region"
            if st == "off" and nv[str(e["n3"])] - nv[str(e["n2"])] > C.NPN_OFF_MAX_VBE:
                return False, "npn_near_threshold"
        if k == "OPAMP" and st == "lin" and abs(nv[str(e["n1"])]) > C.OPAMP_MARGIN * e["value"]:
            return False, "opamp_near_rail"
        if k == "REG":
            vin = nv[str(e["n1"])] - nv[str(e["n3"])]
            if abs(vin - C.REG_MIN_IN) < C.REG_GUARD:
                return False, "regulator_near_threshold"
    return True, ""


def answers_equal(a, b):
    if isinstance(a, float) or isinstance(b, float):
        return abs(a - b) <= 1e-7 * max(1.0, abs(a), abs(b))
    return a == b


def answers_differ(a, b, key):
    if isinstance(a, list) or isinstance(a, str) or isinstance(a, int) and not isinstance(a, bool):
        return a != b
    meta = Q.answer_meta(key)
    tol = meta["tolerance"]
    band = max(tol["abs"], tol["rel"] * abs(a))
    return abs(a - b) > 5 * band and abs(a - b) > 0.05 * max(abs(a), abs(b))


# ------------------------------------------------------------------ counterfactual answers
def counterfactuals(key, spec, net):
    """Answers a model would give if it made a specific mistake (for automatic error tagging)."""
    if key["skill"] not in ("R1", "R2", "R3", "D2", "D3", "D4"):
        return {}
    out = {}

    def alt(spec2, tag):
        try:
            n2 = NL.to_netlist(spec2)
            s2 = None if key["skill"] == "D4" else solver_mna.solve(n2)
            if key["skill"] == "R1" and s2["supply_current"] <= 1e-6:
                return
            out.setdefault(tag, [])
            v = _round_answer(Q.answer_for(key, spec2, n2, s2))
            if v not in out[tag]:
                out[tag].append(v)
        except Exception:  # noqa: BLE001
            pass

    sws = Q.comps_of(spec, "SW")
    if sws:
        for state, tag in ((True, "ignored_switch"), (False, "ignored_switch")):
            s2 = copy.deepcopy(spec)
            for n in sws:
                s2["components"][n]["closed"] = state
            alt(s2, tag)
        for n in sws:
            s2 = copy.deepcopy(spec)
            s2["components"][n]["closed"] = not s2["components"][n]["closed"]
            alt(s2, "ignored_switch")
    leds = [n for n in Q.comps_of(spec, "LED") if spec["components"][n].get("rev")]
    if leds:
        s2 = copy.deepcopy(spec)
        for n in leds:
            s2["components"][n]["rev"] = False
        alt(s2, "missed_orientation")
    if key["skill"] in ("R1", "R2", "D2", "D3"):
        for n in Q.comps_of(spec, "R"):
            for f in (10.0, 0.1):
                s2 = copy.deepcopy(spec)
                s2["components"][n]["value"] = spec["components"][n]["value"] * f
                alt(s2, "misread_value")
        stubs = [n for n in Q.comps_of(spec, "R") if spec["components"][n].get("stub")]
        if stubs and key["skill"] == "R1":
            # treating the dangling stub as if it were in series with the load
            base = Q.answer_for(key, spec, net, solver_mna.solve(net))
            out["used_distractor"] = [r10(base + spec["components"][s]["value"]) for s in stubs]
    return out


# ------------------------------------------------------------------ key selection
ANSWER_SHARE_CAP = 0.4   # no single answer may exceed 40 % of a discrete template (anti-prior leak)
D_SHARE_CAP = 0.55       # design review: neither 'no fault' nor 'fault' may exceed ~60 % of a D template
CAP_MIN_N = 2


class Balancer:
    """Picks skills / sub-types so the final set is balanced, and flattens the answer distribution of
    discrete templates so that guessing the most common answer without the image does not pay off.
    Deterministic."""

    def __init__(self):
        self.c = Counter()
        self.answers = defaultdict(Counter)

    def pick(self, rng, options, prefix=""):
        if not options:
            return None
        lo = min(self.c[prefix + o] for o in options)
        best = [o for o in options if self.c[prefix + o] == lo]
        choice = rng.choice(sorted(best))
        self.c[prefix + choice] += 1
        return choice

    def allowed(self, tmpl, answer):
        cnt = self.answers[tmpl]
        n = sum(cnt.values())
        if tmpl in Q.D_SKILLS or tmpl in ("P4", "R6"):
            # design review (and yes/no templates): keep each answer between ~40 % and ~60 %
            b = "none" if Q.is_no_fault(answer) else "fault"
            return n < CAP_MIN_N or cnt[b] + 1 <= D_SHARE_CAP * (n + 1) + 0.5
        a = json.dumps(answer)
        # one answer of slack so small, evenly balanced templates never lock up
        return n < CAP_MIN_N or cnt[a] + 1 <= ANSWER_SHARE_CAP * (n + 1) + 1

    def record(self, tmpl, answer):
        if tmpl in Q.D_SKILLS or tmpl in ("P4", "R6"):
            self.answers[tmpl]["none" if Q.is_no_fault(answer) else "fault"] += 1
            return
        self.answers[tmpl][json.dumps(answer)] += 1


def _tmpl(key):
    s = key["skill"]
    if s == "P1":
        return f"P1:{key['kind']}"
    return s if s in ("P3", "P4", "R3", "R4", "R6") + Q.D_SKILLS else None


def d_derivations_agree(k, spec, net, res):
    """Ask a design question only if its two independent derivations agree."""
    sol_b, sol_a = res["B"], res["A"]
    return Q.answer_for(k, spec, net, sol_b) == Q.answer_for(k, spec, net, sol_a, method="independent")


def choose_keys(rng, cands, spec, net, res, bal: Balancer, stats=None):
    sol = res["B"]

    def ok(k):
        if k["skill"] in Q.D_SKILLS and not d_derivations_agree(k, spec, net, res):
            if stats is not None:
                stats["d_derivations_disagree"] += 1
            return False
        tp = _tmpl(k)
        return tp is None or bal.allowed(tp, Q.answer_for(k, spec, net, sol))

    cands = {s: [k for k in ks if ok(k)] for s, ks in cands.items()}
    p_skills = [s for s in ("P1", "P2", "P3", "P4") if cands[s]]
    r_skills = [s for s in ("R1", "R2", "R3", "R4", "R5", "R6") if cands[s]]
    d_skills = [s for s in Q.D_SKILLS if cands[s]]
    keys = []
    ps = bal.pick(rng, p_skills, "skill:")
    if ps == "P1":
        kinds = [k["kind"] for k in cands["P1"]]
        kind = bal.pick(rng, kinds, "p1:")
        keys.append(next(k for k in cands["P1"] if k["kind"] == kind))
    elif ps == "P3":
        rels = sorted({k["_rel"] for k in cands["P3"]})
        rel = bal.pick(rng, rels, "p3:")
        keys.append(rng.choice([k for k in cands["P3"] if k["_rel"] == rel]))
    elif ps:
        keys.append(rng.choice(cands[ps]))
    rs = bal.pick(rng, r_skills, "skill:")
    if rs == "R2":
        opts = cands["R2"]
        stubs = [k for k in opts if spec["components"][k["target"]].get("stub")]
        live = [k for k in opts if abs(sol["current"][k["target"]]) > 1e-5]
        pool = stubs if (stubs and rng.random() < 0.3) else (live or opts)
        keys.append(rng.choice(pool))
    elif rs:
        keys.append(rng.choice(cands[rs]))
    ds = bal.pick(rng, d_skills, "skill:")
    if ds:
        keys.append(cands[ds][0])
    for k in keys:
        if _tmpl(k):
            bal.record(_tmpl(k), Q.answer_for(k, spec, net, sol))
    return keys


# ------------------------------------------------------------------ minimal pairs
def mp_candidates(spec, key, rng, net=None):
    s = key["skill"]
    muts = []
    if spec.get("module"):
        if s == "P4":
            return [{"type": "add_dot", "target": "tp_crossing"}]
        for n, c in spec["components"].items():
            if c["kind"] == "SW":
                muts.append({"type": "flip_switch", "target": n})
            elif c["kind"] == "R" and s in ("R2", "R5", "R6", "D2", "D3", "D5"):
                muts.append({"type": "change_value", "target": n})
        rng.shuffle(muts)
        return muts
    if s == "D1":
        # give one unprotected LED its own resistor: the verdict for that LED flips
        return [{"type": "add_resistor", "target": n} for n in D.unprotected_leds_graph(net)]
    for n, c in spec["components"].items():
        if c["kind"] == "SW":
            muts.append({"type": "flip_switch", "target": n})
        elif c["kind"] == "LED" and s in ("R3", "R4", "D2"):
            muts.append({"type": "reverse_led", "target": n})
        elif c["kind"] == "R" and s in ("R1", "R2", "D2", "D3") and not c.get("stub"):
            muts.append({"type": "change_value", "target": n})
    rng.shuffle(muts)
    return muts


def _insert_after(tree, target, new_leaf):
    def walk(node):
        if node["t"] in ("L", "X"):
            return False
        for i, ch in enumerate(node["c"]):
            if ch["t"] == "L" and ch["n"] == target:
                if node["t"] == "S":
                    node["c"].insert(i + 1, new_leaf)
                else:
                    node["c"][i] = {"t": "S", "c": [ch, new_leaf]}
                return True
            if walk(ch):
                return True
        return False

    if tree["t"] == "L" and tree["n"] == target:
        return {"t": "S", "c": [tree, new_leaf]}
    assert walk(tree), target
    return tree


def apply_mutation(spec, mut, rng):
    if mut["type"] == "add_dot":
        from .modules import add_dot_mutation
        r = add_dot_mutation(spec)
        if r is None:
            raise ValueError("no crossing")
        return r
    s2 = copy.deepcopy(spec)
    if mut["type"] == "add_resistor":
        nums = [int(n[1:]) for n, c in s2["components"].items() if c["kind"] == "R"]
        name = f"R{max(nums) + 1}"
        val = rng.choice(NL.e12_values(220, 1000))
        style = next(c["label_style"] for c in s2["components"].values() if c["kind"] == "R")
        s2["components"][name] = {"kind": "R", "value": val, "label": NL.format_ohms(val, style),
                                  "label_style": style}
        s2["components"] = {k: s2["components"][k] for k in sorted(s2["components"], key=D._lab)}
        s2["tree"] = _insert_after(s2["tree"], mut["target"], {"t": "L", "n": name})
        s2["n_components"] += 1
        return s2, {**mut, "new_resistor": name, "value": val}
    c = s2["components"][mut["target"]]
    if mut["type"] == "flip_switch":
        c["closed"] = not c["closed"]
        mut = {**mut, "from": not c["closed"], "to": c["closed"]}
    elif mut["type"] == "reverse_led":
        c["rev"] = not c.get("rev", False)
        mut = {**mut, "to_reversed": c["rev"]}
    else:
        lo, hi = NL.LED_R_RANGE if spec["profile"] in ("led",) else (
            (22, 1000) if spec.get("low_ohm") else ((150, 47000) if spec.get("module") else (100, 47000)))
        old = c["value"]
        choices = [v for v in NL.e12_values(lo, hi) if v > old * 1.8 or v < old / 1.8]
        new = rng.choice(choices)
        c["value"] = new
        c["label"] = NL.format_ohms(new, c["label_style"])
        mut = {**mut, "from": old, "to": new}
    return s2, mut


def make_pair(seed, spec, net, layout, style, png, rk, base_ans, mut, rng):
    """Apply one mutation; keep it only if the circuit stays valid, the question stays askable and
    unambiguous, and the reference answer changes."""
    try:
        spec2, mut_info = apply_mutation(spec, mut, rng)
    except ValueError:
        return None
    net2 = NL.to_netlist(spec2)
    res2 = analyse(spec2, net2)
    ok, _why = circuit_ok(spec2, res2)
    if not ok:
        return None
    if res2["shorted"] and rk["skill"] not in ("D1", "D4"):
        return None
    if rk["skill"] == "R1" and res2["B"]["supply_current"] <= 1e-6:
        return None
    if rk["skill"] in Q.D_SKILLS:
        cands2 = Q.candidate_keys(spec2, net2, res2["B"], shorted=res2["shorted"])
        if not cands2[rk["skill"]] or not d_derivations_agree(rk, spec2, net2, res2):
            return None
    new_ans = _round_answer(Q.answer_for(rk, spec2, net2, res2["B"]))
    if not answers_differ(base_ans, new_ans, rk):
        return None
    png2, meta2 = render(spec2, layout, style)
    if not all_labels_ok(meta2)["visible"] or png2 == png or             not check_visibility(meta2, Q.depends_on(rk, spec2))["visible"]:
        return None
    t2 = make_task(seed, spec2, layout, style, "M1", rk, net2, res2, png2, meta2,
                   {"minimal_pair_group": f"{spec['circuit_id']}-mp", "minimal_pair_role": "variant",
                    "mutation": mut_info})
    return t2, mut_info


# ------------------------------------------------------------------ task assembly
def valid_labels(key, spec):
    prefix = "R" if key["skill"] == "D3" else "D"
    return sorted([n for n in spec["components"] if n.startswith(prefix)], key=lambda s: int(s[1:]))


def solver_evidence(spec, net, res):
    if res.get("shorted"):
        return {"A_vs_B": "not_applicable_source_shorted", "supply_current_A": None, "supply_current_B": None,
                "source_shorted": {"graph": True, "tree": res["short_tree"],
                                   "supply_current_A_closed_switches_1mohm": r10(res["short_current_1mohm"])}}
    ev = {
        "A_vs_B": "agree",
        "supply_current_A": r10(res["A"]["supply_current"]),
        "supply_current_B": r10(res["B"]["supply_current"]),
        "supply_current_B_exact": res["B"]["exact_supply_current"],
        "diode_on": res["B"]["diode_on"],
        "diode_state_method_A": res["A"]["method"],
    }
    if any(c["kind"] == "LED" for c in spec["components"].values()):
        ev["led_current_mA"] = {k: r10(v) for k, v in D.led_currents_ma(spec, res["B"]).items()}
    ev["resistor_power_W"] = {k: r10(v) for k, v in D.resistor_powers(spec, res["B"]).items()}
    if spec.get("module"):
        from .modules import named_nodes
        ev["active_part_states_A"] = res["A"].get("device_state", {})
        ev["active_part_states_B"] = res["B"].get("device_state", {})
        ev["named_node_voltage_V"] = {k: r10(res["B"]["node_v"][str(n)]) for k, n in named_nodes(spec).items()}
    return ev


def make_task(seed, spec, layout, style, variant, key, net, res, png, meta, extra):
    sol = res["B"]
    ans = _round_answer(Q.answer_for(key, spec, net, sol))
    m = Q.answer_meta(key)
    task = {
        "schema_version": SCHEMA_VERSION,
        "task_id": f"{spec['circuit_id']}-{variant}-{key['skill']}",
        "seed": seed,
        "circuit_id": spec["circuit_id"],
        "variant": variant,
        "skill": key["skill"],
        "skill_name": Q.SKILLS[key["skill"]][0],
        "category": Q.SKILLS[key["skill"]][1],
        "tier": spec["tier"],
        "family": spec["family"],
        "question": Q.question_text(key, spec),
        "answer": ans,
        "answer_display": Q.display(ans, key),
        "answer_type": m["answer_type"],
        "unit": m["unit"],
        "tolerance": m["tolerance"],
        "choices": m.get("choices"),
        "valid_labels": valid_labels(key, spec) if m["answer_type"] == "labelset" else None,
        "question_key": Q.clean_key(key),
        "image": "image.png",
        "image_sha256": sha256(png),
        "image_size": [meta["width"], meta["height"]],
        "layout": layout,
        "style": style,
        "twin_group": None,
        "minimal_pair_group": None,
        "minimal_pair_role": None,
        "mutation": None,
        "perception_partner": None,
        "spec": spec,
        "netlist": net,
        "solver_evidence": solver_evidence(spec, net, res),
        "evidence": check_visibility(meta, Q.depends_on(key, spec)),
        "counterfactuals": counterfactuals(key, spec, net),
    }
    task.update(extra)
    return task


def write_task(out_dir, task, png):
    d = os.path.join(out_dir, task["task_id"])
    os.makedirs(d, exist_ok=True)
    with open(os.path.join(d, "image.png"), "wb") as f:
        f.write(png)
    with open(os.path.join(d, "task.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(task, f, indent=1, ensure_ascii=False, sort_keys=True)
        f.write("\n")


def generate(n: int, seed: int, out_dir: str = "tasks", twin_rate=0.2, mp_rate=0.3,
             report_dir: str = "validation", verbose=True) -> dict:
    t0 = time.time()
    if os.path.isdir(out_dir):
        shutil.rmtree(out_dir)
    os.makedirs(out_dir)
    os.makedirs(report_dir, exist_ok=True)
    stats = Counter()
    bal = Balancer()
    tasks = []
    rejections = []
    ocr_rows = []
    do_ocr = ocr_available()
    tier_seen = Counter()
    for idx in range(n):
        cid = f"c{idx:04d}"
        tier, kind = SCHEDULE[idx % len(SCHEDULE)]
        rng = random.Random(f"circuitsight|{seed}|{idx}")
        # the first four circuits of every tier cycle through all four drawing styles
        force = LY.STYLE_KINDS[tier_seen[tier]] if tier_seen[tier] < len(LY.STYLE_KINDS) else None
        chosen = None
        for attempt in range(80):
            if kind == "module":
                spec = M.generate_module_spec(rng, tier, cid)
                if spec is None:
                    stats["reject_module_size"] += 1
                    continue
            else:
                spec = NL.generate_spec(rng, tier, cid)
            net = NL.to_netlist(spec)
            res = analyse(spec, net)
            stats["circuits_attempted"] += 1
            if res["shorted"]:
                stats["shorted_attempted"] += 1
            else:
                stats["solver_pairs_checked"] += 1
                if res["ok"]:
                    stats["solver_agree"] += 1
            ok, why = circuit_ok(spec, res)
            if ok and all_switches_open(net) and stats["circuits_all_open"] + 1 > ALL_OPEN_CAP * n:
                ok, why = False, "all_switches_open_cap"
            if not ok:
                stats["reject_" + why] += 1
                rejections.append({"circuit_id": cid, "attempt": attempt, "reason": why,
                                   "diffs": res["diffs"][:3]})
                continue
            style = LY.pick_style(rng, tier, force)
            if spec.get("module"):
                style["netlabels"] = bool(spec["rails_as_labels"])
                style["net_split"] = False
            layout = LY.base_layout()
            png, meta = render(spec, layout, style)
            vis = all_labels_ok(meta)
            stats["evidence_checked"] += 1
            if not vis["visible"]:
                stats["reject_evidence"] += 1
                rejections.append({"circuit_id": cid, "attempt": attempt, "reason": "evidence",
                                   "diffs": vis["problems"][:3]})
                continue
            stats["evidence_passed"] += 1
            chosen = (spec, net, res, style, layout, png, meta)
            break
        if chosen is None:
            stats["circuit_gave_up"] += 1
            continue
        spec, net, res, style, layout, png, meta = chosen
        tier_seen[spec["tier"]] += 1
        stats["circuits_accepted"] += 1
        stats["circuits_module"] += bool(spec.get("module"))
        stats["circuits_all_open"] += all_switches_open(net)
        stats["circuits_shorted"] += res["shorted"]
        stats["circuits_bypass_switch"] += bool(spec.get("bypass"))
        stats["circuits_bare_led"] += bool(D.unprotected_leds_graph(net))
        stats["circuits_netlabels"] += bool(style.get("netlabels"))
        stats["circuits_kicad"] += bool(style.get("kicad"))
        cands = Q.candidate_keys(spec, net, res["B"], shorted=res["shorted"])
        keys = choose_keys(rng, cands, spec, net, res, bal, stats)
        if do_ocr:
            ocr_rows.append(ocr_check(png, list(spec["components"])))

        base_tasks = [make_task(seed, spec, layout, style, "L0", k, net, res, png, meta, {}) for k in keys]
        group_tasks = list(base_tasks)

        # ---- layout twins
        if rng.random() < twin_rate:
            twins_ok = []
            lays = LY.module_twin_layouts(spec, cid, 2) if spec.get("module") else LY.twin_layouts(spec["tree"], cid, 2)
            for lay in lays:
                if spec.get("module"):
                    net2 = net
                else:
                    tree2 = LY.apply_layout(spec["tree"], lay)
                    net2 = NL.to_netlist({**spec, "tree": tree2})
                res2 = analyse(spec, net2)
                if not res2["ok"] or res2["shorted"] != res["shorted"]:
                    stats["twin_rejected_solver"] += 1
                    continue
                png2, meta2 = render(spec, lay, style)
                # every label a question depends on (e.g. TP1 / TP2) must be drawn in the twin too
                if not all_labels_ok(meta2)["visible"] or not all(
                        check_visibility(meta2, Q.depends_on(k, spec))["visible"] for k in keys):
                    stats["twin_rejected_evidence"] += 1
                    continue
                same = all(answers_equal(_round_answer(Q.answer_for(k, spec, net, res["B"])),
                                         _round_answer(Q.answer_for(k, spec, net2, res2["B"]))) for k in keys)
                if not same:
                    stats["twin_rejected_answer_mismatch"] += 1
                    continue
                stats["twin_images"] += 1
                twins_ok.append([make_task(seed, spec, lay, style, f"L{lay['variant']}", k, net2, res2, png2,
                                           meta2, {}) for k in keys])
            if twins_ok:
                for t in base_tasks + [t for grp in twins_ok for t in grp]:
                    t["twin_group"] = f"{cid}-{t['skill']}"
                for grp in twins_ok:
                    group_tasks.extend(grp)

        # ---- minimal pair on the reasoning or design-review question: one change must flip the answer
        rkeys = [k for k in keys if Q.SKILLS[k["skill"]][1] != "perception"]
        if len(rkeys) == 2 and rng.random() < 0.6:
            rkeys = rkeys[::-1]  # design-review keys go first ~60 % of the time
        if rkeys and rng.random() < mp_rate:
            made = None
            for rk in rkeys:
                base_ans = _round_answer(Q.answer_for(rk, spec, net, res["B"]))
                for mut in mp_candidates(spec, rk, rng, net):
                    made = make_pair(seed, spec, net, layout, style, png, rk, base_ans, mut, rng)
                    if made:
                        break
                if made:
                    break
            if made:
                t2, mut_info = made
                base_t = next(t for t in base_tasks if t["skill"] == rk["skill"])
                base_t.update({"minimal_pair_group": f"{cid}-mp", "minimal_pair_role": "base"})
                group_tasks.append(t2)
                stats["minimal_pairs"] += 1
                stats["mp_" + mut_info["type"]] += 1
                stats["mp_skill_" + rk["skill"]] += 1
            else:
                stats["minimal_pair_not_found"] += 1

        # ---- P4 minimal pair: add ONE junction dot where the wires cross -> "not connected" becomes "connected"
        p4 = next((k for k in keys if k["skill"] == "P4"), None)
        if p4 and Q.answer_for(p4, spec, net, res["B"]) == "NO" and rng.random() < P4_PAIR_RATE:
            made = make_pair(seed, spec, net, layout, style, png, p4, "NO", {"type": "add_dot", "target": "tp_crossing"},
                             rng)
            if made:
                t2, mut_info = made
                base_t = next(t for t in base_tasks if t["skill"] == "P4")
                base_t.update({"minimal_pair_group": f"{cid}-dot", "minimal_pair_role": "base"})
                t2["minimal_pair_group"] = f"{cid}-dot"
                group_tasks.append(t2)
                stats["minimal_pairs"] += 1
                stats["mp_add_dot"] += 1
                stats["mp_skill_P4"] += 1
            else:
                stats["minimal_pair_not_found"] += 1

        # perception partner links (same image)
        by_variant = {}
        for t in group_tasks:
            by_variant.setdefault(t["variant"], []).append(t)
        for variant, ts in by_variant.items():
            ps = [t for t in ts if t["category"] == "perception"]
            for t in ts:
                if t["category"] != "perception" and ps:
                    t["perception_partner"] = ps[0]["task_id"]
        for t in group_tasks:
            tasks.append(t)
        if verbose and (idx + 1) % 25 == 0:
            print(f"  {idx + 1}/{n} circuits, {len(tasks)} tasks, {time.time() - t0:.0f}s", flush=True)

    # images are re-rendered when writing so each task folder holds its own copy
    img_cache = {}
    for t in tasks:
        k = (t["circuit_id"], t["variant"], t["minimal_pair_group"] if t["variant"] == "M1" else "")
        if k not in img_cache:
            img_cache[k] = render(t["spec"], t["layout"], t["style"])[0]
        png = img_cache[k]
        assert sha256(png) == t["image_sha256"], "non-deterministic render"
        write_task(out_dir, t, png)

    index = [{k: t[k] for k in ("task_id", "circuit_id", "variant", "skill", "category", "tier", "family",
                                "answer_type", "twin_group", "minimal_pair_group")} for t in tasks]
    with open(os.path.join(out_dir, "index.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(index, f, indent=1)
        f.write("\n")
    manifest = {}
    for root, _dirs, files in os.walk(out_dir):
        for fn in files:
            if fn == "manifest.json":
                continue
            p = os.path.join(root, fn)
            with open(p, "rb") as fh:
                manifest[os.path.relpath(p, out_dir).replace("\\", "/")] = sha256(fh.read())
    manifest = dict(sorted(manifest.items()))
    with open(os.path.join(out_dir, "manifest.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump({"seed": seed, "n_circuits": n, "files": manifest,
                   "digest": sha256(json.dumps(manifest, sort_keys=True).encode())}, f, indent=1)
        f.write("\n")

    summary = summarize(tasks, stats, n, seed, time.time() - t0, ocr_rows, do_ocr)
    with open(os.path.join(report_dir, "generation_report.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1)
    with open(os.path.join(report_dir, "generation_rejections.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(rejections, f, indent=1)
    write_generation_md(summary, os.path.join(report_dir, "generation_report.md"))
    return summary


def summarize(tasks, stats, n, seed, secs, ocr_rows, do_ocr):
    by = lambda f: dict(sorted(Counter(f(t) for t in tasks).items()))  # noqa: E731
    s = {
        "seed": seed, "n_circuits_requested": n, "seconds": round(secs, 1),
        "tasks": len(tasks),
        "by_skill": by(lambda t: t["skill"]),
        "by_tier": by(lambda t: t["tier"]),
        "by_family": by(lambda t: t["family"]),
        "by_category": by(lambda t: t["category"]),
        "by_answer_type": by(lambda t: t["answer_type"]),
        "twin_groups": len({t["twin_group"] for t in tasks if t["twin_group"]}),
        "minimal_pair_groups": len({t["minimal_pair_group"] for t in tasks if t["minimal_pair_group"]}),
        "unique_images": len({t["image_sha256"] for t in tasks}),
        "by_style": by(lambda t: LY.style_name(t["style"])),
        "by_netlabels": by(lambda t: "net_labels" if t["style"].get("netlabels") else "wires_only"),
        "design_balance": {sk: {"no_fault": sum(1 for t in tasks if t["skill"] == sk and Q.is_no_fault(t["answer"])),
                                "fault": sum(1 for t in tasks if t["skill"] == sk and not Q.is_no_fault(t["answer"]))}
                           for sk in Q.D_SKILLS},
        "balance": {
            "L3_L5_task_share": round(sum(t["tier"] in ("L3", "L4", "L5") for t in tasks) / max(1, len(tasks)), 4),
            "all_switches_open_task_share": round(sum(all_switches_open(t["netlist"]) for t in tasks)
                                                  / max(1, len(tasks)), 4),
            "design_no_fault_share": round(sum(Q.is_no_fault(t["answer"]) for t in tasks if t["skill"] in Q.D_SKILLS)
                                           / max(1, sum(t["skill"] in Q.D_SKILLS for t in tasks)), 4),
            "yes_share": {sk: round(sum(t["answer"] == "YES" for t in tasks if t["skill"] == sk)
                                    / max(1, sum(t["skill"] == sk for t in tasks)), 4) for sk in Q.YN_SKILLS},
            "tier_x_style": {tr: dict(sorted(Counter(LY.style_name(t["style"]) for t in tasks if t["tier"] == tr).items()))
                             for tr in sorted({t["tier"] for t in tasks})},
        },
        "stats": dict(sorted(stats.items())),
        "solver_agreement_rate": stats["solver_agree"] / max(1, stats["solver_pairs_checked"]),
        "solver_drop_rate": 1 - stats["solver_agree"] / max(1, stats["solver_pairs_checked"]),
        "evidence_pass_rate": stats["evidence_passed"] / max(1, stats["evidence_checked"]),
    }
    if do_ocr and ocr_rows:
        rec = sum(r["recovered"] for r in ocr_rows)
        tot = sum(r["total"] for r in ocr_rows)
        s["ocr"] = {"images": len(ocr_rows), "labels_recovered": rec, "labels_total": tot,
                    "rate": round(rec / max(1, tot), 3)}
    else:
        s["ocr"] = "tesseract not installed (runs in Docker)"
    return s


def write_generation_md(s, path):
    st = s["stats"]
    lines = [
        "# Generation report", "",
        f"Seed **{s['seed']}**, {s['n_circuits_requested']} circuits requested, "
        f"{st.get('circuits_accepted', 0)} accepted, **{s['tasks']} tasks**, {s['unique_images']} unique images, "
        f"{s['seconds']} s.", "",
        "## Ground-truth and evidence gates", "",
        "| Gate | Result |", "|---|---|",
        f"| Solver A vs B agreement (all attempted circuits) | {st.get('solver_agree', 0)}/{st.get('solver_pairs_checked', 0)} "
        f"({s['solver_agreement_rate']:.2%}); drop rate {s['solver_drop_rate']:.2%} |",
        f"| Rejected: LED current within 0.5-2 mA of threshold | {st.get('reject_led_near_threshold', 0)} |",
        f"| Rejected: orientation check failed | {st.get('reject_orientation_inconsistent', 0)} |",
        f"| Rejected: solver failure / disagreement | {st.get('reject_solver_failed', 0)} / {st.get('reject_solver_disagree', 0)} |",
        f"| Evidence (label visibility) pass rate | {st.get('evidence_passed', 0)}/{st.get('evidence_checked', 0)} "
        f"({s['evidence_pass_rate']:.2%}) |",
        f"| Layout twins: images accepted / answer mismatches | {st.get('twin_images', 0)} / "
        f"{st.get('twin_rejected_answer_mismatch', 0)} |",
        f"| Minimal pairs made / not found | {st.get('minimal_pairs', 0)} / {st.get('minimal_pair_not_found', 0)} |",
        f"| Shorted-source circuits: short proven by graph + tree + 1 mOhm solve (A/B not applicable) | "
        f"{st.get('circuits_shorted', 0)} accepted, {st.get('reject_short_check_failed', 0)} rejected |",
        f"| Design questions dropped because their two derivations disagreed | {st.get('d_derivations_disagree', 0)} |",
        f"| Net-label check (every net label visible and paired) | part of the evidence gate above; "
        f"{st.get('circuits_netlabels', 0)} circuits drawn with net labels |",
        f"| OCR re-read of component names | {s['ocr'] if isinstance(s['ocr'], str) else str(s['ocr']['rate'] * 100) + '% of ' + str(s['ocr']['labels_total']) + ' labels'} |",
        f"| Rejected: transistor active / near active / base near 0.7 V (ambiguous) | "
        f"{st.get('reject_npn_active_region', 0)} / {st.get('reject_npn_near_active', 0)} / "
        f"{st.get('reject_npn_near_threshold', 0)} |",
        f"| Rejected: op-amp output near a rail / regulator input near 7 V | "
        f"{st.get('reject_opamp_near_rail', 0)} / {st.get('reject_regulator_near_threshold', 0)} |",
        f"| Rejected: all switches open (cap {ALL_OPEN_CAP:.0%} of circuits) | {st.get('reject_all_switches_open_cap', 0)} |",
        "", "## Balance targets", "",
        "| Target | Value |", "|---|---|",
        f"| L3-L5 share of tasks (target >= 50 %) | {s['balance']['L3_L5_task_share']:.1%} |",
        f"| Tasks on circuits with every switch open (target <= 10 %) | {s['balance']['all_switches_open_task_share']:.1%} |",
        f"| Design-review answers NONE / NO, pooled (target 40-60 %) | {s['balance']['design_no_fault_share']:.1%} |",
        "| YES share of yes/no skills | " + ", ".join(f"{k} {v:.0%}" for k, v in s["balance"]["yes_share"].items()) + " |",
        "", "Every tier in every drawing style:", "",
        "| Tier | " + " | ".join(LY.STYLE_KINDS) + " |", "|---|" + "---|" * len(LY.STYLE_KINDS),
    ] + [f"| {tr} | " + " | ".join(str(c.get(k, 0)) for k in LY.STYLE_KINDS) + " |"
         for tr, c in s["balance"]["tier_x_style"].items()] + [
        "", "## Task mix", "",
        "| Skill | Tasks |", "|---|---|",
    ]
    for k, v in s["by_skill"].items():
        lines.append(f"| {k} {Q.SKILLS[k][0]} | {v} |")
    lines += ["", "Design-review balance (target: 'no fault' between about 40 % and 60 %):", "",
              "| Skill | No fault (NONE / NO) | Fault | No-fault share |", "|---|---|---|---|"]
    for k, v in s["design_balance"].items():
        n = v["no_fault"] + v["fault"]
        lines.append(f"| {k} {Q.SKILLS[k][0]} | {v['no_fault']} | {v['fault']} | {v['no_fault'] / max(1, n):.0%} |")
    lines += ["", "| Style | Tasks |", "|---|---|"] + [f"| {k} | {v} |" for k, v in s["by_style"].items()]
    lines += ["", "| Drawing | Tasks |", "|---|---|"] + [f"| {k} | {v} |" for k, v in s["by_netlabels"].items()]
    lines += ["", "| Tier | Tasks |", "|---|---|"] + [f"| {k} | {v} |" for k, v in s["by_tier"].items()]
    lines += ["", "| Family | Tasks |", "|---|---|"] + [f"| {k} | {v} |" for k, v in s["by_family"].items()]
    lines += ["", f"Twin groups: {s['twin_groups']}  |  Minimal-pair groups: {s['minimal_pair_groups']}", ""]
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Generate CircuitSight tasks")
    ap.add_argument("--n", type=int, default=140, help="number of circuits")
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--out", default="tasks")
    ap.add_argument("--report-dir", default="validation")
    ap.add_argument("--twin-rate", type=float, default=0.2)
    ap.add_argument("--mp-rate", type=float, default=0.3)
    a = ap.parse_args(argv)
    s = generate(a.n, a.seed, a.out, a.twin_rate, a.mp_rate, a.report_dir)
    print(json.dumps({k: s[k] for k in ("tasks", "by_skill", "by_tier", "twin_groups", "minimal_pair_groups",
                                        "solver_agreement_rate", "evidence_pass_rate")}, indent=1))


if __name__ == "__main__":
    main()
