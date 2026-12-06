# Video log - CircuitSight demo

How `video/CircuitSight_Demo.mp4` was made, every decision taken without asking ("pick the simplest option that meets the spec"), and where every spoken number comes from.

## Pipeline (fully automated)

1. **Narration**: `edge-tts` voice `en-US-AndrewNeural`, rate −5 %, one audio file per sentence, with word timings (`boundary="WordBoundary"`). These are joined into one file per scene in the final mix. Final narration with timings: `video/script.md`.
2. **Real output for the terminal scenes**
   - `generate`: re-run on 6 Dec at 22:26 IST with every output line timestamped (`python -m circuitsight generate --n 160 --seed 42`, written to a scratch folder). The regenerated benchmark was compared with the committed `tasks/`: **1274 files, 0 different**.
   - `validate`: `validation/docker_run.log`.
   - Docker demo: `validation/docker_demo.log`.
3. **Screen capture**
   - The real site was built with `python -m circuitsight site` and served with `python -m http.server 8000 --directory site`.
   - Captured with Playwright Chromium (headless) at 1920×1080, deviceScaleFactor 1.
   - The GitHub README is the live public repo page.
4. **Editing**: Python (Pillow + numpy) composites every frame, and ffmpeg encodes it.
   - Encode settings: libx264 `-preset slow -crf 18`, yuv420p, 30 fps; AAC 192 kbps.
   - Loudness: two-pass `loudnorm` to −14 LUFS (TP −1.5).
5. **Script**: `video/tools/make_video.py` (run from the repo root; its argument is the scratch work folder). Zoom targets and timings are logged in `video/render_log.json`.

## Decisions

