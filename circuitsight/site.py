"""Build the CircuitSight web app as a static site (no server, works from file:// and any static host).

    python -m circuitsight site            # -> site/index.html (+ site/data.js, site/img/, site/fig/)

Pages (hash routes): Home, Generate, Explore, Task detail, Results, Failure gallery, Human mode, Method.
Everything the pages show comes from tasks/, results/ and validation/ - the site invents no numbers.
Human mode stores progress in the browser and downloads an answer file for results/human/.
"""
from __future__ import annotations

import argparse
import glob
import json
import os
import re
import shutil

from . import questions as Q
from .human import human_set
from .layouts import style_name
from .report import error_tag, is_image_model, load_rows, regrade
from .validate import load_tasks

ASSETS = os.path.join(os.path.dirname(os.path.abspath(__file__)), "site_assets")
STYLE_LABEL = {"clean": "Clean", "kicad": "KiCad-like", "sketch": "Hand-drawn", "scan": "Scanned"}
VARIANT_LABEL = {"L0": "Original drawing", "L1": "Redrawn (layout twin 1)", "L2": "Redrawn (layout twin 2)",
                 "M1": "One-change variant (minimal pair)"}
FAMILY_LABEL = {"series": "Series", "parallel": "Parallel", "series_parallel": "Series-parallel", "bridge": "Bridge",
                "ladder": "Ladder", "switch_led": "Switch + LEDs", "gpio": "ESP32 GPIO divider",
                "npn_led": "Transistor LED switch", "opamp": "Op-amp amplifier", "regulator": "7805 regulator",
                "board": "Mixed board"}


def split_question(q):
    """-> (main question, assumptions boilerplate, answer-format line)."""
    fmt = ""
    m = re.search(r"\s(Answer with .*)$", q, re.S)
    if m:
        fmt, q = m.group(1).strip(), q[:m.start()].strip()
    m = re.search(r"\s((?:Assume|Treat a closed switch) .*)$", q, re.S)
    boiler = ""
    if m:
        boiler, q = m.group(1).strip(), q[:m.start()].strip()
    return q, boiler, fmt


def _circuit_no(cid):
    return int(cid.lstrip("c"))


