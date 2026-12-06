"""Build `tools/viewer.html`: a single offline page to browse the benchmark and the model answers.

    python -m circuitsight viewer            # writes tools/viewer.html, then open it in a browser

No server and no network: the page embeds the task metadata and model answers as JSON and loads
the PNGs from tasks/ by relative path, so it works by double-clicking the file.
"""
from __future__ import annotations

import argparse
import glob

import json
import os

from .layouts import style_name

CAT_LABEL = {"perception": "Perception", "reasoning": "Reasoning", "design": "Design review"}


def _load_tasks(tasks_dir):
    out = []
    for p in sorted(glob.glob(os.path.join(tasks_dir, "*", "task.json"))):
        with open(p, encoding="utf-8") as f:
            t = json.load(f)
        st = t["style"]
        out.append({
            "id": t["task_id"], "circuit": t["circuit_id"], "skill": t["skill"], "skill_name": t["skill_name"],
            "cat": t["category"], "tier": t["tier"], "variant": t["variant"], "family": t["family"],
            "style": style_name(st), "netlabels": bool(st.get("netlabels")),
            "q": t["question"], "a": t["answer_display"],
            "img": os.path.relpath(os.path.join(os.path.dirname(p), t["image"]), os.path.dirname(tasks_dir) or ".")
                     .replace(os.sep, "/"),
            "twin": t.get("twin_group"), "pair": t.get("minimal_pair_group"),
            "pair_role": t.get("minimal_pair_role"), "mutation": t.get("mutation"),
            "sha": t["image_sha256"][:12],
        })
    return out


def _load_results(results_dir):
    res, models = {}, {}
    for p in sorted(glob.glob(os.path.join(results_dir, "raw", "*.jsonl"))):
        name = os.path.basename(p)[:-6]
        if name.startswith("baseline") or name.endswith("__textonly"):
            continue
        n = ok = err = 0
        with open(p, encoding="utf-8") as f:
            for line in f:
                if not line.strip():
                    continue
                r = json.loads(line)
                if r.get("error"):
                    err += 1
                    continue
                n += 1
                ok += bool(r.get("correct"))
                res.setdefault(r["task_id"], []).append(
                    {"m": name, "raw": (r.get("raw") or "")[:600], "ok": bool(r.get("correct"))})
        if n:
            models[name] = {"answered": n, "correct": ok, "errors": err}
    return res, models


def _validation(validation_dir):
    path = os.path.join(validation_dir, "validation_report.json")
    if not os.path.isfile(path):
        return None
    with open(path, encoding="utf-8") as f:
        v = json.load(f)
    det = v.get("determinism")
    return {
        "tasks": v.get("tasks"), "schema": v.get("schema_valid"), "images": v.get("images_rerendered"),
        "rederived": v.get("answer_rederived_ok"), "twins": v.get("twin_groups"), "pairs": v.get("pair_groups"),
        "deterministic": det.get("identical") if isinstance(det, dict) else None,
        "digest": det.get("digest", "")[:16] if isinstance(det, dict) else "",
        "passed": v.get("all_passed"),
    }


def build(tasks_dir="tasks", results_dir="results", validation_dir="validation", out="tools/viewer.html"):
    tasks = _load_tasks(tasks_dir)
    root = os.path.dirname(tasks_dir) or "."
    out_dir = os.path.dirname(out) or "."
    os.makedirs(out_dir, exist_ok=True)
    for t in tasks:  # image paths relative to wherever the page is written
        t["img"] = os.path.relpath(os.path.join(root, t["img"]), out_dir).replace(os.sep, "/")
    res, models = _load_results(results_dir)
    data = {"tasks": tasks, "results": res, "models": models, "validation": _validation(validation_dir),
            "cats": CAT_LABEL}
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("</", "<\\/")
    page = PAGE.replace("/*__DATA__*/null", blob)
    with open(out, "w", encoding="utf-8") as f:
        f.write(page)
    return out, len(tasks), sum(len(v) for v in res.values())


