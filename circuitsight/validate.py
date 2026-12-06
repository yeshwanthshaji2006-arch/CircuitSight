"""Offline validation of a generated task set.

    python -m circuitsight validate [--tasks tasks] [--skip-regen] [--solver-study 500]

Checks (all written to validation/validation_report.md):
  1. every task.json validates against task_schema.json
  2. image hash in task.json matches the stored PNG
  3. image consistency: re-rendering the stored spec + layout + style reproduces the PNG byte for byte
  4. answers re-derived offline from the stored netlist with BOTH solvers match the stored answer
  5. layout twins share one answer; minimal pairs have different answers
  6. determinism: regenerating with the same seed reproduces the manifest digest exactly
  7. ngspice (Solver C) cross-check on every task netlist, when ngspice is installed
  3b. every label (component names, values, net labels) of every image is visible, and every net
      label has its matching partner (re-checked on a fresh render)
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import tempfile
import time
from collections import Counter, defaultdict

import jsonschema

from . import design as D
from . import layouts as LY
from . import factory
from . import questions as Q
from . import solver_mna, solver_spice, solver_sympy
from .evidence import all_labels_ok
from .render import render
from .solve import compare


def rederive(task):
    """Re-derive the answer offline from the stored netlist, two independent ways.
    Normal circuits: Solver A + independent rule code, Solver B + primary rule code.
    Shorted circuits (no finite solution): wiring-graph and structure-tree derivations.
    Returns ([(method, answer)], (ra, rb) or None)."""
    net, spec, key = task["netlist"], task["spec"], task["question_key"]
    if D.source_shorted_graph(net):
        return [(f"shorted-{m}", factory._round_answer(Q.answer_for(key, spec, net, None, m)))
                for m in ("primary", "independent")], None
    ra, rb = solver_mna.solve(net), solver_sympy.solve(net)
    return [("A", factory._round_answer(Q.answer_for(key, spec, net, ra, "independent"))),
            ("B", factory._round_answer(Q.answer_for(key, spec, net, rb, "primary")))], (ra, rb)


def load_tasks(tasks_dir="tasks"):
    tasks = []
    for name in sorted(os.listdir(tasks_dir)):
        p = os.path.join(tasks_dir, name, "task.json")
        if os.path.isfile(p):
            with open(p, encoding="utf-8") as f:
                tasks.append(json.load(f))
    return tasks


def read_png(tasks_dir, task):
    with open(os.path.join(tasks_dir, task["task_id"], "image.png"), "rb") as f:
        return f.read()


def schema_path():
    return os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "task_schema.json")


def run(tasks_dir="tasks", out_dir="validation", regen=True, solver_study=0, log=print):
    t0 = time.time()
    os.makedirs(out_dir, exist_ok=True)
    tasks = load_tasks(tasks_dir)
    res = {"tasks": len(tasks)}
    with open(schema_path(), encoding="utf-8") as f:
        schema = json.load(f)
    validator = jsonschema.Draft202012Validator(schema)

    # 1 + 2 schema and hashes
    schema_err, hash_err = [], []
    for t in tasks:
        errs = list(validator.iter_errors(t))
        if errs:
            schema_err.append((t["task_id"], errs[0].message[:200]))
        if factory.sha256(read_png(tasks_dir, t)) != t["image_sha256"]:
            hash_err.append(t["task_id"])
    res["schema_valid"] = len(tasks) - len(schema_err)
    res["schema_errors"] = schema_err[:20]
    res["hash_mismatch"] = hash_err
    log(f"[1] schema: {res['schema_valid']}/{len(tasks)} valid")
    log(f"[2] image hashes: {len(tasks) - len(hash_err)}/{len(tasks)} match")

    # 3 image consistency (one render per unique image)
    seen, incons, label_bad, n_net = {}, [], [], 0
    for t in tasks:
        k = t["image_sha256"]
        if k in seen:
            continue
        png, meta = render(t["spec"], t["layout"], t["style"])
        seen[k] = png == read_png(tasks_dir, t)
        if not seen[k]:
            incons.append(t["task_id"])
        vis = all_labels_ok(meta)
        if not vis["visible"]:
            label_bad.append((t["task_id"], vis["problems"][:3]))
        n_net += bool(t["style"].get("netlabels"))
    res["images_rerendered"] = len(seen)
    res["image_inconsistent"] = incons
    res["labels_not_visible"] = label_bad
    res["netlabel_images"] = n_net
    log(f"[3] image consistency (re-render == stored): {len(seen) - len(incons)}/{len(seen)}")
    log(f"[3b] every label visible + net labels paired: {len(seen) - len(label_bad)}/{len(seen)} images "
        f"({n_net} with net labels)")

    # 4 offline answer re-derivation with both solvers
    ans_err, ab_err, n_short = [], [], 0
    for t in tasks:
        answers, sols = rederive(t)
        if sols is None:
            n_short += 1
        elif compare(*sols):
            ab_err.append(t["task_id"])
        for method, a in answers:
            if not factory.answers_equal(a, t["answer"]) and not _close_enough(a, t):
                ans_err.append((t["task_id"], method, a, t["answer"]))
    res["shorted_circuit_tasks"] = n_short
    res["answer_rederived_ok"] = len(tasks) - len({x[0] for x in ans_err})
    res["answer_errors"] = ans_err[:20]
    res["solver_ab_disagree"] = ab_err
    log(f"[4] answers re-derived from netlist two independent ways: {res['answer_rederived_ok']}/{len(tasks)}; "
        f"A/B disagreements: {len(ab_err)}; shorted-source tasks (graph + tree): {n_short}")

    # 5 twins and minimal pairs
    twins, pairs = defaultdict(list), defaultdict(list)
    for t in tasks:
        if t["twin_group"]:
            twins[t["twin_group"]].append(t)
        if t["minimal_pair_group"]:
            pairs[t["minimal_pair_group"]].append(t)
    twin_bad = [g for g, ts in twins.items()
                if not all(factory.answers_equal(ts[0]["answer"], x["answer"]) for x in ts)
                or len({x["image_sha256"] for x in ts}) != len(ts)]
    pair_bad = [g for g, ts in pairs.items()
                if len(ts) != 2 or factory.answers_equal(ts[0]["answer"], ts[1]["answer"])]
    res["twin_groups"], res["twin_bad"] = len(twins), twin_bad
    res["pair_groups"], res["pair_bad"] = len(pairs), pair_bad
    log(f"[5] twin groups with identical answers + distinct images: {len(twins) - len(twin_bad)}/{len(twins)}; "
        f"minimal pairs with different answers: {len(pairs) - len(pair_bad)}/{len(pairs)}")

    # 6 determinism
    res["determinism"] = "skipped"
    man_path = os.path.join(tasks_dir, "manifest.json")
    if regen and os.path.isfile(man_path):
        with open(man_path, encoding="utf-8") as f:
            man = json.load(f)
        td = tempfile.mkdtemp(prefix="cs_regen_")
        try:
            factory.generate(man["n_circuits"], man["seed"], os.path.join(td, "tasks"),
                             report_dir=os.path.join(td, "rep"), verbose=False)
            with open(os.path.join(td, "tasks", "manifest.json"), encoding="utf-8") as f:
                man2 = json.load(f)
        finally:
            shutil.rmtree(td, ignore_errors=True)
        same = man2["digest"] == man["digest"]
        diff_files = [k for k in man["files"] if man["files"][k] != man2["files"].get(k)]
        res["determinism"] = {"identical": same, "digest": man["digest"], "files": len(man["files"]),
                              "differing_files": diff_files[:20]}
        log(f"[6] determinism: regenerated seed {man['seed']} -> {'IDENTICAL' if same else 'DIFFERENT'} "
            f"({len(man['files'])} files, digest {man['digest'][:16]}...)")

    # 7 ngspice
    if solver_spice.available():
        from .solve import solve_checked
        nets = {}
        for t in tasks:
            if not D.source_shorted_graph(t["netlist"]):  # no finite solution to compare
                nets[json.dumps(t["netlist"], sort_keys=True)] = t["netlist"]
        c = Counter()
        bad = []
        for k, net in nets.items():
            r = solve_checked(net, use_spice=True)
            c["checked"] += 1
            if r["spice"] and r["spice"]["ok"]:
                c["agree"] += 1
            else:
                bad.append(r["spice"])
        res["ngspice"] = {"netlists": c["checked"], "agree": c["agree"], "examples": bad[:5]}
        log(f"[7] ngspice cross-check: {c['agree']}/{c['checked']} unique netlists agree with Solver A")
    else:
        res["ngspice"] = "ngspice not installed here (it is installed in the Docker image)"
        log("[7] ngspice: not installed on this machine, skipped (runs in Docker)")

    if solver_study:
        from .validate_solvers import run as study
        res["solver_study"] = study(solver_study, 42, out_dir)
        ss = res['solver_study']
        log(f"[8] solver study: {ss['agree']}/{ss['solvable']} solvable random circuits A=B; "
            f"{ss['shorted_confirmed']}/{ss['shorted']} shorted sources confirmed")

    res["seconds"] = round(time.time() - t0, 1)
    res["all_passed"] = (not schema_err and not hash_err and not incons and not ans_err and not ab_err
                         and not label_bad
                         and not twin_bad and not pair_bad
                         and (res["determinism"] == "skipped" or res["determinism"]["identical"])
                         and (not solver_study or (res["solver_study"]["disagree"] == 0
                                                   and res["solver_study"]["shorted_confirmed"]
                                                   == res["solver_study"]["shorted"])))
    with open(os.path.join(out_dir, "validation_report.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(res, f, indent=1, default=str)
    write_md(res, os.path.join(out_dir, "validation_report.md"))
    log(f"ALL CHECKS PASSED: {res['all_passed']}  ({res['seconds']} s)")
    return res


def _close_enough(a, t):
    if isinstance(a, float) and isinstance(t["answer"], (int, float)):
        return abs(a - t["answer"]) <= 1e-6 * max(1.0, abs(a))
    return False


def write_md(r, path):
    det = r["determinism"]
    det_txt = det if isinstance(det, str) else (
        f"{'IDENTICAL' if det['identical'] else 'DIFFERENT'} - {det['files']} files, digest `{det['digest'][:16]}`")
    ng = r["ngspice"] if isinstance(r["ngspice"], str) else f"{r['ngspice']['agree']}/{r['ngspice']['netlists']} netlists agree"
    lines = [
        "# Validation report", "",
        f"Tasks checked: **{r['tasks']}**. Overall: **{'PASS' if r['all_passed'] else 'FAIL'}** ({r['seconds']} s)", "",
        "| # | Check | Result |", "|---|---|---|",
        f"| 1 | JSON schema (`task_schema.json`) | {r['schema_valid']}/{r['tasks']} valid |",
        f"| 2 | Stored image hash matches task.json | {r['tasks'] - len(r['hash_mismatch'])}/{r['tasks']} |",
        f"| 3 | Image consistency: re-render from netlist == stored PNG | "
        f"{r['images_rerendered'] - len(r['image_inconsistent'])}/{r['images_rerendered']} unique images |",
        f"| 3b | Every label visible (names, values, net labels) and every net label paired | "
        f"{r['images_rerendered'] - len(r['labels_not_visible'])}/{r['images_rerendered']} images "
        f"({r['netlabel_images']} drawn with net labels) |",
        f"| 4 | Answer re-derived offline two independent ways (Solver A + independent rule code, Solver B + "
        f"primary rule code; graph + tree for the {r['shorted_circuit_tasks']} shorted-source tasks) | "
        f"{r['answer_rederived_ok']}/{r['tasks']} |",
        f"| 5a | Layout twins: same answer, different image | {r['twin_groups'] - len(r['twin_bad'])}/{r['twin_groups']} groups |",
        f"| 5b | Minimal pairs: answer changes | {r['pair_groups'] - len(r['pair_bad'])}/{r['pair_groups']} pairs |",
        f"| 6 | Determinism: regenerate from seed, compare every file hash | {det_txt} |",
        f"| 7 | ngspice (Solver C) cross-check | {ng} |",
    ]
    if r.get("solver_study"):
        s = r["solver_study"]
        lines.append(f"| 8 | Solver study on {s['n']} fresh random circuits (A vs B) | {s['agree']}/{s['solvable']} solvable circuits agree; "
                     f"{s['shorted_confirmed']}/{s['shorted']} shorted sources confirmed by graph + tree + 1 mOhm solve |")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")


def samples_main(argv=None):
    """Copy ~20 diverse sample images (tiers x skills x styles) to validation/samples/."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--out", default="validation/samples")
    ap.add_argument("--k", type=int, default=20)
    a = ap.parse_args(argv)
    tasks = load_tasks(a.tasks)
    os.makedirs(a.out, exist_ok=True)
    for fn in os.listdir(a.out):  # the set is rebuilt from scratch every time
        if fn.endswith(".png"):
            os.remove(os.path.join(a.out, fn))
    chosen, seen = [], set()
    has = lambda t, kind: any(e["kind"] == kind for e in t["netlist"])  # noqa: E731
    wants = [  # (label, predicate, how many)
        ("L5 board, scanned", lambda t: t["tier"] == "L5" and LY.style_name(t["style"]) == "scan", 2),
        ("L5 board, hand-drawn", lambda t: t["tier"] == "L5" and LY.style_name(t["style"]) == "sketch", 1),
        ("L5 board, KiCad-like", lambda t: t["tier"] == "L5" and LY.style_name(t["style"]) == "kicad", 1),
        ("crossing without dot (P4 = NO)", lambda t: t["skill"] == "P4" and t["answer"] == "NO", 2),
        ("P4 minimal pair: junction dot added", lambda t: t["skill"] == "P4" and t["minimal_pair_group"]
         and (t.get("mutation") or {}).get("type") == "add_dot", 1),
        ("NPN transistor LED switch", lambda t: has(t, "NPN") and t["tier"] in ("L2", "L3"), 2),
        ("op-amp", lambda t: has(t, "OPAMP"), 2),
        ("7805 regulator", lambda t: has(t, "REG"), 1),
        ("ESP32 GPIO overvoltage (D5)", lambda t: t["skill"] == "D5", 2),
        ("hand-drawn passive", lambda t: LY.style_name(t["style"]) == "sketch" and t["family"] in
         ("series", "parallel", "series_parallel", "bridge", "ladder", "switch_led"), 1),
        ("scanned passive", lambda t: LY.style_name(t["style"]) == "scan" and t["tier"] in ("L1", "L2", "L3", "L4")
         and not t["spec"].get("module"), 1),
        ("layout twin", lambda t: t["twin_group"] and t["variant"] != "L0", 1),
        ("design review fault (D2/D3)", lambda t: t["skill"] in ("D2", "D3") and t["answer"], 1),
        ("bridge / ladder", lambda t: t["family"] in ("bridge", "ladder"), 1),
        ("L1 simple", lambda t: t["tier"] == "L1", 1),
    ]
    for label, pred, k in wants:
        got = 0
        for t in tasks:
            if got >= k or len(chosen) >= a.k:
                break
            if t["image_sha256"] not in seen and pred(t):
                chosen.append((t, label)); seen.add(t["image_sha256"]); got += 1
    lines = ["# Sample images", "", "| File | Task | Tier | Family | Why chosen | Question (short) | Answer |",
             "|---|---|---|---|---|---|---|"]
    for t, why in chosen:
        fn = f"{t['task_id']}.png"
        shutil.copyfile(os.path.join(a.tasks, t["task_id"], "image.png"), os.path.join(a.out, fn))
        q = t["question"].split("?")[0][:80] + "?"
        lines.append(f"| ![]({fn}) | {t['task_id']} | {t['tier']} | {t['family']} | {why} | {q} | {t['answer_display']} |")
    with open(os.path.join(a.out, "README.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(lines) + "\n")
    print(f"wrote {len(chosen)} samples to {a.out}")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--out", default="validation")
    ap.add_argument("--skip-regen", action="store_true")
    ap.add_argument("--solver-study", type=int, default=0)
    a = ap.parse_args(argv)
    r = run(a.tasks, a.out, regen=not a.skip_regen, solver_study=a.solver_study)
    return 0 if r["all_passed"] else 1


if __name__ == "__main__":
    main()
