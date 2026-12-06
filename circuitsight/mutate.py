"""Mutation testing: deliberately break items and prove the pipeline's checks catch them.

    python -m circuitsight mutate [--tasks tasks] [--max-images 60]

A. Answer mutations      -> the answer checker must mark every corrupted answer WRONG
                            (and every correctly formatted variant of the true answer RIGHT)
B. Image mutations       -> the image-vs-netlist consistency check must flag every altered image
C. Solver bug injection  -> the Solver A vs Solver B agreement gate must fail
D. Task-file tampering   -> offline re-derivation / spec-netlist consistency must flag the file
E. Design-rule bugs      -> a bug injected into the primary derivation of a design-review rule (D1-D4)
                            must be caught by the independent derivation
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import os
from collections import Counter, defaultdict

from PIL import Image, ImageDraw

from . import config as C
from . import design as D
from . import factory
from . import layouts as LY
from . import netlist as NL
from . import questions as Q
from . import solver_mna, solver_sympy
from .checker import grade
from .evidence import image_diff
from .render import render
from .solve import compare
from .validate import load_tasks, read_png, rederive


# ------------------------------------------------------------------ A. answers
def _fmt(x):
    return f"{x:.10g}"


def answer_mutations(task):
    a, at = task["answer"], task["answer_type"]
    muts = []
    if at == "float":
        tol = task["tolerance"]
        band = max(tol["abs"], tol["rel"] * abs(a))
        off = a * 0.10 if abs(a * 0.10) > band else 5 * band + 0.1
        tiny = abs(a) * 9 <= 2 * band  # ~0 answers: a decade shift is not a real corruption
        x10 = a + 10 * band + 0.1 if tiny else a * 10
        d10 = a + 20 * band + 0.2 if tiny else a / 10
        outside = a + max(band * 1.5, 1.0 if band < 1e-3 else 0.0)
        muts += [("plus_10pct", _fmt(a + off)), ("minus_10pct", _fmt(a - off)),
                 ("x10_decade", _fmt(x10)), ("div10_decade", _fmt(d10)),
                 ("just_outside_tolerance", _fmt(outside))]
    elif at == "int":
        muts += [("plus_one", str(a + 1)), ("minus_one", str(a - 1))]
    elif at == "enum":
        muts += [(f"wrong_enum_{c}", c) for c in task["choices"] if c != a]
    elif at == "labelset":
        valid = task["valid_labels"]
        extra = [x for x in valid if x not in a]
        if extra:
            muts.append(("add_label", ", ".join(sorted(a + [extra[0]]))))
        if a:
            muts.append(("drop_label", ", ".join(a[1:]) if len(a) > 1 else "NONE"))
        if a and extra:
            muts.append(("swap_label", ", ".join(sorted(a[1:] + [extra[0]]))))
        if a:
            muts.append(("none_instead", "NONE"))
        pre = valid[-1].rstrip("0123456789")
        ghost = f"{pre}{int(valid[-1][len(pre):]) + 1}"      # a label of the asked type the circuit lacks
        muts.append(("nonexistent_label", ", ".join(a + [ghost])))
    return muts


def answer_positive_controls(task):
    a, at, unit = task["answer"], task["answer_type"], task.get("unit")
    disp = task["answer_display"]
    if at == "float":
        u = {"ohm": " Ω", "mA": " mA", "V": " V"}.get(unit, "")
        return [disp, f"{_fmt(a)}{u}", f"The answer is {_fmt(a)}"]
    if at == "int":
        return [str(a), f"There are {a}."]
    if at == "enum":
        return [a, a.capitalize() + "."]
    return [disp, f"Answer: {disp}"]


def run_answer_mutations(tasks):
    caught, total = Counter(), Counter()
    pos_ok = pos_total = 0
    misses = []
    for t in tasks:
        for name, raw in answer_mutations(t):
            total[name] += 1
            if not grade(t, raw)["correct"]:
                caught[name] += 1
            else:
                misses.append((t["task_id"], name, raw, t["answer"]))
        for raw in answer_positive_controls(t):
            pos_total += 1
            pos_ok += grade(t, raw)["correct"]
    return {"by_type": {k: {"caught": caught[k], "total": total[k]} for k in sorted(total)},
            "caught": sum(caught.values()), "total": sum(total.values()), "misses": misses[:20],
            "positive_controls": {"accepted": pos_ok, "total": pos_total}}


# ------------------------------------------------------------------ B. images
def erase_label(png, meta, owner):
    img = Image.open(io.BytesIO(png)).convert("RGB")
    d = ImageDraw.Draw(img)
    for lab in meta["labels"]:
        if lab["owner"] == owner:
            d.rectangle(lab["bbox"], fill="white")
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def image_mutations(task, png):
    spec, layout, style = task["spec"], task["layout"], task["style"]
    _, meta = render(spec, layout, style)
    out = []
    rs = [n for n, c in spec["components"].items() if c["kind"] == "R"]
    if rs:
        out.append(("erase_value_label", erase_label(png, meta, rs[0]), rs[0]))
    sws = [n for n, c in spec["components"].items() if c["kind"] == "SW"]
    if sws:
        s2 = copy.deepcopy(spec)
        s2["components"][sws[0]]["closed"] = not s2["components"][sws[0]]["closed"]
        out.append(("flip_switch_in_image_only", render(s2, layout, style)[0], sws[0]))
    if rs:
        s2 = copy.deepcopy(spec)
        c = s2["components"][rs[-1]]
        c["label"] = NL.format_ohms(int(c["value"] * 10 if c["value"] < 10000 else c["value"] / 10), c["label_style"])
        out.append(("wrong_value_label", render(s2, layout, style)[0], rs[-1]))
    if len(rs) >= 2:
        s2 = copy.deepcopy(spec)
        a, b = s2["components"][rs[0]], s2["components"][rs[1]]
        if a["label"] != b["label"]:
            a["label"], b["label"] = b["label"], a["label"]
            out.append(("swap_two_value_labels", render(s2, layout, style)[0], rs[0]))
    leds = [n for n, c in spec["components"].items() if c["kind"] == "LED"]
    if leds and not spec.get("module"):  # block-built circuits never draw a reversed LED (no R4 there)
        s2 = copy.deepcopy(spec)
        s2["components"][leds[0]]["rev"] = not s2["components"][leds[0]]["rev"]
        out.append(("reverse_led_in_image_only", render(s2, layout, style)[0], leds[0]))
    nets = sorted({lab["owner"] for lab in meta["labels"] if lab["owner"].startswith("net:N")})
    if nets:
        out.append(("erase_net_label", erase_label(png, meta, nets[0]), nets[0]))
    if spec.get("module") and spec.get("rails_as_labels"):
        # block-built: rails drawn as continuous wires instead of 3V3 / 5V / 12V / GND labels
        s2 = {**copy.deepcopy(spec), "rails_as_labels": False}
        out.append(("net_labels_replaced_by_wires", render(s2, layout, {**style, "netlabels": False})[0], None))
    elif style.get("netlabels") and not spec.get("module"):
        # same circuit drawn with plain wires instead of net labels: must not pass as the stored image
        out.append(("net_labels_replaced_by_wires", render(spec, layout, {**style, "netlabels": False})[0], None))
    return out, meta


def run_image_mutations(tasks, tasks_dir, max_images):
    caught, total, localized = Counter(), Counter(), Counter()
    seen = set()
    misses = []
    for t in tasks:
        if t["image_sha256"] in seen or len(seen) >= max_images:
            continue
        seen.add(t["image_sha256"])
        png = read_png(tasks_dir, t)
        fresh = render(t["spec"], t["layout"], t["style"])[0]  # what the netlist says the image must be
        muts, meta = image_mutations(t, png)
        for name, bad_png, target in muts:
            if bad_png == png:  # the corruption produced the identical image: not a mutation at all
                continue
            total[name] += 1
            d = image_diff(fresh, bad_png, meta["labels"])
            if not d["consistent"]:
                caught[name] += 1
                if name in ("erase_value_label", "wrong_value_label", "swap_two_value_labels", "erase_net_label") \
                        and target in d["regions"]:
                    localized[name] += 1
            else:
                misses.append((t["task_id"], name))
    return {"images": len(seen),
            "by_type": {k: {"caught": caught[k], "total": total[k], "localized_to_label": localized.get(k)}
                        for k in sorted(total)},
            "caught": sum(caught.values()), "total": sum(total.values()), "misses": misses[:20]}


# ------------------------------------------------------------------ C. solver bugs
def bug_parallel_as_series(net):
    pairs = defaultdict(list)
    for e in net:
        if e["kind"] == "R":
            pairs[frozenset((e["n1"], e["n2"]))].append(e)
    grp = next((g for g in pairs.values() if len(g) >= 2), None)
    if grp is None:
        return None
    bad = copy.deepcopy(net)
    new_node = max(max(e["n1"], e["n2"]) for e in net) + 1
    for e in bad:
        if e["name"] == grp[1]["name"]:
            e["n1"] = new_node
        if e["name"] == grp[0]["name"]:
            e["n2"] = new_node
    for e in bad:  # chain them: n1 -> R_a -> new -> R_b -> n2
        if e["name"] == grp[1]["name"]:
            e["n2"] = grp[0]["n2"]
    return bad


def bug_switch_inverted(net):
    if not any(e["kind"] == "SW" for e in net):
        return None
    bad = copy.deepcopy(net)
    for e in bad:
        if e["kind"] == "SW":
            e["closed"] = not e["closed"]
    return bad


def bug_stamp_half(net):
    bad = copy.deepcopy(net)
    for e in bad:
        if e["kind"] == "R":
            e["value"] = e["value"] / 2
            return bad
    return None


def run_solver_bugs(tasks):
    nets = {}
    for t in tasks:
        if not D.source_shorted_graph(t["netlist"]):  # shorted sources have no solution to perturb
            nets[json.dumps(t["netlist"], sort_keys=True)] = t["netlist"]
    out = {}
    bugs = {
        "parallel_pair_treated_as_series": lambda n: (bug_parallel_as_series(n), 1.0),
        "switch_states_inverted": lambda n: (bug_switch_inverted(n), 1.0),
        "resistor_stamp_doubled_conductance": lambda n: (bug_stamp_half(n), 1.0),
        "led_forward_drop_1p8V_instead_of_2V": lambda n: (n if any(e["kind"] == "LED" for e in n) else None, 0.9),
    }
    for name, make in bugs.items():
        c = Counter()
        for net in nets.values():
            bad, vf_scale = make(net)
            if bad is None:
                continue
            c["applicable"] += 1
            try:
                ra_bug = solver_mna.solve(bad, vf_scale=vf_scale)
            except Exception:  # noqa: BLE001
                c["crashed_buggy_solver"] += 1
                c["affected"] += 1
                c["caught"] += 1  # a crash also stops the task from being accepted
                continue
            rb = solver_sympy.solve(net)
            ra_ok = solver_mna.solve(net)
            # did the bug change anything observable? (if not, no check could or should fire)
            effect = bool(compare(ra_ok, ra_bug, rel=1e-6, abs_=1e-9, keys=list(rb["current"])))
            if not effect:
                c["no_effect"] += 1
                continue
            c["affected"] += 1
            if compare(ra_bug, rb, keys=list(rb["current"])):
                c["caught"] += 1
        out[name] = dict(c)
    return out


# ------------------------------------------------------------------ D. task-file tampering
def spec_netlist_consistent(task):
    if task["spec"].get("module"):
        return NL.to_netlist(task["spec"]) == task["netlist"]
    tree = LY.apply_layout(task["spec"]["tree"], task["layout"])
    return NL.to_netlist({**task["spec"], "tree": tree}) == task["netlist"]


def answer_consistent(task):
    answers, _ = rederive(task)
    return all(factory.answers_equal(a, task["answer"]) for _m, a in answers)


def run_task_tampering(tasks):
    c = Counter()
    for t in tasks:
        # baseline must be clean
        c["clean_total"] += 1
        c["clean_pass"] += spec_netlist_consistent(t) and answer_consistent(t)
        # 1. tamper with the stored answer
        t1 = copy.deepcopy(t)
        a = t1["answer"]
        if a in ("YES", "NO"):
            t1["answer"] = "NO" if a == "YES" else "YES"
        else:
            t1["answer"] = (a * 1.1 + 1) if isinstance(a, (int, float)) else (
                ["D9"] if isinstance(a, list) else ("neither" if a != "neither" else "series"))
        c["answer_tampered_total"] += 1
        c["answer_tampered_caught"] += not answer_consistent(t1)
        # 2. tamper with one resistor value in the netlist only
        t2 = copy.deepcopy(t)
        r = next(e for e in t2["netlist"] if e["kind"] == "R")
        r["value"] *= 2
        c["netlist_tampered_total"] += 1
        c["netlist_tampered_caught"] += not spec_netlist_consistent(t2)
    return dict(c)


# ------------------------------------------------------------------ E. design-rule bugs
def _bug_d1_merge_3way(task, sol):
    return D.unprotected_leds_graph(task["netlist"], max_degree=3)  # off-by-one in the series test


def _bug_d1_any_resistor(task, sol):
    has_r = any(e["kind"] == "R" for e in D.prune_dangling(task["netlist"]))
    return [] if has_r else D.unprotected_leds_graph(task["netlist"])  # 'a resistor somewhere' protects all


def _bug_d2_amps_vs_ma(task, sol):
    return sorted((n for n, c in task["spec"]["components"].items()
                   if c["kind"] == "LED" and sol["current"][n] > C.LED_MAX_MA), key=D._lab)  # 20 A, not 20 mA


def _bug_d2_counts_reverse(task, sol):
    return sorted((n for n, c in task["spec"]["components"].items()
                   if c["kind"] == "LED" and abs(sol["current"][n]) > C.LED_MAX_MA / 1000), key=D._lab)


def _bug_d3_forgot_square(task, sol):
    return sorted((n for n, c in task["spec"]["components"].items()
                   if c["kind"] == "R" and abs(sol["current"][n]) * c["value"] > C.R_MAX_W), key=D._lab)  # I*R


def _bug_d3_milliamps(task, sol):
    return sorted((n for n, c in task["spec"]["components"].items()
                   if c["kind"] == "R" and (1000 * sol["current"][n]) ** 2 * c["value"] / 1e6 > C.R_MAX_W * 10),
                  key=D._lab)  # unit slip: mA^2 * ohm / 1e6 against a 10x rating


def _bug_d4_all_switches_closed(task, sol):
    net = copy.deepcopy(task["netlist"])
    for e in net:
        if e["kind"] == "SW":
            e["closed"] = True
    return "YES" if D.source_shorted_graph(net) else "NO"  # ignores the drawn switch positions


def _bug_d4_direct_only(task, sol):
    direct = any(e["kind"] == "SW" and e["closed"] and {e["n1"], e["n2"]} == {0, 1} for e in task["netlist"])
    return "YES" if direct else "NO"  # only looks for a switch straight across the battery


def _bug_d5_swapped_divider(task, sol):
    """Divider ratio upside down: V = V_rail * R_top / (R_top + R_bottom)."""
    spec = task["spec"]
    div = next(b for b in spec["blocks"] if b["type"] == "div" and any(
        x["type"] == "mcu" and x["id"] == b["target"] for x in spec["blocks"]))
    ra, rb = spec["components"][div["ra"]]["value"], spec["components"][div["rb"]]["value"]
    vb = spec["battery"]["volts"]
    rail = vb if div.get("rail") != "5V" else (5.0 if vb >= 7 else vb - 2)
    return "YES" if rail * ra / (ra + rb) > 3.3 else "NO"


def _bug_d5_battery_rail(task, sol):
    """Ignores the regulator: assumes every divider hangs off the battery voltage."""
    spec = task["spec"]
    div = next(b for b in spec["blocks"] if b["type"] == "div" and any(
        x["type"] == "mcu" and x["id"] == b["target"] for x in spec["blocks"]))
    ra, rb = spec["components"][div["ra"]]["value"], spec["components"][div["rb"]]["value"]
    return "YES" if spec["battery"]["volts"] * rb / (ra + rb) > 3.3 else "NO"


DESIGN_BUGS = {
    "D5": {"divider_ratio_upside_down": _bug_d5_swapped_divider, "ignores_regulator_rail": _bug_d5_battery_rail},
    "D1": {"series_test_merges_3way_nodes": _bug_d1_merge_3way, "any_resistor_counts_as_limiting": _bug_d1_any_resistor},
    "D2": {"threshold_compared_in_amps": _bug_d2_amps_vs_ma, "reverse_current_counted": _bug_d2_counts_reverse},
    "D3": {"power_as_I_times_R": _bug_d3_forgot_square, "unit_slip_mA_and_10x_rating": _bug_d3_milliamps},
    "D4": {"ignores_switch_positions": _bug_d4_all_switches_closed, "direct_switch_only": _bug_d4_direct_only},
}


def run_design_bugs(tasks):
    """For each design-review task, swap the primary derivation for a buggy one. A bug that changes the
    answer must be caught by disagreement with the independent derivation."""
    out = {}
    for t in tasks:
        s = t["skill"]
        if s not in DESIGN_BUGS:
            continue
        net, spec = t["netlist"], t["spec"]
        shorted = D.source_shorted_graph(net)
        sol_b = None if shorted else solver_sympy.solve(net)
        sol_a = None if shorted else solver_mna.solve(net)
        if shorted and s in ("D2", "D3"):
            continue
        correct = Q.answer_for(t["question_key"], spec, net, sol_b)
        indep = Q.answer_for(t["question_key"], spec, net, sol_a, method="independent")
        for name, bug in DESIGN_BUGS[s].items():
            c = out.setdefault(f"{s}:{name}", Counter())
            c["applicable"] += 1
            try:
                buggy = bug(t, sol_b)
            except Exception:  # noqa: BLE001
                c["affected"] += 1
                c["caught"] += 1
                continue
            if buggy == correct:
                c["no_effect"] += 1
                continue
            c["affected"] += 1
            c["caught"] += buggy != indep
    return {k: dict(v) for k, v in sorted(out.items())}


# ------------------------------------------------------------------ report
def run(tasks_dir="tasks", out_dir="validation", max_images=60, log=print):
    tasks = load_tasks(tasks_dir)
    log(f"mutation testing on {len(tasks)} tasks")
    A = run_answer_mutations(tasks)
    log(f"[A] answer mutations caught: {A['caught']}/{A['total']}; positive controls accepted: "
        f"{A['positive_controls']['accepted']}/{A['positive_controls']['total']}")
    B = run_image_mutations(tasks, tasks_dir, max_images)
    log(f"[B] image mutations caught: {B['caught']}/{B['total']} on {B['images']} images")
    Cc = run_solver_bugs(tasks)
    for k, v in Cc.items():
        log(f"[C] {k}: caught {v.get('caught', 0)}/{v.get('affected', 0)} affected "
            f"(applicable {v.get('applicable', 0)}, no effect {v.get('no_effect', 0)})")
    Dt = run_task_tampering(tasks)
    log(f"[D] answer tampering caught {Dt['answer_tampered_caught']}/{Dt['answer_tampered_total']}; "
        f"netlist tampering caught {Dt['netlist_tampered_caught']}/{Dt['netlist_tampered_total']}; "
        f"clean tasks passing {Dt['clean_pass']}/{Dt['clean_total']}")
    E = run_design_bugs(tasks)
    for k, v in E.items():
        log(f"[E] {k}: caught {v.get('caught', 0)}/{v.get('affected', 0)} affected "
            f"(applicable {v.get('applicable', 0)}, no effect {v.get('no_effect', 0)})")
    res = {"tasks": len(tasks), "answers": A, "images": B, "solver_bugs": Cc, "task_tampering": Dt,
           "design_bugs": E}
    res["all_caught"] = (A["caught"] == A["total"] and B["caught"] == B["total"]
                         and all(v.get("caught", 0) == v.get("affected", 0) for v in Cc.values())
                         and all(v.get("caught", 0) == v.get("affected", 0) for v in E.values())
                         and Dt["answer_tampered_caught"] == Dt["answer_tampered_total"]
                         and Dt["netlist_tampered_caught"] == Dt["netlist_tampered_total"]
                         and A["positive_controls"]["accepted"] == A["positive_controls"]["total"]
                         and Dt["clean_pass"] == Dt["clean_total"])
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "mutation_report.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1, default=str)
    write_md(res, os.path.join(out_dir, "mutation_report.md"))
    log(f"ALL MUTATIONS CAUGHT: {res['all_caught']}")
    return res


def write_md(r, path):
    A, B, Cc, Dt = r["answers"], r["images"], r["solver_bugs"], r["task_tampering"]
    pct = lambda a, b: f"{a}/{b} ({(a / b if b else 0):.0%})"  # noqa: E731
    L = ["# Mutation testing report", "",
         f"Task set: {r['tasks']} tasks. Verdict: **{'every mutation caught' if r['all_caught'] else 'SOME MUTATIONS MISSED'}**.",
         "", "Mutation testing deliberately breaks items and checks that the pipeline notices. "
         "A check that never fails proves nothing; these numbers show each check *can* fail.", "",
         "## A. Corrupted answers vs the answer checker", "",
         "| Mutation | Caught (graded wrong) |", "|---|---|"]
    for k, v in A["by_type"].items():
        L.append(f"| {k} | {pct(v['caught'], v['total'])} |")
    L += [f"| **all** | **{pct(A['caught'], A['total'])}** |", "",
          f"Positive controls (true answer in other formats such as `4.7k`, `4.5 mA`, `The answer is ...`) "
          f"graded correct: **{pct(A['positive_controls']['accepted'], A['positive_controls']['total'])}**.", "",
          "## B. Corrupted images vs the image-netlist consistency check", "",
          f"{B['images']} unique images; each corrupted copy is compared with a fresh render of the stored netlist.", "",
          "| Mutation | Flagged | Change localised to the right label box |", "|---|---|---|"]
    for k, v in B["by_type"].items():
        loc = "-" if v["localized_to_label"] is None else f"{v['localized_to_label']}/{v['total']}"
        L.append(f"| {k} | {pct(v['caught'], v['total'])} | {loc} |")
    L += [f"| **all** | **{pct(B['caught'], B['total'])}** | |", "",
          "## C. Bugs injected into Solver A vs the A-B agreement gate", "",
          "Each bug is applied to Solver A's view of every unique task netlist; Solver B solves the true circuit. "
          "'No effect' means the bug did not change any current in that circuit (e.g. an inverted switch in a "
          "branch that carries no current either way), so no check could or should fire.", "",
          "| Injected bug | Applicable circuits | Changed the result | Caught by A-B gate | No effect |",
          "|---|---|---|---|---|"]
    for k, v in Cc.items():
        L.append(f"| {k} | {v.get('applicable', 0)} | {v.get('affected', 0)} | "
                 f"{pct(v.get('caught', 0), v.get('affected', 0))} | {v.get('no_effect', 0)} |")
    L += ["", "## D. Tampered task files", "",
          "| Tampering | Caught |", "|---|---|",
          f"| Stored answer changed | {pct(Dt['answer_tampered_caught'], Dt['answer_tampered_total'])} (offline re-derivation) |",
          f"| One resistor value changed in the netlist only | {pct(Dt['netlist_tampered_caught'], Dt['netlist_tampered_total'])} "
          f"(spec-netlist consistency) |",
          f"| Untouched tasks passing both checks (no false alarms) | {pct(Dt['clean_pass'], Dt['clean_total'])} |", "",
          "## E. Bugs injected into the design-review rules vs the independent derivation", "",
          "Each design-review answer is derived twice by separately written code (D1/D4: wiring graph vs "
          "structure tree; D2/D3: rule on Solver B vs a re-implementation on Solver A). Here the primary "
          "derivation is replaced by a plausible buggy version; every bug that changes an answer must be "
          "caught by disagreement with the independent derivation.", "",
          "| Skill: injected bug | Applicable tasks | Changed the answer | Caught | No effect |", "|---|---|---|---|---|"]
    for k, v in r["design_bugs"].items():
        L.append(f"| {k} | {v.get('applicable', 0)} | {v.get('affected', 0)} | "
                 f"{pct(v.get('caught', 0), v.get('affected', 0))} | {v.get('no_effect', 0)} |")
    L.append("")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--out", default="validation")
    ap.add_argument("--max-images", type=int, default=60)
    a = ap.parse_args(argv)
    r = run(a.tasks, a.out, a.max_images)
    return 0 if r["all_caught"] else 1


if __name__ == "__main__":
    main()