def build(tasks_dir="tasks", results_dir="results", validation_dir="validation", out="site", log=print):
    tasks = load_tasks(tasks_dir)
    tmap = {t["task_id"]: t for t in tasks}
    if os.path.isdir(out):
        shutil.rmtree(out)
    os.makedirs(os.path.join(out, "img"))
    os.makedirs(os.path.join(out, "fig"))

    # ---- model answers per task
    rows = regrade(load_rows(results_dir), tmap)
    answers, model_names = {}, []
    for name in sorted(rows):
        if name.startswith("baseline") or not is_image_model(name):
            continue
        model_names.append(name)
        for r in rows[name]:
            t = tmap.get(r["task_id"])
            if not t or r.get("raw") is None:
                continue
            answers.setdefault(r["task_id"], []).append(
                {"m": name, "raw": (r["raw"] or "").strip()[-400:], "ok": bool(r["correct"]),
                 "parsed": r.get("parsed"), "tag": error_tag(t, r)})

    # ---- tasks
    out_tasks, seen_img = [], set()
    for t in tasks:
        sha = t["image_sha256"][:16]
        if sha not in seen_img:
            shutil.copyfile(os.path.join(tasks_dir, t["task_id"], "image.png"), os.path.join(out, "img", sha + ".png"))
            seen_img.add(sha)
        main, boiler, fmt = split_question(t["question"])
        st = style_name(t["style"])
        out_tasks.append({
            "id": t["task_id"], "c": _circuit_no(t["circuit_id"]), "skill": t["skill"],
            "skill_name": Q.SKILLS[t["skill"]][0].replace("_", " "), "cat": t["category"], "tier": t["tier"],
            "family": FAMILY_LABEL.get(t["family"], t["family"]), "style": st, "style_label": STYLE_LABEL.get(st, st),
            "netlabels": bool(t["style"].get("netlabels")), "variant": VARIANT_LABEL.get(t["variant"], t["variant"]),
            "v": t["variant"], "s": Q.short_question(t["question_key"]), "q": main, "boiler": boiler, "fmt": fmt,
            "full": t["question"],
            "a": t["answer_display"], "unit": t.get("unit") or "", "img": f"img/{sha}.png",
            "parts": sum(1 for e in t["netlist"] if e["kind"] != "V"),
            "twin": t.get("twin_group"), "pair": t.get("minimal_pair_group"), "role": t.get("minimal_pair_role"),
            "mutation": t.get("mutation"), "answers": answers.get(t["task_id"], []),
            "agree": bool((t.get("solver_evidence") or {}).get("solvers_agree", True)),
        })

    # ---- results / validation / figures
    summary = _read_json(os.path.join(results_dir, "summary.json"))
    for p in sorted(glob.glob(os.path.join(results_dir, "figures", "*.png"))):
        shutil.copyfile(p, os.path.join(out, "fig", os.path.basename(p)))
    figs = sorted(os.path.basename(p) for p in glob.glob(os.path.join(out, "fig", "*.png")))
    # switch legibility audit (tools/switch_audit.py): its verdict and images go on the Method page
    audit = _read_json(os.path.join(validation_dir, "switch_audit", "audit.json"))
    if audit:
        os.makedirs(os.path.join(out, "audit"))
        for p in sorted(glob.glob(os.path.join(validation_dir, "switch_audit", "*.png"))):
            shutil.copyfile(p, os.path.join(out, "audit", os.path.basename(p)))
        audit = {k: audit.get(k) for k in ("pass", "renderings", "open_gap_px_min", "open_gap_px_max", "rule",
                                            "context_examples", "before")}
        audit["images"] = sorted(os.path.basename(p) for p in glob.glob(os.path.join(out, "audit", "*.png")))
    data = {
        "tasks": out_tasks,
        "skills": {k: {"name": v[0].replace("_", " "), "cat": v[1]} for k, v in Q.SKILLS.items()},
        "models": model_names,
        "summary": _slim_summary(summary),
        "generation": _read_json(os.path.join(validation_dir, "generation_report.json")),
        "validation": _read_json(os.path.join(validation_dir, "validation_report.json")),
        "mutation": _read_json(os.path.join(validation_dir, "mutation_report.json")),
        "solver": _read_json(os.path.join(validation_dir, "solver_agreement.json")),
        "human_set": [t["task_id"] for t in human_set(tasks)],
        "figures": figs,
        "switch_audit": audit,
        "models_check": _read_json(os.path.join(results_dir, "models_check.json")),
    }
    with open(os.path.join(out, "data.js"), "w", encoding="utf-8", newline="\n") as f:
        f.write("window.CS = ")
        json.dump(data, f, ensure_ascii=False, separators=(",", ":"))
        f.write(";\n")
    for fn in ("index.html", "app.js", "style.css"):
        shutil.copyfile(os.path.join(ASSETS, fn), os.path.join(out, fn))
    log(f"site: {len(out_tasks)} tasks, {len(seen_img)} images, {len(figs)} figures, "
        f"{len(model_names)} models -> {os.path.abspath(os.path.join(out, 'index.html'))}")
    return os.path.join(out, "index.html")


def _read_json(p):
    if not os.path.isfile(p):
        return None
    with open(p, encoding="utf-8") as f:
        try:
            return json.load(f)
        except ValueError:
            return None


def _slim_summary(s):
    if not s:
        return None
    keep = ("overall", "by_category", "by_skill", "by_tier", "by_style", "gap", "design_review", "minimal_pair",
            "layout_consistency", "perception_reasoning", "format_failure_rate", "parse_failures", "api_errors",
            "error_taxonomy")
    return {"tasks": s.get("tasks"), "models": {k: {x: v.get(x) for x in keep} for k, v in s.get("models", {}).items()},
            "netlist_control": s.get("netlist_control"), "human": s.get("human"), "coverage": s.get("coverage"),
            "leak_pooled": s.get("leak_pooled"), "switch_symbol_comparison": s.get("switch_symbol_comparison")}


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--results", default="results")
    ap.add_argument("--validation", default="validation")
    ap.add_argument("--out", default="site")
    a = ap.parse_args(argv)
    build(a.tasks, a.results, a.validation, a.out)


if __name__ == "__main__":
    main()