def main(argv=None):
    ap = argparse.ArgumentParser(prog="circuitsight viewer")
    ap.add_argument("--tasks", default="tasks")
    ap.add_argument("--results", default="results")
    ap.add_argument("--validation", default="validation")
    ap.add_argument("--out", default="tools/viewer.html")
    a = ap.parse_args(argv)
    out, n, m = build(a.tasks, a.results, a.validation, a.out)
    print(f"wrote {out}: {n} tasks, {m} model answers - open it in a browser")
    return 0


PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CircuitSight - benchmark viewer</title>
<style>
  :root { --bg:#f6f7f9; --card:#fff; --ink:#1b1f24; --muted:#5b6470; --line:#dde1e6; --accent:#2f5fd0;
          --ok:#1f7a3d; --okbg:#e6f4ea; --bad:#b3261e; --badbg:#fce8e6; }
  @media (prefers-color-scheme: dark) {
    :root { --bg:#14171b; --card:#1d2126; --ink:#e7eaee; --muted:#9aa3ae; --line:#2e343b; --accent:#8fb0ff;
            --ok:#7fd49a; --okbg:#173322; --bad:#ff9b92; --badbg:#3a1d1b; }
    .thumb img, .detail img { background:#fff; }
  }
  * { box-sizing:border-box; }
  body { margin:0; font:14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif; background:var(--bg); color:var(--ink); }
  header { padding:20px 28px 8px; }
  h1 { margin:0; font-size:22px; }
  .tag { color:var(--muted); margin:4px 0 0; max-width:900px; }
  .stats { display:flex; flex-wrap:wrap; gap:10px; padding:12px 28px; }
  .stat { background:var(--card); border:1px solid var(--line); border-radius:8px; padding:10px 14px; min-width:120px; }
  .stat b { display:block; font-size:20px; font-variant-numeric:tabular-nums; }
  .stat span { color:var(--muted); font-size:12px; }
  .filters { position:sticky; top:0; z-index:5; display:flex; flex-wrap:wrap; gap:8px; align-items:center;
             padding:10px 28px; background:var(--bg); border-bottom:1px solid var(--line); }
  select, input { font:inherit; color:var(--ink); background:var(--card); border:1px solid var(--line);
                  border-radius:6px; padding:5px 8px; }
  input { min-width:220px; }
  .count { color:var(--muted); margin-left:auto; }
  main { padding:16px 28px 40px; display:grid; gap:14px; grid-template-columns:repeat(auto-fill, minmax(300px, 1fr)); }
  .card { background:var(--card); border:1px solid var(--line); border-radius:8px; overflow:hidden; cursor:pointer;
          display:flex; flex-direction:column; }
  .card:hover, .card:focus-visible { border-color:var(--accent); outline:none; }
  .thumb { height:150px; display:flex; align-items:center; justify-content:center; background:#fff;
           border-bottom:1px solid var(--line); }
  .thumb img { max-width:100%; max-height:150px; }
  .meta { padding:10px 12px; display:flex; flex-direction:column; gap:6px; }
  .row { display:flex; flex-wrap:wrap; gap:6px; align-items:center; }
  .chip { font-size:11px; padding:1px 7px; border-radius:10px; border:1px solid var(--line); color:var(--muted); }
  .chip.cat { color:var(--ink); }
  .q { font-size:13px; display:-webkit-box; -webkit-line-clamp:3; -webkit-box-orient:vertical; overflow:hidden; }
  .ans { font-size:12px; color:var(--muted); }
  .ans b { color:var(--ink); }
  .verdict { font-size:11px; padding:1px 7px; border-radius:10px; }
  .verdict.ok { color:var(--ok); background:var(--okbg); }
  .verdict.bad { color:var(--bad); background:var(--badbg); }
  dialog { border:none; border-radius:10px; padding:0; width:min(1100px, 94vw); max-height:92vh;
           background:var(--card); color:var(--ink); }
  dialog::backdrop { background:rgba(0,0,0,.55); }
  .detail { padding:20px 24px; overflow:auto; max-height:92vh; }
  .detail img { width:100%; border:1px solid var(--line); border-radius:6px; }
  .detail h2 { margin:0 0 6px; font-size:18px; }
  .detail .qfull { font-size:15px; margin:14px 0; white-space:pre-wrap; }
  table { border-collapse:collapse; width:100%; margin-top:8px; }
  th, td { text-align:left; padding:7px 8px; border-bottom:1px solid var(--line); vertical-align:top; font-size:13px; }
  th { color:var(--muted); font-weight:600; }
  td.raw { font-family:ui-monospace, Consolas, monospace; white-space:pre-wrap; word-break:break-word; }
  .close { float:right; font:inherit; background:none; border:1px solid var(--line); color:var(--ink);
           border-radius:6px; padding:4px 10px; cursor:pointer; }
  .nav { display:flex; gap:8px; margin-top:14px; }
  .nav button { font:inherit; background:var(--card); color:var(--ink); border:1px solid var(--line); border-radius:6px;
                padding:5px 12px; cursor:pointer; }
  .muted { color:var(--muted); }
</style>
</head>
<body>
<header>
  <h1>CircuitSight</h1>
  <p class="tag">Before you build a circuit an AI reviewed, CircuitSight tells you whether that AI can actually read the
  schematic. Every image below was generated from a netlist; every answer was computed by two independent solvers.</p>
</header>
<section class="stats" id="stats"></section>
<nav class="filters" aria-label="Filters">
  <select id="f-cat" aria-label="Category"></select>
  <select id="f-skill" aria-label="Skill"></select>
  <select id="f-tier" aria-label="Tier"></select>
  <select id="f-style" aria-label="Style"></select>
  <select id="f-res" aria-label="Model result"></select>
  <input id="f-q" type="search" placeholder="Search task id or question" aria-label="Search">
  <span class="count" id="count"></span>
</nav>
<main id="grid"></main>
<dialog id="dlg"><div class="detail" id="detail"></div></dialog>
<script>
const DATA = /*__DATA__*/null;
const T = DATA.tasks, R = DATA.results, CATS = DATA.cats;
const $ = id => document.getElementById(id);
const esc = s => String(s ?? "").replace(/[&<>"']/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;","\\"":"&quot;","'":"&#39;"}[c]));
const uniq = (k) => [...new Set(T.map(t => t[k]))].sort();

function stat(v, label) { return `<div class="stat"><b>${esc(v)}</b><span>${esc(label)}</span></div>`; }
(function stats() {
  const imgs = new Set(T.map(t => t.sha)).size;
  let h = stat(T.length, "tasks") + stat(imgs, "unique images") + stat(new Set(T.map(t => t.circuit)).size, "circuits")
        + stat(uniq("skill").length, "skills");
  const v = DATA.validation;
  if (v) h += stat(v.passed ? "all passed" : "see report", `validation (${v.rederived}/${v.tasks} answers re-derived)`);
  for (const [m, s] of Object.entries(DATA.models))
    h += stat(`${Math.round(100 * s.correct / s.answered)}%`, `${m}: ${s.correct}/${s.answered} correct`);
  $("stats").innerHTML = h;
})();

function fill(id, label, vals, fmt = x => x) {
  $(id).innerHTML = `<option value="">${label}: all</option>` + vals.map(v => `<option value="${esc(v)}">${esc(fmt(v))}</option>`).join("");
}
fill("f-cat", "Category", uniq("cat"), c => CATS[c] || c);
fill("f-skill", "Skill", uniq("skill"), s => `${s} ${T.find(t => t.skill === s).skill_name}`);
fill("f-tier", "Tier", uniq("tier"));
fill("f-style", "Style", uniq("style"));
$("f-res").innerHTML = `<option value="">Model answers: any</option><option value="has">has a model answer</option>
  <option value="wrong">a model got it wrong</option><option value="right">all models right</option>`;

let shown = [];
function verdicts(id) {
  return (R[id] || []).map(r => `<span class="verdict ${r.ok ? "ok" : "bad"}">${esc(r.m)} ${r.ok ? "right" : "wrong"}</span>`).join("");
}
function render() {
  const c = $("f-cat").value, s = $("f-skill").value, ti = $("f-tier").value, st = $("f-style").value,
        rs = $("f-res").value, q = $("f-q").value.trim().toLowerCase();
  shown = T.filter(t => (!c || t.cat === c) && (!s || t.skill === s) && (!ti || t.tier === ti) && (!st || t.style === st)
    && (!q || t.id.toLowerCase().includes(q) || t.q.toLowerCase().includes(q))
    && (!rs || (rs === "has" && R[t.id]) || (rs === "wrong" && (R[t.id] || []).some(r => !r.ok))
            || (rs === "right" && R[t.id] && R[t.id].every(r => r.ok))));
  $("count").textContent = `${shown.length} of ${T.length} tasks`;
  $("grid").innerHTML = shown.map((t, i) => `
    <article class="card" tabindex="0" data-i="${i}" aria-label="Task ${esc(t.id)}">
      <div class="thumb"><img loading="lazy" src="${esc(t.img)}" alt="Schematic for ${esc(t.id)}"></div>
      <div class="meta">
        <div class="row"><b>${esc(t.id)}</b><span class="chip cat">${esc(CATS[t.cat] || t.cat)}</span>
          <span class="chip">${esc(t.skill)}</span><span class="chip">${esc(t.tier)}</span><span class="chip">${esc(t.style)}</span></div>
        <div class="q">${esc(t.q)}</div>
        <div class="ans">Answer: <b>${esc(t.a)}</b></div>
        <div class="row">${verdicts(t.id)}</div>
      </div>
    </article>`).join("");
}
function showTask(i) {
  const t = shown[i]; if (!t) return;
  const rows = (R[t.id] || []).map(r => `<tr><td>${esc(r.m)}</td><td><span class="verdict ${r.ok ? "ok" : "bad"}">${r.ok ? "right" : "wrong"}</span></td><td class="raw">${esc(r.raw)}</td></tr>`).join("");
  const extra = [t.twin && `layout twin group ${t.twin}`, t.pair && `minimal pair ${t.pair} (${t.pair_role}${t.mutation ? ", " + t.mutation : ""})`,
                 t.netlabels && "drawn with net labels"].filter(Boolean).join(" · ");
  $("detail").innerHTML = `
    <button class="close" onclick="dlg.close()">Close</button>
    <h2>${esc(t.id)}</h2>
    <div class="row"><span class="chip cat">${esc(CATS[t.cat] || t.cat)}</span><span class="chip">${esc(t.skill)} ${esc(t.skill_name)}</span>
      <span class="chip">tier ${esc(t.tier)}</span><span class="chip">${esc(t.family)}</span><span class="chip">style: ${esc(t.style)}</span></div>
    ${extra ? `<p class="muted">${esc(extra)}</p>` : ""}
    <p class="qfull">${esc(t.q)}</p>
    <img src="${esc(t.img)}" alt="Schematic for ${esc(t.id)}">
    <p>Verified answer: <b>${esc(t.a)}</b></p>
    ${rows ? `<table><thead><tr><th>Model</th><th>Verdict</th><th>Model's reply</th></tr></thead><tbody>${rows}</tbody></table>`
           : `<p class="muted">No model has answered this task yet.</p>`}
    <div class="nav"><button onclick="showTask(${i - 1})" ${i ? "" : "disabled"}>&larr; Previous</button>
      <button onclick="showTask(${i + 1})" ${i < shown.length - 1 ? "" : "disabled"}>Next &rarr;</button>
      <span class="muted" style="align-self:center">${i + 1} of ${shown.length} · arrow keys work too</span></div>`;
  if (!dlg.open) dlg.showModal();
  window._cur = i;
}
const dlg = $("dlg");
$("grid").addEventListener("click", e => { const c = e.target.closest(".card"); if (c) showTask(+c.dataset.i); });
$("grid").addEventListener("keydown", e => { const c = e.target.closest(".card"); if (c && e.key === "Enter") showTask(+c.dataset.i); });
dlg.addEventListener("click", e => { if (e.target === dlg) dlg.close(); });
document.addEventListener("keydown", e => { if (!dlg.open) return;
  if (e.key === "ArrowRight") showTask(window._cur + 1); if (e.key === "ArrowLeft") showTask(window._cur - 1); });
for (const id of ["f-cat", "f-skill", "f-tier", "f-style", "f-res"]) $(id).addEventListener("change", render);
$("f-q").addEventListener("input", render);
render();
</script>
</body>
</html>
"""
