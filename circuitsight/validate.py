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

from . import factory
from . import questions as Q
from . import solver_mna, solver_spice, solver_sympy
from .render import render
from .solve import compare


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
    seen, incons = {}, []
    for t in tasks:
        k = t["image_sha256"]
        if k in seen:
            continue
        png = render(t["spec"], t["layout"], t["style"])[0]
        seen[k] = png == read_png(tasks_dir, t)
        if not seen[k]:
            incons.append(t["task_id"])
    res["images_rerendered"] = len(seen)
    res["image_inconsistent"] = incons
    log(f"[3] image consistency (re-render == stored): {len(seen) - len(incons)}/{len(seen)}")

    # 4 offline answer re-derivation with both solvers
    ans_err, ab_err = [], []
    for t in tasks:
        net = t["netlist"]
        ra, rb = solver_mna.solve(net), solver_sympy.solve(net)
        if compare(ra, rb):
            ab_err.append(t["task_id"])
        key = t["question_key"]
        for r in (ra, rb):
            a = factory._round_answer(Q.answer_for(key, t["spec"], net, r))
            if not factory.answers_equal(a, t["answer"]) and not _close_enough(a, t):
                ans_err.append((t["task_id"], r["solver"], a, t["answer"]))
    res["answer_rederived_ok"] = len(tasks) - len({x[0] for x in ans_err})
    res["answer_errors"] = ans_err[:20]
    res["solver_ab_disagree"] = ab_err
    log(f"[4] answers re-derived from netlist by A and B: {res['answer_rederived_ok']}/{len(tasks)}; "
        f"A/B disagreements: {len(ab_err)}")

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
        log(f"[8] solver study: {res['solver_study']['agree']}/{solver_study} random circuits A=B")

    res["seconds"] = round(time.time() - t0, 1)
    res["all_passed"] = (not schema_err and not hash_err and not incons and not ans_err and not ab_err
                         and not twin_bad and not pair_bad
                         and (res["determinism"] == "skipped" or res["determinism"]["identical"]))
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
        f"| 4 | Answer re-derived offline by Solver A and Solver B | {r['answer_rederived_ok']}/{r['tasks']} |",
        f"| 5a | Layout twins: same answer, different image | {r['twin_groups'] - len(r['twin_bad'])}/{r['twin_groups']} groups |",
        f"| 5b | Minimal pairs: answer changes | {r['pair_groups'] - len(r['pair_bad'])}/{r['pair_groups']} pairs |",
        f"| 6 | Determinism: regenerate from seed, compare every file hash | {det_txt} |",
        f"| 7 | ngspice (Solver C) cross-check | {ng} |",
    ]
    if r.get("solver_study"):
        s = r["solver_study"]
        lines.append(f"| 8 | Solver study on fresh random circuits (A vs B) | {s['agree']}/{s['n']} agree |")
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
    chosen, seen = [], set()
    for want in ("sketch", "scan", "twin", "mp"):
        for t in tasks:
            hit = (want in ("sketch", "scan") and t["style"][want]) or (want == "twin" and t["twin_group"]) \
                or (want == "mp" and t["minimal_pair_group"])
            if hit and t["image_sha256"] not in seen and len([c for c in chosen if c[1] == want]) < 2:
                chosen.append((t, want)); seen.add(t["image_sha256"])
    by_tier = defaultdict(list)
    for t in tasks:
        by_tier[t["tier"]].append(t)
    i = 0
    while len(chosen) < a.k and any(by_tier.values()):
        tier = sorted(by_tier)[i % 4]
        i += 1
        while by_tier[tier]:
            t = by_tier[tier].pop(0)
            if t["image_sha256"] not in seen:
                chosen.append((t, tier)); seen.add(t["image_sha256"])
                break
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
