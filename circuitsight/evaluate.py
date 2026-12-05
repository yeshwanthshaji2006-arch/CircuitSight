"""Run models on the tasks, cache every response on disk, grade with checker.py.

    python -m circuitsight evaluate --models all [--limit 30] [--text-only [--sample 100]] [--offline]

* Responses are cached in results/cache/<model>/<sha256>.json, keyed by model id + prompt version
  + question + image hash + mode. Re-runs are free and repeatable; --offline uses the cache only
  (this is how `make demo` reproduces the report without API keys).
* Models without an API key are skipped and logged (results/run_log.json).
* --text-only sends the question WITHOUT the image (leak check), on a seeded 100-task sample.
* Free-tier models carry an `rpm` in models.json: requests are sequential and throttled, 429s are
  waited out, and a daily-quota error stops that model cleanly (rerun later to resume from cache).
* Two offline baselines always run: baseline-random (chance) and baseline-prior (answers from the
  task set's answer distribution, i.e. the best any text-only guesser could do with no image).
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import random
import re
import statistics
import time
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

from . import netlist as NL
from . import providers
from .checker import grade
from .validate import load_tasks, read_png

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def load_models(path=None):
    with open(path or os.path.join(ROOT, "models.json"), encoding="utf-8") as f:
        cfg = json.load(f)
    for m in cfg["models"]:
        if m.get("id_env") and os.environ.get(m["id_env"]):
            m["id"] = os.environ[m["id_env"]]
    return cfg


def load_dotenv(path=".env"):
    """Tiny .env reader (no dependency). Existing environment variables win."""
    if not os.path.isfile(path):
        return
    with open(path, encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                v = re.split(r"\s+#", " " + v, maxsplit=1)[0].strip().strip('"').strip("'")  # drop inline comment
                if v and not v.startswith("#") and k.strip() not in os.environ:
                    os.environ[k.strip()] = v


def select_tasks(tasks, limit, seed=42):
    """Deterministic subset made of WHOLE circuits (so twin / pair groups stay complete).

    Circuits are taken in a seeded random order, so a run that stops early (limit, or a daily
    free-tier quota) is still an unbiased sample across tiers and families."""
    by_c = defaultdict(list)
    for t in tasks:
        by_c[t["circuit_id"]].append(t)
    order = sorted(by_c)
    random.Random(f"eval-order|{seed}").shuffle(order)
    out = []
    for cid in order:
        if limit and len(out) >= limit:
            break
        out.extend(by_c[cid])
    return out


def text_only_sample(tasks, k=100, seed=42):
    """Seeded random sample of k base-drawing tasks for the no-image leak check."""
    base = [t for t in tasks if t["variant"] == "L0"]
    if k <= 0 or k >= len(base):
        return base
    pick = random.Random(f"leak-sample|{seed}").sample(base, k)
    return sorted(pick, key=lambda t: t["task_id"])


def stratified_sample(tasks, n, seed=42):
    """Seeded sample with the SAME number of tasks per skill (for a model whose daily quota cannot
    cover the full set). Base drawings first; twins / pair variants only if a skill runs short."""
    by = defaultdict(list)
    for t in tasks:
        by[t["skill"]].append(t)
    k = max(1, n // max(1, len(by)))
    out = []
    for sk in sorted(by):
        rng = random.Random(f"strat|{seed}|{sk}")
        base = sorted((t for t in by[sk] if t["variant"] == "L0"), key=lambda t: t["task_id"])
        rest = sorted((t for t in by[sk] if t["variant"] != "L0"), key=lambda t: t["task_id"])
        rng.shuffle(base)
        rng.shuffle(rest)
        out.extend((base + rest)[:k])
    return sorted(out, key=lambda t: t["task_id"])


def render_key(task):
    """Hash of everything that defines the image (circuit, layout, style), not of the PNG bytes.

    PNG bytes are identical on one platform, but anti-aliasing can differ by a few pixels between
    OS builds of matplotlib/FreeType; keying on the render inputs keeps cached answers valid in Docker."""
    return hashlib.sha256(json.dumps([task["spec"], task["layout"], task["style"]], sort_keys=True).encode()).hexdigest()


def cache_key(model_id, prompt_version, task, text_only):
    s = json.dumps([model_id, prompt_version, task["question"], None if text_only else render_key(task),
                    "text-only" if text_only else "image"])
    return hashlib.sha256(s.encode()).hexdigest()


# ------------------------------------------------------------------ baselines
def baseline_random(task):
    rng = random.Random("random|" + task["task_id"])
    at, s = task["answer_type"], task["skill"]
    if at == "int":
        return str(rng.randint(0, 6))
    if at == "enum":
        return rng.choice(task["choices"])
    if at == "labelset":
        pick = [x for x in task["valid_labels"] if rng.random() < 0.5]
        return ", ".join(pick) or "NONE"
    if s == "P2":
        return str(rng.choice(NL.e12_values(100, 47000)))
    lo, hi = {"R1": (50, 100000), "R2": (0.01, 100)}.get(s, (0.01, 100))
    return f"{10 ** rng.uniform(__import__('math').log10(lo), __import__('math').log10(hi)):.4g}"


def make_prior(tasks):
    """Most common answer per question template, learned from the whole task set (upper bound
    for any guesser that cannot see the image)."""
    groups = defaultdict(list)
    for t in tasks:
        groups[template_id(t)].append(t["answer"])
    prior = {}
    for k, answers in groups.items():
        if isinstance(answers[0], float):
            vals = sorted(answers)
            prior[k] = statistics.median_low(vals)
        else:
            c = Counter(json.dumps(a) for a in answers)
            prior[k] = json.loads(c.most_common(1)[0][0])
    return prior


def template_id(t):
    k = t["question_key"]
    if t["skill"] == "P1":
        return f"P1:{k['kind']}"
    if t["skill"] == "R2":
        return f"R2:{k['quantity']}"
    return t["skill"]


def baseline_prior(task, prior):
    a = prior[template_id(task)]
    if isinstance(a, list):
        return ", ".join(a) or "NONE"
    return str(a)


# ------------------------------------------------------------------ main loop
def run_model(m, cfg, tasks, tasks_dir, out_dir, text_only, offline, workers, prior, log):
    name = m["name"] + ("__textonly" if text_only else "")
    rows = []
    if m["provider"] == "baseline":
        if text_only:
            return None
        for t in tasks:
            raw = baseline_random(t) if m["id"] == "random" else baseline_prior(t, prior)
            rows.append(_row(m, t, {"raw": raw, "error": None, "latency_s": 0, "attempts": 0, "cached": False}))
        return _write(rows, out_dir, name)
    key = os.environ.get(m["key_env"] or "", "")
    cache_dir = os.path.join(out_dir, "cache", m["name"])
    os.makedirs(cache_dir, exist_ok=True)
    stats = Counter()
    limiter = providers.RateLimiter(m["rpm"]) if m.get("rpm") else None
    stop = {"reason": None}
    t_start = time.time()

    def one(t):
        ck = cache_key(m["id"], cfg["prompt_version"], t, text_only)
        cp = os.path.join(cache_dir, ck + ".json")
        if os.path.isfile(cp):
            with open(cp, encoding="utf-8") as f:
                rec = json.load(f)
            if rec.get("raw") is not None:
                stats["cache_hit"] += 1
                return _row(m, t, {**rec, "cached": True})
        if offline or not key:
            stats["skipped_no_cache"] += 1
            return None
        if stop["reason"]:
            stats["not_run_quota"] += 1
            return None
        png = None if text_only else read_png(tasks_dir, t)
        try:
            rec = providers.call(m["provider"], m["id"], key, t["question"], png, limiter=limiter)
        except providers.QuotaExhausted as exc:
            stop["reason"] = str(exc)
            stats["not_run_quota"] += 1
            log(f"  {name}: QUOTA EXHAUSTED -> stopping this model; rerun later to resume from cache. ({exc})")
            return None
        rec.update({"model_id": m["id"], "task_id": t["task_id"], "mode": "text-only" if text_only else "image",
                    "prompt_version": cfg["prompt_version"]})
        stats["api_call"] += 1
        if rec["raw"] is not None:
            with open(cp, "w", encoding="utf-8", newline="\n") as f:
                json.dump(rec, f, indent=1, ensure_ascii=False)
        else:
            stats["api_error"] += 1
        if stats["api_call"] % 25 == 0:
            rate = stats["api_call"] / max(1e-9, time.time() - t_start) * 60
            log(f"  {name}: {stats['api_call']} calls, {stats['cache_hit']} cached, {stats['api_error']} errors "
                f"({rate:.1f}/min)")
        return _row(m, t, {**rec, "cached": False})

    if limiter:  # rate-limited free tier: strictly sequential, throttled
        results = [one(t) for t in tasks]
    else:
        with ThreadPoolExecutor(max_workers=workers) as ex:
            results = list(ex.map(one, tasks))
    rows = [r for r in results if r is not None]
    log(f"  {name}: {len(rows)}/{len(tasks)} rows ({dict(stats)})")
    status = "complete" if len(rows) == len(tasks) else ("quota_exhausted" if stop["reason"] else "partial")
    if not rows:
        return {"model": name, "rows": 0, "stats": dict(stats), "status": status, "stop_reason": stop["reason"]}
    out = _write(rows, out_dir, name)
    out.update({"stats": dict(stats), "status": status, "stop_reason": stop["reason"]})
    return out


def _row(m, t, rec):
    g = grade(t, rec["raw"]) if rec.get("raw") is not None else {"parsed": None, "parse_ok": False,
                                                                  "correct": False, "note": "api-error"}
    return {"task_id": t["task_id"], "model": m["name"], "model_id": m["id"], "provider": m["provider"],
            "raw": rec.get("raw"), "error": rec.get("error"), "parsed": g["parsed"], "parse_ok": g["parse_ok"],
            "correct": g["correct"], "note": g["note"], "latency_s": rec.get("latency_s"),
            "cached": rec.get("cached", False)}


def _write(rows, out_dir, name):
    rows.sort(key=lambda r: r["task_id"])
    os.makedirs(os.path.join(out_dir, "raw"), exist_ok=True)
    p = os.path.join(out_dir, "raw", f"{name}.jsonl")
    with open(p, "w", encoding="utf-8", newline="\n") as f:
        for r in rows:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    acc = sum(r["correct"] for r in rows) / len(rows)
    return {"model": name, "rows": len(rows), "accuracy": round(acc, 4), "file": p}


def run(tasks_dir="tasks", out_dir="results", models="all", limit=0, text_only=False, offline=False,
        workers=4, sample=100, stratified=0, log=print):
    load_dotenv()
    cfg = load_models()
    all_tasks = load_tasks(tasks_dir)
    if text_only:
        tasks = text_only_sample(all_tasks, sample)
        selection = f"text-only seeded sample of {len(tasks)} base drawings"
    elif stratified:
        tasks = stratified_sample(all_tasks, stratified)
        selection = f"seeded stratified sample, {len(tasks)} tasks, equal per skill"
    else:
        tasks = select_tasks(all_tasks, limit)
        selection = "full benchmark" if not limit else f"first ~{limit} tasks (whole circuits, seeded order)"
    if text_only and limit:
        tasks = tasks[:limit]
    prior = make_prior(all_tasks)
    wanted = None if models == "all" else set(models.split(","))
    run_log = {"time": time.strftime("%Y-%m-%d %H:%M:%S"), "tasks": len(tasks), "text_only": text_only,
               "offline": offline, "selection": selection, "models": []}
    log(f"evaluating {len(tasks)} tasks ({'TEXT ONLY, seeded sample of base drawings' if text_only else 'with images'}"
        f"{', offline/cache only' if offline else ''})")
    todo = []
    for m in cfg["models"]:
        if wanted and m["name"] not in wanted:
            continue
        if m.get("enabled") is False:
            continue
        if m["provider"] != "baseline" and not os.environ.get(m["key_env"]) and not offline:
            has_cache = os.path.isdir(os.path.join(out_dir, "cache", m["name"]))
            note = "optional" if m.get("optional") else "required"
            log(f"  {m['name']}: {m['key_env']} not set ({note}) -> {'using cache only' if has_cache else 'SKIPPED'}")
            run_log["models"].append({"model": m["name"], "status": f"no key ({m['key_env']})",
                                      "optional": bool(m.get("optional")), "cache_only": has_cache})
            if not has_cache:
                continue
        if m.get("rpm") and not offline and os.environ.get(m.get("key_env") or ""):
            log(f"  {m['name']}: throttled to {m['rpm']} requests/min "
                f"(~{len(tasks) / m['rpm']:.0f} min if nothing is cached)")
        todo.append(m)
    # each model in its own thread so free-tier throttling of one does not hold up the others
    results = {}
    with ThreadPoolExecutor(max_workers=max(1, len(todo))) as ex:
        futs = {m["name"]: ex.submit(run_model, m, cfg, tasks, tasks_dir, out_dir, text_only, offline, workers,
                                     prior, log) for m in todo}
        for name, fu in futs.items():
            results[name] = fu.result()
    for m in todo:
        if results.get(m["name"]):
            run_log["models"].append({**results[m["name"]], "selection": selection, "time": run_log["time"]})
    os.makedirs(out_dir, exist_ok=True)
    # merge with earlier runs: one entry per model, the latest run of that model wins
    path = os.path.join(out_dir, "run_log_textonly.json" if text_only else "run_log.json")
    merged = {}
    if os.path.isfile(path):
        with open(path, encoding="utf-8") as f:
            try:
                merged = {e["model"]: e for e in json.load(f).get("models", []) if "model" in e}
            except (ValueError, AttributeError):
                merged = {}
    for e in run_log["models"]:
        merged[e["model"]] = e
    out = {**run_log, "models": [merged[k] for k in sorted(merged)]}
    with open(path, "w", encoding="utf-8", newline="\n") as f:
        json.dump(out, f, indent=1)
    return run_log


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--out", default="results")
    ap.add_argument("--models", default="all", help="'all' or comma-separated names from models.json")
    ap.add_argument("--limit", "--n", type=int, default=0,
                    help="evaluate only ~N tasks (whole circuits, seeded random order)")
    ap.add_argument("--text-only", action="store_true", help="leak check: send questions without images")
    ap.add_argument("--sample", type=int, default=100,
                    help="text-only: seeded random sample size of base-drawing tasks (0 = all)")
    ap.add_argument("--stratified", type=int, default=0,
                    help="evaluate a seeded sample of ~N tasks with an equal number per skill (quota-limited models)")
    ap.add_argument("--offline", action="store_true", help="never call APIs; use cached responses only")
    ap.add_argument("--workers", type=int, default=4, help="parallel requests for models WITHOUT an rpm limit")
    a = ap.parse_args(argv)
    run(a.tasks, a.out, a.models, a.limit, a.text_only, a.offline, a.workers, a.sample, a.stratified)


if __name__ == "__main__":
    main()
