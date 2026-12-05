# Findings

> **Status (2026-12-05): frontier-model runs pending API keys.** The numbers below are only the offline
> baselines, which come from `results/summary.json`. Every model number must be copied from
> `docs/FINDINGS_NUMBERS.md` (auto-generated from `results/summary.json` by `make report`). Rule: no
> number appears here unless it is in `summary.json`.

## What we can already say (baselines, 479 tasks)

1. **The benchmark cannot be passed by guessing.** A random guesser scores **14.2 %** (95 % CI 11.3-17.3 %). A guesser that always gives each question template's most common answer, the best possible no-image strategy, scores **22.3 %** (18.6-25.9 %). No question template is judged leaky. Before our answer-share fix the same guesser scored 32.6 % on a 60-circuit run, and the "which LED is backwards" question could be gamed by answering NONE (see `docs/BUILD_LOG.md`).
2. **Numeric reasoning questions are near-unguessable.** The prior guesser gets **1.2 %** on equivalent resistance (R1) and **8.5 %** on current/voltage (R2, current and voltage questions pooled). A model that scores well on R1/R2 must have read the values and the topology.

## Planned findings (fill after `make evaluate leakcheck report`)

Each slot names the metric in `summary.json` that answers it, so the write-up stays honest. Add 1-2 images from `results/error_gallery.md` to each.

| # | Question | Where the number lives | Hypothesis to confirm or reject |
|---|---|---|---|
| F1 | How good are frontier models overall, and how far apart are they? | `models.<m>.overall` (+ `ci95`) | Large spread; best model well below 100 % |
| F2 | Do models fail at *seeing* or at *thinking*? | `by_category`, `perception_reasoning` | Reasoning accuracy collapses when the same-image perception question was wrong; perception is the bottleneck |
| F3 | Which skill breaks first? | `by_skill` | Topology (P3) and LED logic (R3) are weakest; value reading (P2) strong except RKM `4k7` notation |
| F4 | Does difficulty scale? | `by_tier` | Monotonic drop L1→L4; the L4 distractor stub fools some models (`error_taxonomy.used_distractor`) |
| F5 | Are answers stable when only the layout changes? | `layout_consistency.consistent` | Well below 100 %, i.e. models answer the drawing, not the circuit |
| F6 | Do models notice a one-switch / one-value change? | `minimal_pair.answer_changed`, `both_correct` | Many pairs get the same answer twice; switch flips are missed more than value changes |
| F7 | What kinds of mistakes? | `error_taxonomy` | `ignored_switch` and `misread_value` dominate numeric errors; `missed_orientation` dominates R4 |
| F8 | Does drawing style matter? | `by_style` (clean / sketch / scan) | Scan and hand-drawn styles cost accuracy |
| F9 | Do real models leak? | `leak_check` (`*__textonly` rows) | Text-only accuracy close to the prior guesser |

## How to write each finding
"**[Model] answers only X % of minimal pairs correctly on both sides (n = N pairs)**: in Y % of pairs it gives the same answer after we flip one switch. Example: `c0123-M1-R3`, where the model still says D1 is lit with S2 open." Then the image.
