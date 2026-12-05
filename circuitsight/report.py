"""Metrics, confidence intervals, figures, error gallery and the numbers behind FINDINGS.md.

    python -m circuitsight report [--tasks tasks] [--results results]

Outputs:
  results/summary.json           every headline number (FINDINGS may only cite numbers from here)
  results/per_task.csv           one row per task x model
  results/figures/*.png          accuracy by skill / tier, perception->reasoning gap, consistency
  results/error_gallery.md       failure cases with image, question, reference and model answer
  docs/FINDINGS_NUMBERS.md       auto-generated tables (regenerated every run)
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import random
import shutil
import textwrap
from collections import Counter, defaultdict

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

from . import questions as Q  # noqa: E402
from .evaluate import load_models, template_id  # noqa: E402
from .validate import load_tasks  # noqa: E402

# validated categorical palette (dataviz reference instance), assigned by models.json order
SERIES = ["#257de0", "#f47230", "#00b894", "#f2a600", "#ee7fac", "#008a17", "#6a4ce2", "#ec4647"]
TEXT, TEXT2, GRID = "#191919", "#666666", "#e6e6e6"
SKILL_ORDER = ["P1", "P2", "P3", "R1", "R2", "R3", "R4"]
TIER_ORDER = ["L1", "L2", "L3", "L4"]


# ------------------------------------------------------------------ stats helpers
def bootstrap_ci(values, iters=2000, seed=0):
    if not values:
        return [None, None]
    rng = random.Random(seed)
    n = len(values)
    means = sorted(sum(values[rng.randrange(n)] for _ in range(n)) / n for _ in range(iters))
    return [round(means[int(0.025 * iters)], 4), round(means[int(0.975 * iters) - 1], 4)]


def acc_block(rows, ci=False):
    v = [1 if r["correct"] else 0 for r in rows]
    out = {"n": len(v), "accuracy": round(sum(v) / len(v), 4) if v else None}
    if ci:
        out["ci95"] = bootstrap_ci(v)
    return out


def same_answer(task, a, b):
    if a is None or b is None:
        return False
    if task["answer_type"] == "float":
        tol = task["tolerance"]
        return abs(a - b) <= max(tol["abs"], tol["rel"] * abs(task["answer"]))
    if task["answer_type"] == "labelset":
        return set(a) == set(b)
    return a == b


# ------------------------------------------------------------------ error taxonomy
def error_tag(task, row):
    if row["correct"]:
        return ""
    if row.get("error") and row.get("raw") is None:
        return "api_error"
    if not row["parse_ok"]:
        return "format_failure"
    s, p = task["skill"], row["parsed"]
    cf = task.get("counterfactuals") or {}

    def near(x, y):
        return same_answer(task, x, y)

    if s == "P1":
        return "miscount"
    if s == "P2":
        a = task["answer"]
        if p and any(abs(p - a * f) <= 1e-6 * a for f in (10, 0.1, 1000, 0.001)):
            return "misread_value_decade"
        return "misread_value"
    if s == "P3":
        return "wrong_topology"
    for tag in ("ignored_switch", "missed_orientation", "used_distractor", "misread_value"):
        if any(near(p, alt) for alt in cf.get(tag, [])):
            return tag
    if s in ("R1", "R2"):
        a = task["answer"]
        if a and abs(p - a) <= 0.15 * abs(a):
            return "arithmetic_slip"
        return "wrong_reasoning"
    if s == "R3":
        return "wrong_led_set"
    if s == "R4":
        return "missed_orientation" if (task["answer"] and not p) else "false_reversed_alarm"
    return "other"


# ------------------------------------------------------------------ loading
def load_rows(results_dir):
    rows = defaultdict(list)
    raw_dir = os.path.join(results_dir, "raw")
    if not os.path.isdir(raw_dir):
        return rows
    for fn in sorted(os.listdir(raw_dir)):
        if fn.endswith(".jsonl"):
            with open(os.path.join(raw_dir, fn), encoding="utf-8") as f:
                for line in f:
                    r = json.loads(line)
                    rows[fn[:-6]].append(r)
    return rows


# ------------------------------------------------------------------ metrics
def model_metrics(rows, tmap):
    rows = [r for r in rows if r["task_id"] in tmap]
    m = {"overall": acc_block(rows, ci=True)}
    for key, order in (("skill", SKILL_ORDER), ("tier", TIER_ORDER)):
        m[f"by_{key}"] = {k: acc_block([r for r in rows if tmap[r["task_id"]][key] == k], ci=True)
                          for k in order if any(tmap[r["task_id"]][key] == k for r in rows)}
    m["by_category"] = {c: acc_block([r for r in rows if tmap[r["task_id"]]["category"] == c], ci=True)
                        for c in ("perception", "reasoning")}
    m["by_family"] = {f: acc_block([r for r in rows if tmap[r["task_id"]]["family"] == f])
                      for f in sorted({tmap[r["task_id"]]["family"] for r in rows})}
    m["by_style"] = {s: acc_block([r for r in rows if _style(tmap[r["task_id"]]) == s])
                     for s in ("clean", "sketch", "scan")}
    m["format_failure_rate"] = round(sum(not r["parse_ok"] for r in rows) / max(1, len(rows)), 4)
    m["api_errors"] = sum(1 for r in rows if r.get("error") and r.get("raw") is None)

    by_id = {r["task_id"]: r for r in rows}
    # perception -> reasoning gap (same image)
    given_ok, given_bad = [], []
    for r in rows:
        t = tmap[r["task_id"]]
        pp = t.get("perception_partner")
        if t["category"] == "reasoning" and pp and pp in by_id:
            (given_ok if by_id[pp]["correct"] else given_bad).append(1 if r["correct"] else 0)
    m["perception_reasoning"] = {
        "reasoning_acc_when_perception_correct": _mean(given_ok), "n_perception_correct": len(given_ok),
        "reasoning_acc_when_perception_wrong": _mean(given_bad), "n_perception_wrong": len(given_bad),
        "ci95_when_correct": bootstrap_ci(given_ok), "ci95_when_wrong": bootstrap_ci(given_bad)}
    # layout consistency
    groups = defaultdict(list)
    for r in rows:
        g = tmap[r["task_id"]]["twin_group"]
        if g:
            groups[g].append(r)
    cons = allc = n = 0
    for g, rs in groups.items():
        if len(rs) < 2:
            continue
        n += 1
        t0 = tmap[rs[0]["task_id"]]
        cons += all(same_answer(t0, rs[0]["parsed"], x["parsed"]) for x in rs[1:])
        allc += all(x["correct"] for x in rs)
    m["layout_consistency"] = {"groups": n, "consistent": round(cons / n, 4) if n else None,
                               "all_correct": round(allc / n, 4) if n else None}
    # minimal-pair sensitivity
    pairs = defaultdict(list)
    for r in rows:
        g = tmap[r["task_id"]]["minimal_pair_group"]
        if g:
            pairs[g].append(r)
    changed = both = n = 0
    for g, rs in pairs.items():
        if len(rs) != 2:
            continue
        n += 1
        t0 = tmap[rs[0]["task_id"]]
        changed += not same_answer(t0, rs[0]["parsed"], rs[1]["parsed"])
        both += rs[0]["correct"] and rs[1]["correct"]
    m["minimal_pair"] = {"pairs": n, "answer_changed": round(changed / n, 4) if n else None,
                         "both_correct": round(both / n, 4) if n else None}
    tags = Counter(error_tag(tmap[r["task_id"]], r) for r in rows if not r["correct"])
    m["error_taxonomy"] = dict(tags.most_common())
    return m


def _style(t):
    return "sketch" if t["style"]["sketch"] else ("scan" if t["style"]["scan"] else "clean")


def _mean(v):
    return round(sum(v) / len(v), 4) if v else None


def leak_check(all_rows, tmap):
    """Per question template: can it be answered WITHOUT the image?

    Counted on base drawings only (variant L0): layout twins repeat the same question by design, so
    including them would count one question up to three times."""
    tmap = {k: t for k, t in tmap.items() if t["variant"] == "L0"}
    tmpl = sorted({template_id(t) for t in tmap.values()})
    out = {}
    text_models = [k for k in all_rows if k.endswith("__textonly")] + [k for k in ("baseline-prior",) if k in all_rows]
    chance = {tp: _mean([1 if r["correct"] else 0 for r in all_rows.get("baseline-random", [])
                         if r["task_id"] in tmap and template_id(tmap[r["task_id"]]) == tp]) for tp in tmpl}
    for tp in tmpl:
        entry = {"chance(baseline-random)": chance[tp]}
        worst = 0.0
        for k in text_models:
            v = [1 if r["correct"] else 0 for r in all_rows[k]
                 if r["task_id"] in tmap and template_id(tmap[r["task_id"]]) == tp]
            if v:
                entry[k] = _mean(v)
                worst = max(worst, entry[k])
        entry["n"] = sum(1 for t in tmap.values() if template_id(t) == tp)
        entry["leaky"] = bool(entry["n"] >= 10 and worst >= 0.5 and worst >= (chance[tp] or 0) + 0.2)
        entry["judged"] = entry["n"] >= 10
        out[tp] = entry
    return out


# ------------------------------------------------------------------ figures
def _ax_style(ax, title, ylabel="Accuracy"):
    ax.set_title(title, loc="left", fontsize=12, color=TEXT, pad=10)
    ax.set_ylabel(ylabel, color=TEXT2)
    ax.set_ylim(0, 1.05)
    ax.grid(axis="y", color=GRID, linewidth=0.8)
    ax.set_axisbelow(True)
    for s in ("top", "right", "left"):
        ax.spines[s].set_visible(False)
    ax.spines["bottom"].set_color("#bbbbbb")
    ax.tick_params(colors=TEXT2, length=0)


def grouped_bars(path, title, cats, labels, series, colors, err=None):
    fig, ax = plt.subplots(figsize=(10.5, 4.6), dpi=120)
    k = len(series)
    w = 0.8 / max(1, k)
    for i, (name, vals) in enumerate(series.items()):
        xs = [j + (i - (k - 1) / 2) * w for j in range(len(cats))]
        ys = [v if v is not None else 0 for v in vals]
        ax.bar(xs, ys, width=w * 0.92, color=colors[name], label=name, edgecolor="white", linewidth=1)
        if err and err.get(name):
            lo = [max(0, y - e[0]) if e[0] is not None else 0 for y, e in zip(ys, err[name])]
            hi = [max(0, e[1] - y) if e[1] is not None else 0 for y, e in zip(ys, err[name])]
            ax.errorbar(xs, ys, yerr=[lo, hi], fmt="none", ecolor="#555555", elinewidth=0.8, capsize=2)
    ax.set_xticks(range(len(cats)))
    ax.set_xticklabels(labels, color=TEXT)
    _ax_style(ax, title)
    ax.legend(frameon=False, fontsize=9, ncol=min(4, k), loc="upper right", bbox_to_anchor=(1, 1.16))
    fig.tight_layout()
    fig.savefig(path, metadata={"Software": None})
    plt.close(fig)


def figures(summary, colors, fig_dir):
    os.makedirs(fig_dir, exist_ok=True)
    models = [m for m in summary["models"] if not m.endswith("__textonly")]
    S = summary["models"]
    skills = [s for s in SKILL_ORDER if any(s in S[m]["by_skill"] for m in models)]
    grouped_bars(os.path.join(fig_dir, "accuracy_by_skill.png"), "Accuracy by skill (95% bootstrap CI)",
                 skills, [f"{s}\n" + textwrap.fill(Q.SKILLS[s][0].replace('_', ' '), 11) for s in skills],
                 {m: [S[m]["by_skill"].get(s, {}).get("accuracy") for s in skills] for m in models}, colors,
                 {m: [S[m]["by_skill"].get(s, {}).get("ci95", [None, None]) for s in skills] for m in models})
    tiers = [t for t in TIER_ORDER if any(t in S[m]["by_tier"] for m in models)]
    grouped_bars(os.path.join(fig_dir, "accuracy_by_tier.png"), "Accuracy by difficulty tier (95% bootstrap CI)",
                 tiers, [f"{t}\n{lab}" for t, lab in zip(tiers, ["2-3 parts", "4-5 parts", "6-8 parts", "9-12 parts"])],
                 {m: [S[m]["by_tier"].get(t, {}).get("accuracy") for t in tiers] for m in models}, colors,
                 {m: [S[m]["by_tier"].get(t, {}).get("ci95", [None, None]) for t in tiers] for m in models})
    grouped_bars(os.path.join(fig_dir, "perception_reasoning_gap.png"),
                 "Reasoning accuracy, split by whether the same-image perception question was right",
                 [0, 1], ["perception correct", "perception wrong"],
                 {m: [S[m]["perception_reasoning"]["reasoning_acc_when_perception_correct"],
                      S[m]["perception_reasoning"]["reasoning_acc_when_perception_wrong"]] for m in models}, colors)
    grouped_bars(os.path.join(fig_dir, "consistency_sensitivity.png"),
                 "Layout twins (same circuit, new drawing) and minimal pairs (one tiny change)",
                 [0, 1, 2, 3], ["twins: same answer", "twins: all correct", "pairs: answer changed",
                                "pairs: both correct"],
                 {m: [S[m]["layout_consistency"]["consistent"], S[m]["layout_consistency"]["all_correct"],
                      S[m]["minimal_pair"]["answer_changed"], S[m]["minimal_pair"]["both_correct"]] for m in models},
                 colors)


# ------------------------------------------------------------------ gallery / csv / md
def write_gallery(all_rows, tmap, tasks_dir, results_dir, per_model=4):
    gdir = os.path.join(results_dir, "figures", "gallery")
    if os.path.isdir(gdir):
        shutil.rmtree(gdir)
    os.makedirs(gdir)
    L = ["# Error gallery", "", "Failure cases picked automatically (one per error type where possible, "
         "frontier models first). The image is exactly what the model saw.", ""]
    for model, rows in all_rows.items():
        if model.startswith("baseline") or model.endswith("__textonly"):
            continue
        wrong = [r for r in rows if not r["correct"] and r.get("raw") is not None and r["task_id"] in tmap]
        seen_tags, picked = set(), []
        for r in wrong:
            tag = error_tag(tmap[r["task_id"]], r)
            if tag not in seen_tags:
                seen_tags.add(tag)
                picked.append((r, tag))
            if len(picked) >= per_model:
                break
        if not picked:
            continue
        L += [f"## {model}", ""]
        for r, tag in picked:
            t = tmap[r["task_id"]]
            fn = f"{model}__{t['task_id']}.png"
            shutil.copyfile(os.path.join(tasks_dir, t["task_id"], "image.png"), os.path.join(gdir, fn))
            raw = (r["raw"] or "").strip().replace("\n", " ")
            L += [f"### {t['task_id']} ({t['skill']} {t['skill_name']}, {t['tier']}) - error: `{tag}`", "",
                  f"![{t['task_id']}](figures/gallery/{fn})", "",
                  f"**Question:** {t['question']}", "",
                  f"**Reference answer:** `{t['answer_display']}` {t['unit'] or ''}  ",
                  f"**Model answer:** `{raw[:300]}`", ""]
    with open(os.path.join(results_dir, "error_gallery.md"), "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L))


def write_csv(all_rows, tmap, path):
    cols = ["task_id", "model", "skill", "category", "tier", "family", "variant", "style", "twin_group",
            "minimal_pair_group", "reference", "parsed", "correct", "parse_ok", "error_tag", "note", "raw"]
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(cols)
        for model in sorted(all_rows):
            for r in all_rows[model]:
                t = tmap.get(r["task_id"])
                if not t:
                    continue
                w.writerow([t["task_id"], model, t["skill"], t["category"], t["tier"], t["family"], t["variant"],
                            _style(t), t["twin_group"] or "", t["minimal_pair_group"] or "", t["answer_display"],
                            json.dumps(r["parsed"]), int(r["correct"]), int(r["parse_ok"]),
                            error_tag(t, r), r["note"], (r["raw"] or "").replace("\n", " ")[:400]])


def pct(x):
    return "-" if x is None else f"{x * 100:.1f}%"


def coverage_and_common(all_rows, tmap):
    """Free-tier quotas can leave models on different task subsets: report coverage and the accuracy
    of every image model on the tasks ALL of them answered (the fair head-to-head)."""
    image_models = [k for k in all_rows if not k.endswith("__textonly")]
    api_models = [k for k in image_models if not k.startswith("baseline")]
    answered = {k: {r["task_id"] for r in all_rows[k] if r.get("raw") is not None and r["task_id"] in tmap}
                for k in image_models}
    common = set.intersection(*(answered[k] for k in api_models)) if api_models else set()
    out = {"coverage": {k: {"answered": len(answered[k]), "of": len(tmap),
                            "fraction": round(len(answered[k]) / max(1, len(tmap)), 4)} for k in image_models},
           "common_subset": {"n_tasks": len(common), "models": api_models, "accuracy": {}}}
    for k in image_models:
        rows = [r for r in all_rows[k] if r["task_id"] in common]
        if rows:
            out["common_subset"]["accuracy"][k] = acc_block(rows, ci=True)
    return out


def leak_pooled(all_rows, tmap):
    """Same model, same sampled tasks, with vs without the image."""
    out = {}
    for k in all_rows:
        if not k.endswith("__textonly"):
            continue
        base = k[: -len("__textonly")]
        ids = {r["task_id"] for r in all_rows[k] if r.get("raw") is not None and r["task_id"] in tmap}
        if not ids:
            continue
        def acc(model):
            rows = [r for r in all_rows.get(model, []) if r["task_id"] in ids]
            return acc_block(rows, ci=True) if rows else None
        out[base] = {"sample_tasks": len(ids), "without_image": acc(k), "with_image": acc(base),
                     "baseline_prior": acc("baseline-prior"), "baseline_random": acc("baseline-random")}
    return out


def write_numbers_md(summary, path):
    S = summary["models"]
    models = [m for m in S if not m.endswith("__textonly")]
    L = ["# Findings - numbers (auto-generated)", "",
         "Generated by `python -m circuitsight report` from `results/summary.json`. Do not edit by hand.", "",
         f"Tasks evaluated: **{summary['tasks']}**. Models: {', '.join(models)}.", "",
         "## Coverage (free-tier quotas can stop a model early)", "",
         "| Model | Tasks answered | Share |", "|---|---|---|"]
    for m, c in summary["coverage"]["coverage"].items():
        L.append(f"| {m} | {c['answered']}/{c['of']} | {pct(c['fraction'])} |")
    cs = summary["coverage"]["common_subset"]
    L += ["", f"### Head-to-head on the {cs['n_tasks']} tasks answered by every API model", "",
          "| Model | Accuracy | 95% CI |", "|---|---|---|"]
    for m, a in cs["accuracy"].items():
        L.append(f"| {m} | {pct(a['accuracy'])} | [{pct(a['ci95'][0])}, {pct(a['ci95'][1])}] |")
    L += ["",
         "## Headline accuracy (95% bootstrap CI)", "",
         "| Model | Overall | Perception | Reasoning | Format failures | Tasks |", "|---|---|---|---|---|---|"]
    for m in models:
        o, c = S[m]["overall"], S[m]["by_category"]
        L.append(f"| {m} | {pct(o['accuracy'])} [{pct(o['ci95'][0])}, {pct(o['ci95'][1])}] | "
                 f"{pct(c['perception']['accuracy'])} | {pct(c['reasoning']['accuracy'])} | "
                 f"{pct(S[m]['format_failure_rate'])} | {o['n']} |")
    L += ["", "## Accuracy by skill", "", "| Model | " + " | ".join(SKILL_ORDER) + " |",
          "|---|" + "---|" * len(SKILL_ORDER)]
    for m in models:
        L.append(f"| {m} | " + " | ".join(pct(S[m]["by_skill"].get(s, {}).get("accuracy")) for s in SKILL_ORDER) + " |")
    L += ["", "## Accuracy by tier", "", "| Model | " + " | ".join(TIER_ORDER) + " |", "|---|" + "---|" * 4]
    for m in models:
        L.append(f"| {m} | " + " | ".join(pct(S[m]["by_tier"].get(t, {}).get("accuracy")) for t in TIER_ORDER) + " |")
    L += ["", "## Accuracy by drawing style", "", "| Model | clean | sketch | scan |", "|---|---|---|---|"]
    for m in models:
        L.append(f"| {m} | " + " | ".join(f"{pct(S[m]['by_style'][s]['accuracy'])} (n={S[m]['by_style'][s]['n']})"
                                          for s in ("clean", "sketch", "scan")) + " |")
    L += ["", "## Perception -> reasoning gap (same image)", "",
          "| Model | Reasoning acc. when perception right | when perception wrong |", "|---|---|---|"]
    for m in models:
        p = S[m]["perception_reasoning"]
        L.append(f"| {m} | {pct(p['reasoning_acc_when_perception_correct'])} (n={p['n_perception_correct']}) | "
                 f"{pct(p['reasoning_acc_when_perception_wrong'])} (n={p['n_perception_wrong']}) |")
    L += ["", "## Layout consistency and minimal-pair sensitivity", "",
          "| Model | Twin groups | Same answer across layouts | All layouts correct | Pairs | Answer changed | Both correct |",
          "|---|---|---|---|---|---|---|"]
    for m in models:
        lc, mp = S[m]["layout_consistency"], S[m]["minimal_pair"]
        L.append(f"| {m} | {lc['groups']} | {pct(lc['consistent'])} | {pct(lc['all_correct'])} | {mp['pairs']} | "
                 f"{pct(mp['answer_changed'])} | {pct(mp['both_correct'])} |")
    L += ["", "## Error taxonomy (wrong answers, auto-tagged)", ""]
    for m in models:
        L.append(f"- **{m}**: " + ", ".join(f"{k} {v}" for k, v in S[m]["error_taxonomy"].items()))
    if summary.get("leak_pooled"):
        L += ["", "## No-image leak check, pooled (seeded sample of base drawings)", "",
              "| Model | Sample | Without image | With image | baseline-prior | baseline-random |",
              "|---|---|---|---|---|---|"]
        for m, e in summary["leak_pooled"].items():
            f_ = lambda b: "-" if not b else f"{pct(b['accuracy'])} [{pct(b['ci95'][0])}, {pct(b['ci95'][1])}]"  # noqa: E731
            L.append(f"| {m} | {e['sample_tasks']} | {f_(e['without_image'])} | {f_(e['with_image'])} | "
                     f"{f_(e['baseline_prior'])} | {f_(e['baseline_random'])} |")
    L += ["", "## Text-only leak check", "",
          "Base drawings only (layout twins repeat the same question). "
          "Accuracy when the question is answered WITHOUT the image. `baseline-prior` always answers with the most "
          "common reference answer of that question template (the best possible no-image guesser); `*__textonly` "
          "rows are real models sent the question with no image. A template is flagged leaky if a no-image "
          "answerer reaches >= 50% and beats chance by >= 20 points (judged only when n >= 10).", "",
          "| Template | n | chance | no-image answerers | leaky? |", "|---|---|---|---|---|"]
    for tp, e in summary["leak_check"].items():
        others = ", ".join(f"{k}: {pct(v)}" for k, v in e.items() if k not in ("n", "leaky", "judged", "chance(baseline-random)"))
        L.append(f"| {tp} | {e['n']} | {pct(e['chance(baseline-random)'])} | {others} | {'**YES**' if e['leaky'] else ('no' if e['judged'] else 'n<10, not judged')} |")
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        f.write("\n".join(L) + "\n")


def run(tasks_dir="tasks", results_dir="results", docs_dir="docs", log=print):
    tasks = load_tasks(tasks_dir)
    tmap = {t["task_id"]: t for t in tasks}
    all_rows = load_rows(results_dir)
    if not all_rows:
        log("no results/raw/*.jsonl found - run `python -m circuitsight evaluate` first")
        return None
    cfg = load_models()
    order = [m["name"] for m in cfg["models"]]
    colors = {}
    for i, name in enumerate(order):
        colors[name] = SERIES[i % len(SERIES)]
    for k in all_rows:
        colors.setdefault(k, "#999999")
    summary = {"tasks": len(tasks), "models": {}, "evaluated_tasks": {}}
    ordered = sorted(all_rows, key=lambda k: (order.index(k.split("__")[0]) if k.split("__")[0] in order else 99, k))
    for k in ordered:
        summary["models"][k] = model_metrics(all_rows[k], tmap)
        summary["evaluated_tasks"][k] = len(all_rows[k])
    summary["leak_check"] = leak_check(all_rows, tmap)
    summary["leak_pooled"] = leak_pooled(all_rows, tmap)
    summary["coverage"] = coverage_and_common(all_rows, tmap)
    os.makedirs(results_dir, exist_ok=True)
    with open(os.path.join(results_dir, "summary.json"), "w", encoding="utf-8", newline="\n") as f:
        json.dump(summary, f, indent=1)
    write_csv(all_rows, tmap, os.path.join(results_dir, "per_task.csv"))
    figures(summary, colors, os.path.join(results_dir, "figures"))
    write_gallery(all_rows, tmap, tasks_dir, results_dir)
    os.makedirs(docs_dir, exist_ok=True)
    write_numbers_md(summary, os.path.join(docs_dir, "FINDINGS_NUMBERS.md"))
    for k in ordered:
        o = summary["models"][k]["overall"]
        log(f"  {k:28s} acc {pct(o['accuracy']):>6} CI [{pct(o['ci95'][0])}, {pct(o['ci95'][1])}]  n={o['n']}")
    leaky = [k for k, v in summary["leak_check"].items() if v["leaky"]]
    log(f"  leaky templates: {leaky or 'none'}")
    return summary


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--results", default="results")
    ap.add_argument("--docs", default="docs")
    a = ap.parse_args(argv)
    run(a.tasks, a.results, a.docs)


if __name__ == "__main__":
    main()
