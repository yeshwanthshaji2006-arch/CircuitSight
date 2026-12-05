"""Mutation testing: deliberately break items and prove the pipeline's checks catch them.

    python -m circuitsight mutate [--tasks tasks] [--max-images 60]

A. Answer mutations      -> the answer checker must mark every corrupted answer WRONG
                            (and every correctly formatted variant of the true answer RIGHT)
B. Image mutations       -> the image-vs-netlist consistency check must flag every altered image
C. Solver bug injection  -> the Solver A vs Solver B agreement gate must fail
D. Task-file tampering   -> offline re-derivation / spec-netlist consistency must flag the file
"""
from __future__ import annotations

import argparse
import copy
import io
import json
import os
from collections import Counter, defaultdict

from PIL import Image, ImageDraw

from . import factory
from . import layouts as LY
from . import netlist as NL
from . import questions as Q
from . import solver_mna, solver_sympy
from .checker import grade
from .evidence import image_diff
from .render import render
from .solve import compare
from .validate import load_tasks, read_png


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
    if leds:
        s2 = copy.deepcopy(spec)
        s2["components"][leds[0]]["rev"] = not s2["components"][leds[0]]["rev"]
        out.append(("reverse_led_in_image_only", render(s2, layout, style)[0], leds[0]))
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
            total[name] += 1
            d = image_diff(fresh, bad_png, meta["labels"])
            if not d["consistent"]:
                caught[name] += 1
                if name in ("erase_value_label", "wrong_value_label", "swap_two_value_labels") and target in d["regions"]:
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
    tree = LY.apply_layout(task["spec"]["tree"], task["layout"])
    return NL.to_netlist({**task["spec"], "tree": tree}) == task["netlist"]


def answer_consistent(task):
    sol = solver_sympy.solve(task["netlist"])
    a = factory._round_answer(Q.answer_for(task["question_key"], task["spec"], task["netlist"], sol))
    return factory.answers_equal(a, task["answer"])


def run_task_tampering(tasks):
    c = Counter()
    for t in tasks:
        # baseline must be clean
        c["clean_total"] += 1
        c["clean_pass"] += spec_netlist_consistent(t) and answer_consistent(t)
        # 1. tamper with the stored answer
        t1 = copy.deepcopy(t)
        a = t1["answer"]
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
    D = run_task_tampering(tasks)
    log(f"[D] answer tampering caught {D['answer_tampered_caught']}/{D['answer_tampered_total']}; "
        f"netlist tampering caught {D['netlist_tampered_caught']}/{D['netlist_tampered_total']}; "
        f"clean tasks passing {D['clean_pass']}/{D['clean_total']}")
    res = {"tasks": len(tasks), "answers": A, "images": B, "solver_bugs": Cc, "task_tampering": D}
    res["all_caught"] = (A["caught"] == A["total"] and B["caught"] == B["total"]
                         and all(v.get("caught", 0) == v.get("affected", 0) for v in Cc.values())
                         and D["answer_tampered_caught"] == D["answer_tampered_total"]
                         and D["netlist_tampered_caught"] == D["netlist_tampered_total"]
                         and A["positive_controls"]["accepted"] == A["positive_controls"]["total"]
                         and D["clean_pass"] == D["clean_total"])
    os.makedirs(out_dir, exist_ok=True)
    with open(os.path.join(out_dir, "mutation_report.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1, default=str)
    write_md(res, os.path.join(out_dir, "mutation_report.md"))
    log(f"ALL MUTATIONS CAUGHT: {res['all_caught']}")
    return res


def write_md(r, path):
    A, B, Cc, D = r["answers"], r["images"], r["solver_bugs"], r["task_tampering"]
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
          f"| Stored answer changed | {pct(D['answer_tampered_caught'], D['answer_tampered_total'])} (offline re-derivation) |",
          f"| One resistor value changed in the netlist only | {pct(D['netlist_tampered_caught'], D['netlist_tampered_total'])} "
          f"(spec-netlist consistency) |",
          f"| Untouched tasks passing both checks (no false alarms) | {pct(D['clean_pass'], D['clean_total'])} |", ""]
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