| Topic | Spec | What was done | Why |
|---|---|---|---|
| Length | 3:00–3:45 at about 150 wpm | The given narration is only about 2:04 when read at a natural pace. Added **8 short factual sentences** that describe what is on screen, and set the voice rate to −5 %. | Reaches about 3:24 without dead air or padding. Every added sentence is listed below with its source. |
| Pronunciation | "circuit sight", "N-G-spice", "E-S-P thirty-two", "seventy-eight-oh-five" | The TTS text uses these spoken forms (plus "L-E-D", "A-P-I", "Kai-CAD"). The subtitles show the written forms (CircuitSight, ngspice, ESP32, 7805, LED, API, KiCad). | Subtitles read naturally and the narration is pronounced correctly. |
| Screen recording | Playwright video recording | Playwright drives the page **frame by frame**: it sets the scroll position and zoom for each output frame, then takes a screenshot (JPEG q92). Clicks, select boxes, the lightbox and Escape are real Playwright actions on the real site. | Playwright's built-in recorder encodes VP8 at about 1 Mbit/s, which blurs text at 1080p. Frame-by-frame capture is sharp and lands exactly on the narration timings. |
| Zoom-ins | `zoompan` or crop+scale, eased | The zoom is applied **in the browser**: an eased CSS `translate()+scale()` on the page (or on the lightbox), 0.6 s ease-in-out, 1.6–2.2×. Targets come from Playwright `bounding_box()`, and every target is logged in `render_log.json`. The terminal is rendered at 2× and then cropped and scaled. | The browser re-renders text at the zoomed size, so zooms stay sharp at deviceScaleFactor 1. Upscaling a 1080p frame by 2× would blur it. |
| Cursor and callouts | Injected CSS cursor dot; highlight boxes | The cursor dot and the rounded orange (#e2761b) callout boxes are drawn in the compositor, at coordinates taken from `bounding_box()` and mapped through the zoom. | One coordinate system for cursor, callouts and zoom, so they stay on target while zoomed. |
| Zoom points inside images | Zoom on the crossing, the ESP32 pin and the reversed LED | These points sit inside schematic PNGs, which `bounding_box()` cannot see. Their position as a fraction of the image was read off the actual images and mapped onto the image's bounding box in the lightbox: c0038 crossing at (0.257, 0.196), c0054 ESP32 GPIO at (0.955, 0.52), c0040 D1 at (0.394, 0.28). | The zoom lands on the exact symbol. |
| Terminal scenes | asciinema + agg, or a Playwright-rendered terminal that plays back real output | Python/Pillow renders a dark terminal (Cascadia Mono) that **replays real captured output only**. `generate` uses its real per-line timestamps, shown as a time-lapse with the real factor and real duration in the badge. `validate` and the Docker demo replay their committed logs and are labelled "replay of validation/…log". | asciinema does not run on Windows. Nothing is typed or invented: every line comes from a real run. |
| Docker speed-up | "×6" badge | The Docker demo took about 25 minutes, and the scene is about 9 s long, so a ×6 badge would be false. The badge reads "replay of validation/docker_demo.log · fast-forward". | Honest labelling. |
| Scene 3 order | Terminal first, then the Generate page | Generate page first (tiers and styles grid during the narration about them), then the real `generate` run during "Same seed, same bytes" and "This is the real run". | The pictures follow the words. |
| Failure examples | Failure gallery | The two mistakes are shown on their task pages, which the gallery links to, opened in the click-to-zoom lightbox: c0040-L0-R4 (reversed LED) and c0038-L0-P4 (crossing). | The lightbox shows the full-resolution schematic, so the zoom is readable. |
| Proof sentence | "three independent solvers … If they disagree, the task is dropped." | Kept as written. Strictly, Solvers A and B gate every task (a disagreement drops it), and ngspice is a third, independent cross-check run during validation: it agreed on 227/227, so nothing needed dropping. | Your exact words. The added sentence about ngspice states what ngspice actually did. |
| Music | Optional, at least 22 dB under the voice | A soft A-minor sine pad generated in numpy (no samples). It sits about 40 dB below the voice before normalisation, with a 2 s fade in and 2.5 s fade out. | Fills short pauses without competing with the voice. |
| Lower thirds | Bottom left | Shown for the first 5.6 s of each scene, above the subtitle area. | Keeps lower thirds and subtitles from overlapping. |
| Fonts | Inter or League Spartan if available | Neither is installed; Segoe UI (Windows) is used for overlays and cards, and Cascadia Mono for the terminal. | Closest clean sans-serif available offline. |
| Transitions | 250 ms cross-fades between scenes | 250 ms cross-fades between shots, including card ↔ page within a scene. | Smooth and quiet. |
| Live web app URL | Outro | The outro shows the Claude artifact URL. It is private until you make it public with **Share**. | It is the only hosted copy of the site. |

## Added sentences (for timing) and their sources

| Sentence | Source |
|---|---|
| "CircuitSight measures exactly that, with answers you can check." | Describes the project. |
| "This is the real run: 160 circuits, 636 tasks, 278 unique images." | `validation/generation_report.md` (160 accepted, 636 tasks, 278 unique images) and the captured run. |
| "Here, ngspice agrees on 227 of 227 netlists, and every stored answer is re-derived two independent ways." | `validation/validation_report.md` checks 7 and 4. |
| "Every task records its skill, tier, drawing style and the exact prompt, so you can sort by difficulty and open any board." | `task_schema.json` and the Explore page. |
| "Here, the LED points away from the battery's positive side, and the model still called it forward-biased." | `docs/FINDINGS.md` finding 2 (c0040-L0-R4). |
| "In design review, it misses 12.9% of real faults." | `docs/FINDINGS.md` finding 6; `results/summary.json`. |
| "The same container passes every validation check and all 183 tests." | `validation/docker_run.log` ("ALL CHECKS PASSED: True", "183 passed"). |

## Every number on screen or spoken, with its source

| Number | Where | Source |
|---|---|---|
| 636 tasks | scenes 3, 4, cards | `validation/validation_report.md` ("Tasks checked: 636"); generation report |
| 160 circuits, 278 unique images | scene 3 | `validation/generation_report.md` |
| 15 kinds of question | scene 5 | 15 skills (D1–D5, P1–P4, R1–R4 …) in `results/summary.json` / generation report |
| 2 to 30 parts per board (tiers L1–L5) | scene 3 | README, tiers L1 (2–3 parts) to L5 (20–30 parts) |
| 4 styles | scene 3 | clean, KiCad-like, sketch, scan (`circuitsight/render.py`) |
| ngspice 227/227 | scene 4 | `validation/validation_report.md` check 7; `validation/docker_run.log` |
| 100 % of injected bugs caught | scene 4 card | `validation/mutation_report.md` ("every mutation caught") |
| 636/636 verified | scene 4 card | `validation/validation_report.md` check 4 |
| 3.3 V | scene 5 | ESP32 GPIO limit used by rule D5 (`circuitsight/questions.py`) |
| 18.8 % (n = 16); blind guess 42.9 % | scene 6 | `docs/FINDINGS.md` finding 2; `results/summary.json` |
| 91 % (91.4 %, n = 70) → 60 % (60.0 %, n = 30) | scene 6 | `docs/FINDINGS.md` finding 3 |
| 12.9 % missed faults (n = 31) | scene 6 | `docs/FINDINGS.md` finding 6 |
| −0.9 pts (paired n = 111, CI −7.2 to +5.4) | scene 6 | `docs/FINDINGS.md` finding 1; `results/summary.json` → `switch_symbol_comparison` |
| 183 tests | scene 7 | `validation/docker_run.log` |
| ₹0 / zero rupees | scene 7 | free tiers only (README, TECHNICAL) |

All model numbers are for Gemini 3.5 Flash-Lite on the final drawings (332 of 636 tasks; see FINDINGS "Models and coverage").

## Privacy check

Headless capture has no browser chrome, tabs or profile. The video shows only the local site, the public GitHub README and the replayed logs. No `.env`, keys or e-mail addresses appear in any of them: the logs were scanned for key patterns, and the README page is the public repo.

## Not committed (large intermediates)

TTS audio, captured frames, the mixes and the regenerated benchmark stay in a scratch folder outside the repo.

## Quality checks (final render, 6 Dec 23:14 IST)

- File checks (ffmpeg): **1920×1080, 30 fps, H.264 High, yuv420p, AAC 48 kHz stereo 191 kb/s, 3:25.6, 41.3 MB**. The ebur128 integrated loudness measures **−14.4 LUFS** (LRA 3.5 LU). Video and audio come from one timeline, and every frame is placed at its sentence's measured start, so drift is 0 by construction.
- One frame every 5 s is saved in `video/check/` (41 frames), and every key zoom moment was inspected. Fixed after the first renders:
  - Subtitles were hard to read on white pages. They now sit on a dark rounded box.
  - Terminal zooms cut off the left of each line. They are now anchored on the left, so "ALL CHECKS PASSED" is fully visible.
  - Two zoom targets inside the lightbox were looked up before the lightbox opened. A target is now never looked up before an earlier click or page change. `render_log.json` lists no missing targets.
- Every zoom target, with its bounding box, scale and time, is in `video/render_log.json`.
