# Submission checklist (final upgrade, 6 Dec 2026)

✅ done and verified · ⚠️ done with a stated limit · ❌ not done (reason given)

## Phase 1 - harder benchmark
- ✅ 636 tasks from seed 42 (160 circuits): 15 skills, 5 tiers (L5 = 20-30-part boards), 4 styles in every tier, transistor / op-amp / 7805 / ESP32 blocks, crossings without dots, net labels.
- ✅ Balance: L3-L5 = 63 % of tasks; all-switches-open capped (8.5 %); 55 % of design-review answers "no fault"; 90 twin groups, 58 minimal pairs (13 one-dot pairs).
- ✅ Validation: 636/636 answers re-derived two ways, 241/241 A = B, 432/432 in the solver study, byte-identical regeneration (digest `cc4ae120f3766092`), 20 inspected samples.

## Phase 2 - evaluation design
- ✅ Text-vs-image control (`--netlist`, 150 tasks, paired gap with CIs).
- ✅ Pair accuracy (minimal pairs, chance line 25 %) and twin consistency, with CIs.
- ✅ Perception -> reasoning gap (difference CI, and reasoning accuracy conditioned on the same-image perception answer).
- ✅ Missed-fault and false-alarm rates per design rule; YES/NO split per skill.
- ⚠️ Human baseline: Human mode, seeded 40-task set and grading are built and tested; **no human answers yet** (shown as "pending").
- ✅ Unit tests on fake model outputs (`tests/test_eval_design.py`).

## Phase 3 - free models only
- ⚠️ Gemini 3.5 Flash-Lite: 332 of 636 tasks on the final (audited) drawings, the rest resume from cache after its daily quota resets; 150 netlist control + 100 no-image check complete.
- ⚠️ Gemini 3.8 Flash: 5 answers on the final drawings (20 requests/day, used up before the redrawn switch tasks).
- ⚠️ Qwen 3.8 27B (Groq): 10 image answers on the final drawings + 21 netlist answers before its 200K tokens/day limit; reported with CIs.
- ⚠️ Gemma 4 31B: 45 image answers on the final drawings + 77 netlist answers (slow, often overloaded free endpoint; failed calls are not counted).
- ❌ Mistral: key valid, but HTTP 402 until the free "Experiment" plan is activated in the Mistral console (no billing added, by rule).
- ❌ GitHub Models: token valid, but `models.github.ai` returns a bare "OK" on this network; client implemented and unit-tested.
- ✅ `models check` -> `results/models_check.json`; disk cache; resume; parse failures separate from API errors; temperature 0; prompt v3 versioned in the cache key; missing key -> skipped and logged. Cost ₹0.

## Phase 4 - report
- ✅ Every figure shows n and 95 % CIs; models with < 100 answers appear in the tables only.
- ✅ `docs/FINDINGS.md`: 8 findings, each with claim, number, CI, n and an example image.
- ✅ `tests/test_findings_numbers.py`: every percentage, gap and n in FINDINGS exists in `summary.json`.

## Phase 5 - web app
- ✅ Static site (`make site`, `make app` on port 8000): Home, Generate, Explore, Task detail, Results, Failure gallery, Human mode, Method.
- ✅ Screenshots of all 8 pages in `docs/screenshots/`; viewer moved to `tools/viewer.html`.

## Phase 6 - docs
- ✅ README, TECHNICAL (incl. Limitations), FINDINGS, BUILD_LOG (every manual fix and decision); no "first / only" claims; cost ₹0.

## Phase 7 - Docker
- ✅ `validate` inside Docker (`--network none`): all checks pass, same digest as Windows, **ngspice 227/227 and 432/432** (`validation/docker_run.log`); pytest in Docker 172 passed.
- ✅ `make demo` inside Docker with `--network none` and no keys: regenerates the benchmark (same digest), validates (ngspice 227/227), runs every mutation test, rebuilds the report and the web app from cached answers with the same numbers (`validation/docker_demo.log`).
- ⚠️ `make all` (live API calls) needs keys in `.env`; it is the same pipeline as `make demo` without `--offline`.

## Phase 8 - presentation
- ✅ `docs/DECK_CONTENT.md` (11 slides, slide 11 with the top findings), `docs/VIDEO_SCRIPT.md` (3:30-4:00).
- ❌ Recording the video, building the slides, team names on slide 1: for the team.

## Still for the team before 11:55 PM IST
1. Optional: answer the 40 Human-mode tasks (`make app`, Human mode), save the download in `results/human/`, run `python -m circuitsight report && python -m circuitsight site`, commit.
2. Create the public GitHub repo and push (commands below), then check the README renders.
3. Record the video and fill in the deck from `docs/DECK_CONTENT.md`.
4. After the hackathon: **rotate every API key** that was pasted into chat (Gemini, Groq, Mistral, GitHub token).

## Push to a new public GitHub repo
```bash
cd circuitsight
git checkout master
git merge --no-ff final-upgrade -m "Final upgrade"
# create an empty PUBLIC repo named circuitsight on github.com (no README), then:
git remote add origin https://github.com/<your-user>/circuitsight.git
git push -u origin master
# or with the GitHub CLI: gh repo create circuitsight --public --source . --push
```
Before pushing, the history was scanned for keys: no key patterns in any commit, and `.env` was never committed.
