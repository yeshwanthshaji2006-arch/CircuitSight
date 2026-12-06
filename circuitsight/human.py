"""Human baseline: a fixed, seeded 40-task set answered in the web app's Human mode.

    python -m circuitsight human-set          # (re)write results/human_set.json from tasks/

The Human mode page shows each image + question, collects free-text answers and downloads
`human_<name>_<date>.json`; put that file in results/human/. `report` grades every file there with the
same checker as the models (rows of the pseudo-model "human"). With no files the report shows
the human baseline as "pending" - nothing is invented.

Answer file format (also accepted: a plain list of the "answers" entries):
    {"annotator": "anon-1", "answers": [{"task_id": "c0001-L0-P1", "raw": "3", "seconds": 21.4}, ...]}
"""
from __future__ import annotations

import argparse
import json
import os
import random
from collections import defaultdict

from .checker import grade

HUMAN_N = 40


def human_set(tasks, n=HUMAN_N, seed=42):
    """Seeded set of n base-drawing tasks, as equal per skill as n allows, spread over tiers."""
    by = defaultdict(list)
    for t in tasks:
        if t["variant"] == "L0":
            by[t["skill"]].append(t)
    skills = sorted(by)
    rng = random.Random(f"human-set|{seed}")
    for sk in skills:
        by[sk].sort(key=lambda t: t["task_id"])
        rng.shuffle(by[sk])
    out, i = [], 0
    while len(out) < n and any(by.values()):
        sk = skills[i % len(skills)]
        if by[sk]:
            # prefer a tier not yet used for this skill
            used = {t["tier"] for t in out if t["skill"] == sk}
            pick = next((t for t in by[sk] if t["tier"] not in used), by[sk][0])
            by[sk].remove(pick)
            out.append(pick)
        i += 1
    return sorted(out, key=lambda t: t["task_id"])


def load_answers(results_dir="results"):
    """All answer files in results/human/ -> list of (annotator, entry)."""
    d = os.path.join(results_dir, "human")
    out = []
    if not os.path.isdir(d):
        return out
    for fn in sorted(os.listdir(d)):
        if not fn.endswith(".json"):
            continue
        with open(os.path.join(d, fn), encoding="utf-8") as f:
            try:
                data = json.load(f)
            except ValueError:
                continue
        entries = data.get("answers", []) if isinstance(data, dict) else data
        who = (data.get("annotator") if isinstance(data, dict) else None) or fn[:-5]
        for e in entries:
            if isinstance(e, dict) and e.get("task_id") and e.get("raw") is not None:
                out.append((who, e))
    return out


def human_rows(tmap, results_dir="results"):
    """Grade every human answer with the model checker. Returns rows shaped like evaluate._row."""
    rows = []
    for who, e in load_answers(results_dir):
        t = tmap.get(e["task_id"])
        if not t:
            continue
        g = grade(t, str(e["raw"]))
        rows.append({"task_id": t["task_id"], "model": "human", "model_id": who, "provider": "human",
                     "raw": str(e["raw"]), "error": None, "parsed": g["parsed"], "parse_ok": g["parse_ok"],
                     "correct": g["correct"], "note": g["note"], "latency_s": e.get("seconds"), "cached": False})
    return rows


def write_set(tasks_dir="tasks", results_dir="results", n=HUMAN_N, seed=42):
    from .validate import load_tasks
    s = human_set(load_tasks(tasks_dir), n, seed)
    os.makedirs(results_dir, exist_ok=True)
    p = os.path.join(results_dir, "human_set.json")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        json.dump({"seed": seed, "n": len(s), "task_ids": [t["task_id"] for t in s]}, f, indent=1)
    return p, s


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--results", default="results")
    ap.add_argument("--n", type=int, default=HUMAN_N)
    ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args(argv)
    p, s = write_set(a.tasks, a.results, a.n, a.seed)
    print(f"wrote {p}: {len(s)} tasks, skills {sorted({t['skill'] for t in s})}")


if __name__ == "__main__":
    main()
