/* CircuitSight static web app. Data: window.CS (data.js, written by `python -m circuitsight site`). */
(function () {
  "use strict";
  var CS = window.CS || {tasks: []};
  var T = CS.tasks, BY_ID = {};
  T.forEach(function (t) { BY_ID[t.id] = t; });
  var app = document.getElementById("app");
  var CAT = {perception: "Perception", reasoning: "Reasoning", design: "Design review"};
  var CAT_HELP = {perception: "read the drawing", reasoning: "compute from it", design: "find the fault"};
  var TIER_HELP = {L1: "2-3 parts", L2: "4-5 parts", L3: "6-8 parts", L4: "9-12 parts", L5: "20-30 parts, board"};
  var STYLES = [["clean", "Clean"], ["kicad", "KiCad-like"], ["sketch", "Hand-drawn"], ["scan", "Scanned"]];

  // ---------------------------------------------------------------- helpers
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return {"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c];
    });
  }
  function pct(x, d) { return x == null ? "-" : (x * 100).toFixed(d == null ? 1 : d) + "%"; }
  function pts(x) { return x == null ? "-" : (x >= 0 ? "+" : "") + (x * 100).toFixed(1) + " pts"; }
  function ci(c) { return c && c[0] != null ? '<span class="ci">[' + pct(c[0], 0) + ", " + pct(c[1], 0) + "]</span>" : ""; }
  function num(n) { return n == null ? "-" : Number(n).toLocaleString("en-US"); }
  function catChip(c) { return '<span class="chip cat-' + c + '">' + esc(CAT[c] || c) + "</span>"; }
  function title(t) { return "Circuit " + t.c + " · " + t.tier + " · " + t.style_label; }
  function skillLabel(s) { var k = CS.skills[s]; return s + " " + (k ? cap(k.name) : ""); }
  function cap(s) { return s ? s.charAt(0).toUpperCase() + s.slice(1) : s; }
  function modelLabel(m) {
    return m.replace(/^github-/, "").replace(/^groq-/, "").replace("gemini-flash", "Gemini Flash")
      .replace("mistral-small", "Mistral Small").replace(/^gpt/, "GPT");
  }
  function uniq(a) { return a.filter(function (x, i) { return a.indexOf(x) === i; }); }
  function setNav(route) {
    Array.prototype.forEach.call(document.querySelectorAll("#nav a"), function (a) {
      var r = a.getAttribute("href").slice(2).split("/")[0];
      a.classList.toggle("on", r === route || (route === "task" && r === "explore"));
    });
  }
  function bar(x) { return '<div class="bar"><i style="width:' + Math.round((x || 0) * 100) + '%"></i></div>'; }
  function S() { return CS.summary; }
  function realModels() {
    if (!S()) return [];
    return Object.keys(S().models).filter(function (m) {
      return m.indexOf("__") < 0 && m.indexOf("baseline") !== 0 && m !== "human";
    });
  }

  // ---------------------------------------------------------------- Home
  function home() {
    var g = CS.generation || {}, v = CS.validation || {}, sv = CS.solver || {};
    var circuits = uniq(T.map(function (t) { return t.c; })).length;
    var images = uniq(T.map(function (t) { return t.img; })).length;
    var ms = realModels();
    var head = "";
    if (ms.length) {
      var rows = ms.map(function (m) {
        var c = S().models[m].by_category;
        return "<tr><td>" + esc(modelLabel(m)) + "</td>" + ["perception", "reasoning", "design"].map(function (k) {
          return '<td class="num">' + pct(c[k].accuracy) + " " + ci(c[k].ci95) + '<div class="small muted">n=' + c[k].n + "</div></td>";
        }).join("") + "</tr>";
      }).join("");
      head = '<h2>Headline</h2><p class="sub">Accuracy by kind of question, 95% bootstrap confidence intervals. ' +
        'Full breakdown on the <a href="#/results">Results</a> page.</p><div class="tablewrap"><table><thead><tr><th>Model</th>' +
        '<th class="num">Perception<br><span class="small">read the drawing</span></th><th class="num">Reasoning<br>' +
        '<span class="small">compute from it</span></th><th class="num">Design review<br><span class="small">find the fault</span>' +
        "</th></tr></thead><tbody>" + rows + "</tbody></table></div>";
    } else {
      head = '<div class="warnbox" style="margin-top:20px">Model results are not in this build yet. The benchmark, ' +
        "validation and baselines are complete; run <code>python -m circuitsight evaluate</code> then rebuild the site.</div>";
    }
    var ex = pickExamples(4);
    app.innerHTML =
      '<h1>Can a vision model read a circuit schematic?</h1>' +
      '<p class="lead">CircuitSight is a generated benchmark of electronics schematics - from a two-resistor loop to ' +
      "a 30-part board with a transistor, an op-amp and a 7805 regulator. Every answer is computed by two independent " +
      "circuit solvers (and ngspice), so a model's mistake is a real mistake, never a labelling error.</p>" +
      '<div class="row"><a class="btn primary" href="#/explore">Explore the tasks</a><a class="btn" href="#/results">See the results</a>' +
      '<a class="btn" href="#/human">Try it yourself</a></div>' +
      '<div class="stats">' +
      stat(num(T.length), "tasks") + stat(num(circuits), "circuits") + stat(num(images), "distinct drawings") +
      stat(Object.keys(CS.skills).length, "skills in 3 categories") + stat("5", "difficulty tiers, L1-L5") +
      stat(pct(g.solver_agreement_rate, 0), "solver A = solver B") +
      stat(v && v.tasks ? pct((v.answer_rederived_ok || 0) / v.tasks, 0) : "-", "answers re-derived 2 ways") +
      "</div>" + head +
      '<h2>What the tasks look like</h2><div class="tiles">' + ex.map(tile).join("") + "</div>" +
      '<h2>Three kinds of question</h2><div class="grid g3">' +
      card("Perception", "Read the drawing: count parts, read a value, tell series from parallel, decide whether two " +
        "test points are joined when wires cross (a dot means a junction, no dot means no connection).") +
      card("Reasoning", "Compute from it: equivalent resistance, a current, which LEDs are lit, the output voltage of " +
        "an op-amp or regulator, whether a transistor switch turns its LED on.") +
      card("Design review", "Find the fault: an LED without a resistor, an over-current LED, an overheating resistor, " +
        "a short across the battery, or an ESP32 GPIO pin driven above 3.3 V.") + "</div>";
  }
  function stat(b, s) { return '<div class="stat"><b>' + b + "</b><span>" + s + "</span></div>"; }
  function card(h, p) { return '<div class="card"><h3 style="margin-top:0">' + h + '</h3><p class="sub small" style="margin:0">' + p + "</p></div>"; }
  function pickExamples(n) {
    var want = [["L5", "scan"], ["L3", "sketch"], ["L4", "kicad"], ["L2", "clean"], ["L5", "clean"], ["L1", "sketch"]];
    var out = [];
    want.forEach(function (w) {
      var t = T.find(function (x) { return x.tier === w[0] && x.style === w[1] && x.v === "L0" && out.indexOf(x) < 0 &&
        !out.some(function (o) { return o.img === x.img; }); });
      if (t && out.length < n) out.push(t);
    });
    return out;
  }
  function zoomBtn(src) {
    return '<button type="button" class="zoom" data-zoom="' + esc(src) + '" title="Zoom" aria-label="Zoom the schematic">&#x2922;</button>';
  }
  function wrongCount(t) { return t.answers.filter(function (a) { return !a.ok; }).length; }
  function hardness(t) {
    var n = t.answers.length, w = t.answers.filter(function (a) { return !a.ok; }).length;
    return n ? w / n : -1;
  }
  function tile(t) {
    var n = t.answers.length, w = t.answers.filter(function (a) { return !a.ok; }).length;
    return '<a class="tile" href="#/task/' + encodeURIComponent(t.id) + '"><div class="thumb"><img loading="lazy" src="' +
      t.img + '" alt="schematic">' + zoomBtn(t.img) + '</div><div class="body"><div class="row" style="gap:6px">' + catChip(t.cat) +
      '<span class="chip">' + esc(t.tier) + '</span><span class="chip">' + esc(t.style_label) + "</span>" +
      (n ? '<span class="chip ' + (w ? "chip-bad" : "chip-good") + '">' + w + "/" + n + " models wrong</span>" : "") + "</div>" +
      '<p class="q">' + esc(t.s || t.q) + "</p></div></a>";
  }

  // ---------------------------------------------------------------- Generate
  function generate() {
    var g = CS.generation || {}, b = g.balance || {};
    var grid = Object.keys(TIER_HELP).map(function (tier) {
      return "<tr><td><b>" + tier + '</b><div class="small muted">' + TIER_HELP[tier] + "</div></td>" + STYLES.map(function (s) {
        var t = T.find(function (x) { return x.tier === tier && x.style === s[0] && x.v === "L0"; });
        return "<td>" + (t ? '<a href="#/task/' + encodeURIComponent(t.id) + '"><img loading="lazy" src="' + t.img +
          '" style="width:100%;max-width:220px;border:1px solid var(--line);border-radius:6px;background:#fff"></a>' : "-") + "</td>";
      }).join("") + "</tr>";
    }).join("");
    app.innerHTML = "<h1>Generate</h1>" +
      '<p class="lead">The whole benchmark is produced by one deterministic command. Same seed, same bytes - on Windows, ' +
      "Linux or in Docker.</p>" +
      "<pre>python -m circuitsight generate --n 160 --seed 42     # tasks/ : images, questions, verified answers\n" +
      "python -m circuitsight validate --solver-study 500    # schema, determinism, re-derivation, solvers\n" +
      "python -m circuitsight site                           # rebuild this site</pre>" +
      '<p class="sub">This site is a static build, so generation runs on the command line (or <code>make generate</code> ' +
      "in Docker). Below: one generated example per difficulty tier and drawing style from the current build.</p>" +
      '<div class="stats">' + stat(num(g.tasks), "tasks this build") + stat("seed " + (g.seed != null ? g.seed : "-"), "fixed") +
      stat(pct(b.L3_L5_task_share, 0), "tasks in tiers L3-L5") + stat(pct(b.design_no_fault_share, 0), "design answers 'no fault'") +
      stat(pct(b.all_switches_open_task_share, 0), "all-switches-open circuits") + stat(num(g.twin_groups), "layout-twin groups") +
      stat(num(g.minimal_pair_groups), "minimal pairs") + "</div>" +
      '<h2>Every tier in every style</h2><div class="tablewrap"><table><thead><tr><th>Tier</th>' +
      STYLES.map(function (s) { return "<th>" + s[1] + "</th>"; }).join("") + "</tr></thead><tbody>" + grid +
      "</tbody></table></div>" +
      "<h2>How one circuit is made</h2><ol class=\"sub\">" +
      "<li>Pick a family and tier (series ladder, bridge, LED + switches, transistor switch, op-amp, 7805, ESP32 divider, board).</li>" +
      "<li>Draw random E12 values, switch states and LED orientations from a seeded generator.</li>" +
      "<li>Solve it twice - numpy MNA and exact sympy nodal analysis (ngspice as a third check in Docker). Any disagreement or an " +
      "ambiguous operating point (LED near 1 mA, transistor near the active region, op-amp near a rail) rejects the circuit.</li>" +
      "<li>Render it in one of four styles; check every label a question depends on is visible and un-occluded.</li>" +
      "<li>Ask balanced questions; for ~20% of circuits redraw it (layout twins), for ~30% make a one-change variant whose answer flips.</li></ol>";
  }

  // ---------------------------------------------------------------- Explore
  var EX = {cat: "", skill: "", tier: "", style: "", q: "", wrong: "", sort: "hard", page: 0};
  var TIER_N = {L1: 1, L2: 2, L3: 3, L4: 4, L5: 5};
  var SORTS = [["hard", "Hardest first"], ["easy", "Easiest first"], ["id", "Task id"]];
  function sortTasks(list) {
    var f = list.slice();
    if (EX.sort === "id") return f;
    var sign = EX.sort === "easy" ? -1 : 1;
    // hardest = most model answers wrong; unanswered tasks go last; ties: bigger tier, then more parts
    return f.sort(function (a, b) {
      var ha = hardness(a), hb = hardness(b);
      if ((ha < 0) !== (hb < 0)) return ha < 0 ? 1 : -1;
      return sign * (hb - ha) || sign * (wrongCount(b) - wrongCount(a)) || sign * (TIER_N[b.tier] - TIER_N[a.tier]) ||
        sign * (b.parts - a.parts) ||
        (a.id < b.id ? -1 : 1);
    });
  }
  function explore() {
    var skills = Object.keys(CS.skills);
    function sel(key, label, opts) {
      return "<label>" + label + ' <select data-k="' + key + '"><option value="">All</option>' + opts.map(function (o) {
        return '<option value="' + esc(o[0]) + '"' + (EX[key] === o[0] ? " selected" : "") + ">" + esc(o[1]) + "</option>";
      }).join("") + "</select></label>";
    }
    var f = T.filter(function (t) {
      return (!EX.cat || t.cat === EX.cat) && (!EX.skill || t.skill === EX.skill) && (!EX.tier || t.tier === EX.tier) &&
        (!EX.style || t.style === EX.style) &&
        (!EX.wrong || t.answers.some(function (a) { return !a.ok; })) &&
        (!EX.q || (t.s + " " + t.q + " " + t.family + " " + t.a).toLowerCase().indexOf(EX.q.toLowerCase()) >= 0);
    });
    f = sortTasks(f);
    var per = 48, pages = Math.max(1, Math.ceil(f.length / per));
    EX.page = Math.min(EX.page, pages - 1);
    app.innerHTML = "<h1>Explore</h1>" +
      '<p class="sub">Every task in the benchmark. Click one to see the full question, the verified answer and what each model said.</p>' +
      '<div class="filters">' +
      sel("cat", "Category", Object.keys(CAT).map(function (c) { return [c, CAT[c]]; })) +
      sel("skill", "Skill", skills.map(function (s) { return [s, skillLabel(s)]; })) +
      sel("tier", "Tier", Object.keys(TIER_HELP).map(function (k) { return [k, k + " (" + TIER_HELP[k] + ")"]; })) +
      sel("style", "Style", STYLES) +
      '<label>Sort <select data-k="sort">' + SORTS.map(function (o) {
        return '<option value="' + o[0] + '"' + (EX.sort === o[0] ? " selected" : "") + ">" + o[1] + "</option>";
      }).join("") + "</select></label>" +
      (CS.models.length ? '<label><input type="checkbox" data-k="wrong"' + (EX.wrong ? " checked" : "") + "> a model got it wrong</label>" : "") +
      '<label>Search <input type="text" data-k="q" value="' + esc(EX.q) + '" placeholder="e.g. op-amp, LED"></label>' +
      '<span class="muted small" style="margin-left:auto">' + num(f.length) + " tasks</span></div>" +
      '<div class="tiles big">' + f.slice(EX.page * per, EX.page * per + per).map(tile).join("") + "</div>" +
      (pages > 1 ? '<div class="pager"><button class="btn" data-p="-1"' + (EX.page ? "" : " disabled") + '>Previous</button><span class="muted">Page ' +
        (EX.page + 1) + " of " + pages + '</span><button class="btn" data-p="1"' + (EX.page < pages - 1 ? "" : " disabled") + ">Next</button></div>" : "");
    Array.prototype.forEach.call(app.querySelectorAll("[data-k]"), function (el) {
      var ev = el.type === "text" ? "input" : "change";
      el.addEventListener(ev, function () {
        EX[el.dataset.k] = el.type === "checkbox" ? (el.checked ? "1" : "") : el.value;
        EX.page = 0;
        var pos = el.type === "text" ? el.selectionStart : null;
        explore();
        if (pos != null) { var n = app.querySelector('[data-k="q"]'); n.focus(); n.setSelectionRange(pos, pos); }
      });
    });
    Array.prototype.forEach.call(app.querySelectorAll("[data-p]"), function (b) {
      b.addEventListener("click", function () { EX.page += +b.dataset.p; explore(); window.scrollTo(0, 0); });
    });
  }

  // ---------------------------------------------------------------- Task detail
  function task(id) {
    var t = BY_ID[id];
    if (!t) { app.innerHTML = '<h1>Not found</h1><p><a href="#/explore">Back to Explore</a></p>'; return; }
    var sib = T.filter(function (x) { return x.id !== t.id && ((t.twin && x.twin === t.twin) || (t.pair && x.pair === t.pair)); });
    var ans = t.answers.length ? '<ul class="ans-list">' + t.answers.map(function (a) {
      return "<li><div class=\"row\" style=\"justify-content:space-between\"><b>" + esc(modelLabel(a.m)) + '</b><span class="badge ' +
        (a.ok ? "ok" : "no") + '">' + (a.ok ? "correct" : "wrong" + (a.tag ? " · " + esc(a.tag.replace(/_/g, " ")) : "")) +
        "</span></div><div class=\"small\">Parsed answer: <b>" + esc(fmtParsed(a.parsed)) + "</b></div>" +
        '<div class="raw">' + esc(a.raw) + "</div></li>";
    }).join("") + "</ul>" : '<p class="muted small">No model has answered this task in the current results.</p>';
    var mut = t.mutation && t.mutation.type ? describeMutation(t.mutation) : "";
    app.innerHTML = '<p class="small"><a href="#/explore">&larr; Explore</a></p><h1 style="font-size:26px">' + esc(title(t)) + "</h1>" +
      '<div class="row" style="margin-bottom:16px">' + catChip(t.cat) + '<span class="chip">' + esc(skillLabel(t.skill)) + "</span>" +
      '<span class="chip">' + esc(t.family) + '</span><span class="chip">' + t.parts + " parts</span>" +
      '<span class="chip">' + esc(t.variant) + "</span>" + (t.netlabels ? '<span class="chip">net labels</span>' : "") + "</div>" +
      '<div class="detail"><div class="schem"><img src="' + t.img + '" alt="circuit schematic" data-zoom="' + esc(t.img) +
      '" title="Click to zoom" style="cursor:zoom-in"></div><div>' +
      '<div class="card"><div class="muted small">Question</div><div class="question">' + esc(t.s || t.q) + "</div>" +
      '<details><summary>Exact prompt sent to model</summary><p>' + esc(t.full) + "</p></details></div>" +
      '<div class="card" style="margin-top:14px"><div class="muted small">Verified answer</div><div class="answer">' + esc(t.a) +
      (t.unit ? ' <span class="muted" style="font-size:15px">' + esc(t.unit) + "</span>" : "") + "</div>" +
      '<div class="small muted">Computed by two independent solvers' + (t.agree ? " that agree" : "") + "; re-derived during validation.</div>" +
      (mut ? '<p class="small">' + mut + "</p>" : "") + "</div>" +
      '<div class="card" style="margin-top:14px"><div class="muted small" style="margin-bottom:6px">Model answers</div>' + ans + "</div>" +
      (sib.length ? '<div class="card" style="margin-top:14px"><div class="muted small" style="margin-bottom:8px">Related drawings ' +
        "(same circuit redrawn, or a one-change variant)</div><div class=\"row\">" + sib.map(function (x) {
          return '<a href="#/task/' + encodeURIComponent(x.id) + '" title="' + esc(x.variant) + '"><img src="' + x.img +
            '" style="width:120px;border:1px solid var(--line);border-radius:6px;background:#fff"></a>';
        }).join("") + "</div></div>" : "") +
      "</div></div>";
  }
  function fmtParsed(p) { return p == null ? "(could not parse)" : Array.isArray(p) ? (p.join(", ") || "NONE") : p; }
  function describeMutation(m) {
    var what = {flip_switch: "a switch was flipped", change_value: "one resistor value was changed",
      add_dot: "a junction dot was added where two wires cross", flip_led: "an LED was reversed"}[m.type] || m.type.replace(/_/g, " ");
    return "One-change variant: " + what + (m.target ? " (" + esc(m.target) + ")" : "") + " - and the correct answer changes with it.";
  }

  // ---------------------------------------------------------------- Results
  function results() {
    var s = S();
    if (!s) { app.innerHTML = "<h1>Results</h1><div class=\"warnbox\">No <code>results/summary.json</code> in this build yet.</div>"; return; }
    var ms = realModels(), all = Object.keys(s.models).filter(function (m) { return m.indexOf("__") < 0; });
    var cov = (s.coverage || {}).coverage || {};
    var overall = all.map(function (m) {
      var o = s.models[m].overall, c = cov[m];
      return "<tr><td>" + esc(m === "human" ? "Human baseline" : m.indexOf("baseline") === 0 ? cap(m.replace("baseline-", "")) +
        " baseline" : modelLabel(m)) + '</td><td class="num">' + pct(o.accuracy) + " " + ci(o.ci95) + "</td><td>" + bar(o.accuracy) +
        '</td><td class="num">' + num(o.n) + '</td><td class="num">' + (s.models[m].parse_failures != null ? s.models[m].parse_failures : "-") +
        '</td><td class="num">' + (s.models[m].api_errors != null ? s.models[m].api_errors : "-") + "</td></tr>";
    }).join("");
    var h = s.human || {status: "pending"};
    var nc = s.netlist_control || {};
    var ncRows = Object.keys(nc).map(function (m) {
      var e = nc[m];
      if (!e.paired_tasks) return "";
      return ["overall", "perception", "reasoning", "design"].map(function (k) {
        var b = k === "overall" ? e.overall : e.by_category[k];
        if (!b) return "";
        return "<tr><td>" + esc(modelLabel(m)) + "</td><td>" + (k === "overall" ? "All" : CAT[k]) + '</td><td class="num">' + b.n +
          '</td><td class="num">' + pct(b.image) + " " + ci(b.image_ci95) + '</td><td class="num">' + pct(b.netlist) + " " +
          ci(b.netlist_ci95) + '</td><td class="num"><b>' + pts(b.gap_netlist_minus_image) + "</b> " + ci(b.gap_ci95) + "</td></tr>";
      }).join("");
    }).join("");
    var pairRows = ms.map(function (m) {
      var mp = s.models[m].minimal_pair || {}, lc = s.models[m].layout_consistency || {};
      return "<tr><td>" + esc(modelLabel(m)) + '</td><td class="num">' + num(lc.groups) + '</td><td class="num">' + pct(lc.consistent) +
        " " + ci(lc.consistent_ci95) + '</td><td class="num">' + num(mp.pairs) + '</td><td class="num">' + pct(mp.both_correct) + " " +
        ci(mp.both_correct_ci95) + '</td><td class="num">' + pct(mp.per_item_accuracy) + "</td></tr>";
    }).join("");
    var drRows = ms.map(function (m) {
      var d = (s.models[m].design_review || {}).all;
      if (!d) return "";
      return "<tr><td>" + esc(modelLabel(m)) + '</td><td class="num">' + pct(d.missed_fault_rate) + " " + ci(d.missed_ci95) +
        ' <span class="small muted">n=' + d.fault_tasks + '</span></td><td class="num">' + pct(d.false_alarm_rate) + " " +
        ci(d.false_alarm_ci95) + ' <span class="small muted">n=' + d.clean_tasks + "</span></td></tr>";
    }).join("");
    var figs = (CS.figures || []).map(function (f) {
      return '<figure class="fig"><img loading="lazy" src="fig/' + f + '" alt="' + esc(f) + '"><figcaption>' +
        esc(cap(f.replace(".png", "").replace(/_/g, " "))) + "</figcaption></figure>";
    }).join("");
    // headline cards: the model with the largest paired text-vs-image sample, and its design-review miss rate
    var hm = Object.keys(nc).filter(function (m) { return nc[m].paired_tasks; }).sort(function (a, b) {
      return nc[b].paired_tasks - nc[a].paired_tasks; })[0];
    var hg = hm ? nc[hm].overall : null;
    var hd = hm && s.models[hm] ? (s.models[hm].design_review || {}).all : null;
    var heads = (hg || hd) ? '<div class="grid g2 headline">' +
      (hg ? '<div class="card hcard"><div class="muted small">Text vs image &middot; ' + esc(modelLabel(hm)) + "</div>" +
        '<div class="big">' + pts(hg.gap_netlist_minus_image) + "</div>" +
        '<div class="small">95% CI ' + pct(hg.gap_ci95[0]) + " to " + pct(hg.gap_ci95[1]) + " &middot; n = " + num(hg.n) + " paired tasks</div>" +
        '<p class="sub small">Same tasks, same model: <b>' + pct(hg.image) + "</b> from the image vs <b>" + pct(hg.netlist) +
        "</b> from a text netlist of the identical circuit. This is what reading the drawing costs.</p></div>" : "") +
      (hd ? '<div class="card hcard"><div class="muted small">Design review &middot; ' + esc(modelLabel(hm)) + "</div>" +
        '<div class="big">' + pct(hd.missed_fault_rate) + " missed</div>" +
        '<div class="small">95% CI ' + pct(hd.missed_ci95[0]) + " to " + pct(hd.missed_ci95[1]) + " &middot; n = " + num(hd.fault_tasks) +
        " circuits with a real fault</div>" +
        '<p class="sub small">Real faults the model failed to report. False alarms on clean circuits: <b>' + pct(hd.false_alarm_rate) +
        "</b> (n = " + num(hd.clean_tasks) + "). &ldquo;No problems found&rdquo; is the answer to trust least.</p></div>" : "") +
      "</div>" : "";
    app.innerHTML = "<h1>Results</h1>" + heads +
      '<p class="sub">All numbers come from <code>results/summary.json</code>. Brackets are 95% bootstrap confidence intervals; ' +
      "n is the number of tasks behind each number. Only answers given on the final drawings count (see the switch legibility audit on " +
      "the Method page). Free-tier daily quotas cut the re-run short: Gemini Flash-lite has answered every task without a switch and a seeded " +
      "random part of those with one, so its overall score over-represents switch-free tasks; compare models and slices by their n. " +
      "Smaller models answered a seeded stratified sample (equal tasks per skill).</p>" +
      "<h2>Overall</h2><div class=\"tablewrap\"><table><thead><tr><th>Model</th><th class=\"num\">Accuracy</th><th></th>" +
      '<th class="num">Tasks (n)</th><th class="num">Parse failures</th><th class="num">API errors</th></tr></thead><tbody>' +
      overall + "</tbody></table></div>" +
      '<p class="small muted">Human baseline: ' + (h.status === "done" ? pct(h.accuracy) + " " + ci(h.ci95) + " on " + h.tasks +
        " tasks (" + h.annotators + " people)" : '<span class="badge pending">pending</span> - nobody has submitted Human-mode answers yet.') + "</p>" +
      "<h2>Text vs image: is the bottleneck reading the drawing?</h2>" +
      '<p class="sub">The same model answers the same tasks twice: once from the image, once from a text netlist of the identical circuit. ' +
      "The gap is what the model loses by having to read the schematic.</p>" +
      (ncRows ? '<div class="tablewrap"><table><thead><tr><th>Model</th><th>Slice</th><th class="num">n</th><th class="num">Image</th>' +
        '<th class="num">Netlist as text</th><th class="num">Gap (text - image)</th></tr></thead><tbody>' + ncRows + "</tbody></table></div>"
        : '<p><span class="badge pending">pending</span> <span class="muted small">The text-netlist control has not been run in this build.</span></p>') +
      (drRows ? "<h2>Design review: missed faults vs false alarms</h2><div class=\"tablewrap\"><table><thead><tr><th>Model</th>" +
        '<th class="num">Missed-fault rate</th><th class="num">False-alarm rate</th></tr></thead><tbody>' + drRows + "</tbody></table></div>" : "") +
      (pairRows ? "<h2>Consistency: layout twins and minimal pairs</h2>" +
        '<p class="sub">Pair accuracy = both drawings of a minimal pair answered correctly. Guessing on a YES/NO pair scores 25%.</p>' +
        '<div class="tablewrap"><table><thead><tr><th>Model</th><th class="num">Twin groups</th><th class="num">Same answer across layouts</th>' +
        '<th class="num">Pairs</th><th class="num">Pair accuracy</th><th class="num">Per-item accuracy</th></tr></thead><tbody>' + pairRows +
        "</tbody></table></div>" : "") +
      (figs ? '<h2>Figures</h2><div class="grid g2">' + figs + "</div>" : "");
  }

  // ---------------------------------------------------------------- Failure gallery
  var FG = {model: "", tag: ""};
  function failures() {
    var items = [];
    T.forEach(function (t) { t.answers.forEach(function (a) { if (!a.ok) items.push({t: t, a: a}); }); });
    if (!items.length) {
      app.innerHTML = "<h1>Failure gallery</h1><div class=\"warnbox\">No model answers in this build yet.</div>";
      return;
    }
    var models = uniq(items.map(function (x) { return x.a.m; })).sort();
    var tags = uniq(items.map(function (x) { return x.a.tag; })).filter(Boolean).sort();
    var f = items.filter(function (x) { return (!FG.model || x.a.m === FG.model) && (!FG.tag || x.a.tag === FG.tag); });
    var counts = {};
    f.forEach(function (x) { counts[x.a.tag] = (counts[x.a.tag] || 0) + 1; });
    app.innerHTML = "<h1>Failure gallery</h1>" +
      '<p class="sub">Wrong answers, tagged automatically by error type (for example a crossing read as a junction, a misread ' +
      "value off by a factor of 10, an ignored switch). Click a card for the full task.</p>" +
      '<div class="filters"><label>Model <select id="fgm"><option value="">All</option>' + models.map(function (m) {
        return '<option value="' + esc(m) + '"' + (FG.model === m ? " selected" : "") + ">" + esc(modelLabel(m)) + "</option>";
      }).join("") + '</select></label><label>Error type <select id="fgt"><option value="">All</option>' + tags.map(function (g) {
        return '<option value="' + esc(g) + '"' + (FG.tag === g ? " selected" : "") + ">" + esc(g.replace(/_/g, " ")) + "</option>";
      }).join("") + '</select></label><span class="muted small" style="margin-left:auto">' + num(f.length) + " wrong answers</span></div>" +
      '<p class="small muted">' + Object.keys(counts).sort(function (a, b) { return counts[b] - counts[a]; }).map(function (k) {
        return esc(k.replace(/_/g, " ")) + " " + counts[k];
      }).join(" · ") + "</p>" +
      '<div class="tiles big">' + f.slice(0, 120).map(function (x) {
        return '<a class="tile" href="#/task/' + encodeURIComponent(x.t.id) + '"><div class="thumb"><img loading="lazy" src="' + x.t.img +
          '">' + zoomBtn(x.t.img) + '</div><div class="body"><div class="row" style="gap:6px"><span class="badge no">' +
          esc((x.a.tag || "wrong").replace(/_/g, " ")) + '</span><span class="chip">' + esc(modelLabel(x.a.m)) +
          '</span></div><p class="q">' + esc(x.t.s || x.t.q) + "</p>" +
          '<div class="small">Correct: <b class="ok">' + esc(x.t.a) + '</b> &nbsp; Model: <b class="no">' + esc(fmtParsed(x.a.parsed)) +
          "</b></div></div></a>";
      }).join("") + "</div>";
    document.getElementById("fgm").onchange = function (e) { FG.model = e.target.value; failures(); };
    document.getElementById("fgt").onchange = function (e) { FG.tag = e.target.value; failures(); };
  }

  // ---------------------------------------------------------------- Human mode
  var HKEY = "circuitsight-human-v1";
  function hload() { try { return JSON.parse(localStorage.getItem(HKEY)) || null; } catch (e) { return null; } }
  function hsave(st) { try { localStorage.setItem(HKEY, JSON.stringify(st)); } catch (e) { /* private mode */ } }
  var HMEM = null;
  function human() {
    var set = (CS.human_set || []).filter(function (id) { return BY_ID[id]; });
    var st = hload() || HMEM;
    if (!st || !st.name) {
      app.innerHTML = '<div class="human-box"><h1>Human mode</h1>' +
        '<p class="lead">Answer the same questions the models get, on a fixed set of ' + set.length + " tasks. It takes about " +
        Math.round(set.length * 0.6) + " minutes. Your answers are graded by exactly the same checker as the models.</p>" +
        '<div class="note">Rules: no calculator needed for perception questions; for reasoning questions a calculator is fine. ' +
        "Don't look up the answers - they are not shown until the end. Your progress is saved in this browser.</div>" +
        '<p style="margin-top:18px"><label>A name or nickname for the results file <input type="text" id="hn" placeholder="e.g. anon-1"></label></p>' +
        '<button class="btn primary" id="hstart">Start</button></div>';
      document.getElementById("hstart").onclick = function () {
        var n = (document.getElementById("hn").value || "anon").replace(/[^A-Za-z0-9_-]/g, "").slice(0, 24) || "anon";
        st = {name: n, i: 0, answers: {}, started: Date.now(), t0: Date.now()};
        HMEM = st; hsave(st); human();
      };
      return;
    }
    if (st.i >= set.length) { humanDone(st, set); return; }
    var t = BY_ID[set[st.i]];
    app.innerHTML = '<div class="human-box"><div class="row" style="justify-content:space-between"><h1 style="font-size:24px;margin:0">' +
      "Human mode</h1><span class=\"muted\">Question " + (st.i + 1) + " of " + set.length + "</span></div>" +
      '<div class="progress"><i style="width:' + Math.round(st.i / set.length * 100) + '%"></i></div>' +
      '<div class="schem"><img src="' + t.img + '" alt="schematic"></div>' +
      '<div class="card" style="margin-top:14px"><div class="question">' + esc(t.q) + '</div><div class="small muted">' + esc(t.fmt) + "</div>" +
      (t.boiler ? "<details><summary>Assumptions</summary><p>" + esc(t.boiler) + "</p></details>" : "") +
      '<div class="row" style="margin-top:14px"><input type="text" id="ha" style="flex:1;min-width:220px" placeholder="Your answer" value="' +
      esc(st.answers[t.id] ? st.answers[t.id].raw : "") + '"><button class="btn primary" id="hnext">' + (st.i + 1 < set.length ? "Next" : "Finish") +
      '</button></div><div class="row small" style="margin-top:10px"><button class="btn" id="hback"' + (st.i ? "" : " disabled") +
      ">Back</button><button class=\"btn\" id=\"hreset\">Start over</button></div></div></div>";
    var inp = document.getElementById("ha");
    inp.focus();
    st.t0 = Date.now();
    function next() {
      var v = inp.value.trim();
      if (!v) { inp.focus(); return; }
      st.answers[t.id] = {task_id: t.id, raw: v, seconds: Math.round((Date.now() - st.t0) / 100) / 10};
      st.i += 1; HMEM = st; hsave(st); human(); window.scrollTo(0, 0);
    }
    document.getElementById("hnext").onclick = next;
    inp.addEventListener("keydown", function (e) { if (e.key === "Enter") next(); });
    document.getElementById("hback").onclick = function () { st.i = Math.max(0, st.i - 1); HMEM = st; hsave(st); human(); };
    document.getElementById("hreset").onclick = function () {
      if (confirm("Discard your answers and start over?")) { HMEM = null; localStorage.removeItem(HKEY); human(); }
    };
  }
  function humanDone(st, set) {
    var answers = set.map(function (id) { return st.answers[id]; }).filter(Boolean);
    var payload = {annotator: st.name, created: new Date().toISOString(), n: answers.length, answers: answers};
    var fname = "human_" + st.name + "_" + new Date().toISOString().slice(0, 10).replace(/-/g, "") + ".json";
    var right = 0;
    answers.forEach(function (a) { if (roughMatch(BY_ID[a.task_id], a.raw)) right += 1; });
    app.innerHTML = '<div class="human-box"><h1>Done - thank you</h1>' +
      '<p class="lead">You answered ' + answers.length + " of " + set.length + " questions.</p>" +
      '<div class="note"><b>Next step:</b> download your answer file and put it in <code>results/human/</code>, then run ' +
      "<code>python -m circuitsight report</code>. The official human score is computed there, by the same checker as the models.</div>" +
      '<div class="row" style="margin:16px 0"><button class="btn primary" id="hdl">Download ' + esc(fname) + '</button>' +
      '<button class="btn" id="hshow">Show the correct answers</button><button class="btn" id="hreset2">Start over</button></div>' +
      '<p class="small muted">Quick in-browser estimate (exact match only, the official checker is more lenient with formats): about ' +
      right + " of " + answers.length + ".</p><div id=\"hlist\"></div></div>";
    document.getElementById("hdl").onclick = function () {
      var blob = new Blob([JSON.stringify(payload, null, 1)], {type: "application/json"});
      var a = document.createElement("a");
      a.href = URL.createObjectURL(blob); a.download = fname; document.body.appendChild(a); a.click();
      setTimeout(function () { URL.revokeObjectURL(a.href); a.remove(); }, 500);
    };
    document.getElementById("hshow").onclick = function () {
      document.getElementById("hlist").innerHTML = '<div class="tablewrap"><table><thead><tr><th>Question</th><th>Yours</th><th>Correct</th>' +
        "</tr></thead><tbody>" + answers.map(function (a) {
          var t = BY_ID[a.task_id];
          return '<tr><td><a href="#/task/' + encodeURIComponent(t.id) + '">' + esc(t.q) + "</a></td><td>" + esc(a.raw) + "</td><td><b>" +
            esc(t.a) + "</b></td></tr>";
        }).join("") + "</tbody></table></div>";
    };
    document.getElementById("hreset2").onclick = function () {
      if (confirm("Discard your answers and start over?")) { HMEM = null; localStorage.removeItem(HKEY); human(); }
    };
  }
  function roughMatch(t, raw) {
    var a = String(t.a).trim().toLowerCase(), r = String(raw).trim().toLowerCase();
    if (a === r) return true;
    var x = parseFloat(a), y = parseFloat(r.replace(/[^0-9.eE+-]/g, ""));
    if (!isNaN(x) && !isNaN(y)) return Math.abs(x - y) <= Math.max(0.02 * Math.abs(x), 0.01);
    var sa = a.split(/[,\s]+/).filter(Boolean).sort().join(","), sr = r.split(/[,\s]+/).filter(Boolean).sort().join(",");
    return sa === sr;
  }

  // ---------------------------------------------------------------- Method
  function method() {
    var v = CS.validation || {}, sv = CS.solver || {}, mu = CS.mutation || {}, g = CS.generation || {};
    var mc = (CS.models_check || {}).models || [];
    function vr(name, val) { return "<tr><td>" + name + '</td><td class="num">' + val + "</td></tr>"; }
    var ans = mu.answers || {};
    app.innerHTML = "<h1>Method</h1>" +
      '<p class="lead">How CircuitSight makes sure every reference answer is right, every drawing is readable, and every ' +
      "score is comparable.</p>" +
      '<div class="pipeline">' + [
        ["Generate", "seeded circuit spec: family, tier, E12 values, switches"],
        ["Solve x2", "numpy MNA and exact sympy; ngspice 3rd in Docker"],
        ["Guard", "reject ambiguous points: LED near 1 mA, BJT near active, op-amp near rail"],
        ["Render", "4 styles; label visibility and net-label pairing checked"],
        ["Ask", "15 skills; balanced YES/NO and fault/no-fault"],
        ["Validate", "schema, hashes, re-render, re-derive 2 ways, determinism, mutation tests"],
        ["Evaluate", "temperature 0, versioned prompt, cached, free tiers"],
        ["Report", "bootstrap CIs, text-vs-image gap, pair accuracy, error tags"]
      ].map(function (s, i) { return '<div class="step"><span class="n">' + (i + 1) + "</span><b>" + s[0] + "</b><span>" + s[1] + "</span></div>"; }).join("") +
      "</div>" +
      '<h2>Validation of this build</h2><div class="grid g2"><div class="tablewrap"><table><tbody>' +
      vr("Tasks", num(v.tasks)) +
      vr("Schema-valid tasks", v.tasks ? num(v.schema_valid) + " / " + num(v.tasks) : "-") +
      vr("Images re-rendered identically", v.images_rerendered != null ? num(v.images_rerendered - (v.image_inconsistent || []).length) + " / " + num(v.images_rerendered) : "-") +
      vr("Deterministic regeneration (same seed)", v.determinism ? esc(v.determinism.identical ? "identical" : "DIFFERENT") : "-") +
      vr("Solver A = Solver B (random circuits)", sv.solvable ? num(sv.agree) + " / " + num(sv.solvable) : "-") +
      vr("ngspice (third solver)", typeof sv.ngspice === "object" ? num(sv.ngspice.agree) + " / " + num(sv.ngspice.checked) : "runs in Docker") +
      vr("Wrong answers caught by the checker (mutation test)", ans.total ? num(ans.caught) + " / " + num(ans.total) : "-") +
      vr("Correct answers accepted (positive controls)", ans.positive_controls ? num(ans.positive_controls.accepted) + " / " + num(ans.positive_controls.total) : "-") +
      vr("Generation: solver drop rate", pct(g.solver_drop_rate, 2)) +
      "</tbody></table></div>" +
      '<div class="card"><h3 style="margin-top:0">Stated assumptions (in every question)</h3><ul class="small sub">' +
      "<li>Ideal wires; a closed switch is a wire, an open switch a break.</li>" +
      "<li>A conducting LED drops 2.0 V and is lit above 1 mA; a plain diode drops 0.7 V.</li>" +
      "<li>NPN: off, or V<sub>BE</sub> = 0.7 V; saturated V<sub>CE</sub> = 0.2 V; gain 100. Only clearly off or clearly saturated transistors are generated.</li>" +
      "<li>Ideal op-amp on &plusmn;12 V; output clips at the rails.</li>" +
      "<li>7805: 5.0 V out when input &ge; 7 V, otherwise input minus 2 V.</li>" +
      "<li>ESP32 GPIO: 3.3 V maximum, draws no current.</li>" +
      "<li>Wires that cross without a dot are not connected; a dot is a junction.</li></ul></div></div>" +
      switchAudit() +
      "<h2>Controls that make the scores meaningful</h2><div class=\"grid g3\">" +
      card("Leak check", "100 tasks sent without the image, plus a prior baseline that always gives the most common answer: " +
        "a question that can be answered blind is flagged.") +
      card("Text-vs-image control", "150 tasks sent as a text netlist of the same circuit. The gap to the image score isolates the cost of reading the drawing.") +
      card("Twins and minimal pairs", "The same circuit redrawn must get the same answer; a one-change variant (a switch, a value, one dot) must get a different one.") +
      "</div>" +
      (mc.length ? '<h2>Models checked</h2><div class="tablewrap"><table><thead><tr><th>Model</th><th>Provider</th><th>Status</th></tr></thead><tbody>' +
        mc.map(function (m) {
          return "<tr><td>" + esc(m.id) + "</td><td>" + esc(m.provider || "") + "</td><td>" + esc(String(m.status).replace(/_/g, " ")) +
            (m.detail && m.status !== "ok_vision" ? ' <span class="small muted">' + esc(String(m.detail).slice(0, 80)) + "</span>" : "") + "</td></tr>";
        }).join("") + "</tbody></table></div>" : "") +
      '<p class="small muted" style="margin-top:24px">Cost of every model run in this project: &#8377;0 (free tiers only).</p>';
  }

  function symbolCompare() {
    var sc = (S() || {}).switch_symbol_comparison || {};
    var rows = Object.keys(sc).filter(function (m) { return sc[m].paired_tasks >= 20; }).map(function (m) {
      var e = sc[m];
      return "<tr><td>" + esc(modelLabel(m)) + '</td><td class="num">' + num(e.paired_tasks) + '</td><td class="num">' + pct(e.old_symbol) +
        " " + ci(e.old_ci95) + '</td><td class="num">' + pct(e.new_symbol) + " " + ci(e.new_ci95) + '</td><td class="num"><b>' +
        pts(e.gap_new_minus_old) + "</b> " + ci(e.gap_ci95) + '</td><td class="num">' + e.ignored_switch_old + " &rarr; " +
        e.ignored_switch_new + "</td></tr>";
    }).join("");
    if (!rows) return "";
    return '<h3>Did the clearer drawing change the answers?</h3><p class="sub small">Same model, same switch questions, old drawing vs ' +
      "audited drawing (paired). If the old symbol had caused the errors, accuracy would rise and the ignored-switch count would fall.</p>" +
      '<div class="tablewrap"><table><thead><tr><th>Model</th><th class="num">Tasks (n)</th><th class="num">Old symbol</th>' +
      '<th class="num">New symbol</th><th class="num">Change</th><th class="num">Ignored-switch errors</th></tr></thead><tbody>' + rows +
      "</tbody></table></div>";
  }
  function switchAudit() {
    var a = CS.switch_audit;
    if (!a) return "";
    function fig(file, cap) {
      if ((a.images || []).indexOf(file) < 0) return "";
      return '<figure class="fig"><img loading="lazy" src="audit/' + esc(file) + '" data-zoom="audit/' + esc(file) +
        '" style="cursor:zoom-in" alt="' + esc(cap) + '"><figcaption>' + esc(cap) + "</figcaption></figure>";
    }
    var ctx = (a.context_examples || []).map(function (c) {
      var base = "context_" + c.style + "_" + c.task_id;
      return fig(base + "_as_in_benchmark.png", c.task_id + " (" + c.style + "), as in the benchmark: " +
          Object.keys(c.switches_in_benchmark).map(function (k) { return k + " " + c.switches_in_benchmark[k]; }).join(", ")) +
        fig(base + "_switches_flipped.png", c.task_id + " (" + c.style + "), every switch flipped");
    }).join("");
    return '<h2>Switch legibility audit</h2>' +
      '<p class="sub">"Ignored switch" is the most common error tag, so before calling it a model weakness we checked that the ' +
      "drawing is not the problem. Every switch state was rendered in all four styles, horizontally and vertically, at the thinnest " +
      "and thickest line width, at the benchmark's own resolution, and measured on the pixels: a closed switch must be one unbroken " +
      "stroke from contact to contact, an open one must leave a clear gap.</p>" +
      '<div class="stats">' + stat(a.pass ? "pass" : "FAIL", "audit verdict") + stat(num(a.renderings), "renderings checked") +
      stat(a.open_gap_px_min + "-" + a.open_gap_px_max + " px", "gap on every open switch") + stat("0 px", "gap on every closed switch") + "</div>" +
      '<div class="note"><b>What changed.</b> The first version used schemdraw\'s normally-closed contact symbol: a tilted blade ' +
      "that only grazes the top of the far contact. It passed the pixel test but, looked at by eye, it resembles an open switch, so it " +
      "was replaced: a closed switch now lies flat from contact to contact, an open one is lifted about 40 degrees. The benchmark was " +
      "re-rendered (same circuits, questions and answers) and the switch tasks were asked again on the new drawings. Only answers on " +
      "the final drawings count anywhere on this site; the old answers are kept only for the comparison below.</div>" +
      symbolCompare() +
      '<div class="grid g2" style="margin-top:14px;align-items:start">' + fig("before_old_symbol.png", "Before: the old symbol (open, closed)") +
      fig("symbols_clean.png", "After: clean style, open (left) and closed (right)") + fig("symbols_kicad.png", "After: KiCad-like style") +
      fig("symbols_sketch.png", "After: hand-drawn style") + fig("symbols_scan.png", "After: scanned style") + ctx + "</div>" +
      '<p class="small muted">Reproduce: <code>python tools/switch_audit.py</code> &rarr; <code>validation/switch_audit/</code>.</p>';
  }

  // ---------------------------------------------------------------- router
  function route() {
    var h = (location.hash || "#/").slice(2), parts = h.split("/"), r = parts[0] || "";
    setNav(r || "");
    var pages = {"": home, generate: generate, explore: explore, results: results, failures: failures, human: human, method: method};
    if (r === "task") task(decodeURIComponent(parts.slice(1).join("/")));
    else (pages[r] || home)();
    // every page, Explore included, opens at the top (instant, not the smooth scroll set in CSS)
    window.scrollTo({top: 0, left: 0, behavior: "instant"});
  }

  // ---------------------------------------------------------------- click-to-zoom (any element with data-zoom)
  var LB = document.createElement("div");
  LB.className = "lightbox";
  LB.setAttribute("role", "dialog");
  LB.setAttribute("aria-label", "Zoomed schematic");
  LB.innerHTML = '<button type="button" class="lb-close" aria-label="Close">&times;</button><div class="lb-scroll"><img alt="zoomed schematic"></div>' +
    '<div class="lb-hint">Click the image to switch between fit and full size &middot; Esc or &times; to close</div>';
  document.body.appendChild(LB);
  var LBIMG = LB.querySelector("img");
  function openZoom(src) { LBIMG.src = src; LBIMG.classList.remove("full"); LB.classList.add("on"); document.body.style.overflow = "hidden"; }
  function closeZoom() { LB.classList.remove("on"); document.body.style.overflow = ""; }
  document.addEventListener("click", function (e) {
    var z = e.target.closest ? e.target.closest("[data-zoom]") : null;
    if (z) { e.preventDefault(); e.stopPropagation(); openZoom(z.getAttribute("data-zoom")); return; }
    if (!LB.classList.contains("on")) return;
    if (e.target === LBIMG) { LBIMG.classList.toggle("full"); return; }
    closeZoom();  // anywhere but the image closes it
    e.preventDefault();
  }, true);
  document.addEventListener("keydown", function (e) { if (e.key === "Escape" && LB.classList.contains("on")) closeZoom(); });

  window.addEventListener("hashchange", route);
  route();
})();
