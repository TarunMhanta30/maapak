# MAAPAK (मापक) — Can AI read the dial?

**Innodata AI Hackathon 2026 · Track 2: Visual Problem & Model Evaluation · Team: Anonymous hackers**

Live demo (no install): https://tarunmhanta30.github.io/maapak/ · Live app (reads your own gauge photo): https://maapak.onrender.com (free server; the first visit wakes it in about a minute) · Demo video: linked on the submission form

MAAPAK is a task factory for industrial analog gauges. It draws realistic pressure gauges and thermometers,
photographed from an angle with glare on the glass, asks a question a plant operator would ask ("What does
PI-204 read?", "Which boiler is above its maximum?"), and proves the answer before a single pixel is drawn.
It tests free vision models on those tasks, and compares them with MAAPAK's own geometry-based reader, which
measures the needle against the printed scale and says CHECK MANUALLY instead of guessing. The MAAPAK app
shows all of it: read any gauge photo, see where the models fail, build a task live, check the answers by hand.

> Status: complete. The factory with its 10 checks, the MAAPAK reader, the model evaluation (pilot, reported
> run, hand check), the MAAPAK app (published on GitHub Pages and Render), the submission deck and the demo
> video.

## At a glance

| On the 10 reported tasks | Correct | Wrong |
|---|---|---|
| **MAAPAK reader** (runs locally, no AI model) | **10/10** | **0** (said CHECK MANUALLY 0 times) |
| Nemotron 3.5 Super VL (free, `nvidia/nemotron-3.5-super-vl:free`) | 3/10 | 7 |
| Nemotron 3 Nano Omni (free, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`) | 3/10 | 7 |

The models get near the needle but not to the last small division: Nemotron 3.5 Super VL was within one division of the true reading on 5/8 numeric tasks, within the tolerance (half a division) on 1/8. Details: Key findings.

## Problem statement

Most gauges in industrial plants are still analog, and plants are adding cameras, inspection robots and AI
assistants to read them. A misread gauge is not a typo: an operator told "boiler B-2 is fine" when it is above
its maximum is a safety incident. Yet vision models are known to struggle with exactly this kind of reading:
on ClockBench (Safar, 2025) the best model read analog clocks correctly 13.3% of the time against 89.1% for
people. Nobody can measure this for gauges at scale with hand-made photos, because every photo needs a trusted
answer. MAAPAK generates unlimited gauge tasks whose answers are known exactly, with the traps real gauges
set: two scales, a red peak pointer, scales that do not start at zero, gauges with different ranges side by side.

## Reported folders

- Tasks: `tasks/final` (10 tasks, built from `configs/final.json` with generator 1.1.0)
- Results: `results/final` (the free vision models and the MAAPAK reader on those 10 tasks)

## How the pipeline works

```
GAUGE SPEC (JSON: range, ticks, units, needles, red zone, tag, limits)
   │  the answer is computed here, before any pixel exists
   ▼
RENDER: every shape and letter goes through one camera homography (exact tilt, no resampling)
   ▼
CAMERA EFFECTS: glare on the glass, uneven light, vignette, blur, sensor noise (fixed seed)
   ▼
10 CHECKS → kept or rejected (rejected tasks are logged, never scored)
   ▼
TASK SET → models (image only) → scored against the proven answers
```

| Folder | What it does |
|---|---|
| `gen/families/gauge/` | scales (`scale.py`), camera (`camera.py`), dial assembly (`dial.py`), renderer (`render.py`), the five question types (`templates.py`), styles (`styles.py`) |
| `validate/` | the checks (`checks.py`), independent solver, fairness, render check, OCR legibility, mutation testing |
| `reader/` | the MAAPAK reader: dial finder, exact perspective correction, scale reading, pointers, plates, answers |
| `eval/` | OpenRouter client with cache and retries, prompt, scoring, reports |
| `factory/` | the command line: `generate`, `build`, `validate`, `gallery`, `mutate`, `eval`, `reproduce`, `fresh`, `report`, `check` |
| `configs/` | `sample20.json` (look-over set), `final.json` (the 10 reported tasks), `pool.json` (pilots) |
| `tools/track2-format-check/` | the organisers' format checker, unchanged |

### The five question types

| Type | Question | Trap it sets |
|---|---|---|
| `read_value` | read one needle on one scale | giving the nearest printed number instead of reading between numbers |
| `dual_scale` | read in the unit asked (bar/psi, kg/cm²/psi, °C/°F) | reading the other ring |
| `peak_hold` | read the current needle or the red drag pointer | reading the other pointer |
| `offset_scale` | compound vacuum/pressure or offset thermometer | counting from zero; dropping the minus sign |
| `safety_panel` | 3–4 boilers, different ranges, limits on tag plates: which one is over? | picking the needle turned furthest |

Each type comes at three levels: L1 frontal and clean; L2 12–24° tilt with glare; L3 24–36° tilt, glare
streaks, more blur and noise, finer ticks. The dial styles are `classic`, `modern` and `vintage`, plus `stix`,
which is held out: it is never used to tune the reader, so the reader's score on it shows how well it carries
over to dials it has not seen.

### The checks

| Check | What it proves |
|---|---|
| `schema` | fields and types; a number answer has `tolerance_abs` and the question states it |
| `data_first` | the data JSON is unchanged, and re-rendering it reproduces the image pixel for pixel |
| `independent_answer` | separately written code re-reads the dial from the data (printed numbers and pointer angles, the scale chosen by the question's own unit) and gets the same answer |
| `unique_answer` | exactly one pointer and one scale fit the question; on a panel exactly one boiler is over, all at least one small tick (twice the numeric tolerance) from their limits |
| `reader_agrees` | MAAPAK's reader, given only the image and the question, gives the same answer or says CHECK MANUALLY; a confident different answer fails the task |
| `render_matches_data` | each pointer is found in the clean render within 1° of the data |
| `fair_geometry` | tilt ≤ 40°, nothing cut off, no overlapping text, glare < 0.3 over what the answer needs, a readable number on each side of the pointer, ticks ≥ 4.5 px apart at model size |
| `legible_at_model_size` | Tesseract reads every text the answer needs at 768 px on the short side |
| `answer_not_in_question` | the answer is not written in the question |
| `shortcut_resistant` | no trap lands inside the answer's tolerance |

**Mutation testing.** `factory mutate` breaks valid tasks in 11 ways (wrong answer key, pointer drawn 6° off,
printed numbers shifted, glare on the pointer, a second needle, a second boiler over its limit, the answer in
the question, unreadable numbers, a 60° camera, data edited after rendering, a trap inside the tolerance) and
reports which checks catch each break. Every break must be caught.

### The MAAPAK reader

A second, completely separate way to read every task: from the PNG and the question only, like a model.

```
PHOTO
 ▼ 1 FIND DIAL ........ bright round regions with a dark rim, each fitted with an ellipse
 ▼ 2 FIND HUB ......... the widest dark blob near the middle (strict and loose thresholds, for glare)
 ▼ 3 UNDO TILT ........ exact: the hub and the rim ellipse give the plane's vanishing line (pole-polar),
 │                      a homography sends it to infinity, an affine map makes the rim a circle
 ▼ 4 TURN UPRIGHT ..... rotate the gap in the tick marks to the bottom
 ▼ 5 READ SCALE ....... dark and red ink separately; words → Tesseract (digits only); RANSAC line
 │                      value = m·angle + c; every number snapped to its major tick (0.1° precision)
 ▼ 6 POINTERS ......... rays from the hub every 0.25°: the dark needle and the red peak pointer,
 │                      refined to 0.1° with a median of cross-sections
 ▼ 7 ANSWER ........... the scale the question asks for (by unit), value ± error; on a panel each tag plate
                        is straightened with its dial's homography and read; SAFE / UNSAFE / CHECK MANUALLY
```

It never guesses: if its uncertainty is larger than the question's tolerance, or a scale, pointer or plate
cannot be read, it answers **CHECK MANUALLY**. `factory reader-eval` reports how often it is right, wrong and
abstaining, by question type, level and style, with the held-out style shown separately.

## How the tasks were made hard

Each type targets a known weakness: precise angle reading between printed numbers, choosing the right scale
or pointer, reasoning about a scale that does not start at zero, and comparing values rather than needle
angles. Camera tilt, glare, blur and noise rise with the level. Every needle sits at least one tolerance away
from every printed number, so the nearest printed number is never a right answer, and every task lists the
misreadings it sets as traps (computed with the answer), so each wrong answer can be named. What actually made
the models fail was measured: see Pilot results (which also led to the one generator change, a harder safety
panel) and Key findings.

## Design decisions, assumptions and model choices

- **Data first.** Every task is a JSON spec (scales, needles, plates, camera, effects). The answer and every
  trap are computed from it before anything is drawn, and the image is a pure function of it: re-rendering the
  stored data reproduces the PNG pixel for pixel (`data_first`).
- **One camera, exact geometry.** Every line, tick and glyph is sent through a single plane-to-image homography,
  so a tilted gauge is exact perspective, not a warped picture. That is what lets the reader undo the tilt
  exactly, and lets the checks measure fairness at the size a model sees (768 px on the short side).
- **Fair by construction.** Assumptions every reported task meets: numbers legible to OCR at model size, ticks at
  least 4.5 px apart, glare below 0.3 over anything the answer needs, tilt at most 40°, the needle at least one
  tolerance from any printed number, a tolerance of half a small division stated in the question, and on a panel
  every boiler at least one small division from its limit. A task that misses any of them is rejected and
  logged, never repaired by hand.
- **Task variation.** Five question types that each test a different reading skill (interpolating between
  numbers; choosing a scale by unit; choosing a pointer; a scale that starts below zero; comparing values across
  gauges with different ranges), three levels of camera tilt, glare, blur and noise, four dial styles (one held
  out of all tuning), and seeds for ranges, needle positions, labels, equipment names and backgrounds. Each type
  sets its own traps, so variation is in what has to be read, not only in how it looks.
- **An independent second reader.** The MAAPAK reader is classical computer vision (no trained model): it gets
  only the PNG and the question, shares no code with the renderer, and abstains when its uncertainty exceeds the
  tolerance. It is both the 10th check and the practical solution the benchmark motivates.
- **Model choices.** Free OpenRouter vision models only (no budget). We tried the four free models that take an
  image: `nvidia/nemotron-3.5-super-vl:free`, `nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free`,
  `google/gemma-4-26b-a4b-it:free` and `google/gemma-4-31b-it:free` (the Gemma models never answered: their free
  provider returned HTTP 429 to every request). The reported results contain every model that answered all 10
  tasks completely (At a glance lists them). Temperature 0, reasoning effort high, max_tokens 32000; a model cut
  off at that budget is run again on every task with a larger budget and, if needed, a lower effort, recorded
  in `run_config.json` (`max_tokens_by_model`, `reasoning_by_model`, `cut_off_attempts`). The prompt asks for
  the reading in the unit of the question and a final `ANSWER:` line.

## Validation evidence

- Checks: every task's 10 check results are in `tasks/<set>/checks/`; `generation_log.json` and `rejected.jsonl`
  list what was built, what was rejected and why (`tasks/final`, `tasks/pilot`).
- Mutation testing: `tasks/final/mutation_report.json` (11 kinds of deliberate break; every one must be caught).
- The reader: `results/final/reader/` and `results/pilot/reader/` (right, wrong, CHECK MANUALLY per task),
  `results/pilot/panel_check/` (the 1.1.0 panels).
- Models: `results/final/responses.csv`, every raw reply in `results/final/raw/`, failed attempts and retries in
  `results/final/retries.json`, settings in `run_config.json`, tables in `summary.md`.
- Failure cases: the per-task table in `results/final/summary.md` names the trap each wrong answer fell into.
- Manual fixes: none (see Manual interventions); the hand check records a verdict and changes nothing.
- Tests: `pytest` (in Docker: `docker run --rm -v "${PWD}:/app" --entrypoint python maapak -m pytest -q`).

## Pilot results

The pilot ran before the reported set was built: `configs/pilot.json`, 10 tasks (every question type at level 1 and level 3, on seeds the reported set does not use), generator 1.0.0, temperature 0, run 2026-12-02 10:21 UTC. Results: `results/pilot/` (summary, raw replies, retries).

| Model | Correct | Level 1 | Level 3 | Wrong answers that were the printed number nearest the needle |
|---|---|---|---|---|
| `nvidia/nemotron-3.5-super-vl:free` | 3/10 | 1/5 | 2/5 | 5 of 7 |
| `google/gemma-4-26b-a4b-it:free` | no reply: its free provider answered every request with HTTP 429 (rate limited) | | | |
| MAAPAK reader (local, not a language model) | 9/10 | 5/5 | 4/5 | never confidently wrong (1 CHECK MANUALLY) |

What the pilot showed, and what we changed because of it:

- **Reading between the printed numbers is the weakness.** 5 of the 7 wrong answers of `nemotron-3.5-super-vl:free` were the printed number nearest the needle. No change was needed: every numeric needle already sits at least one tolerance away from every printed number.
- **Camera angle and glare did not decide it.** 1/5 correct straight on (level 1) against 2/5 at 24-36° tilt with glare (level 3). The levels were kept as they were; the reported set uses levels 2 and 3.
- **The safety panel was too easy: 2/2 solved.** The boiler over its maximum was 2-6 small divisions above it, which can be seen without reading the scale. **Generator 1.1.0** puts it 1-3 divisions above, makes one safe boiler a close call 1-2 divisions below its maximum, and sets the fairness margin of the `unique_answer` check to one small division, twice the tolerance of the numeric questions (it was two). Panels built with 1.1.0 from `configs/panel_check.json` still pass every check (13 accepted), and the MAAPAK reader answered 12 of them correctly and was wrong 0 times (1 CHECK MANUALLY; `results/pilot/panel_check/`).
- The reported set (`tasks/final`) was built with 1.1.0, after these changes. Its seeds and its rule (the first seed from a fixed start that passes every check) were fixed in Step 1, before any model was run.
- `google/gemma-4-26b-a4b-it:free` gave no reply in the pilot (its free provider was rate limited), so the reported run also tries other free vision models.

## Key findings

Measured on the 10 reported tasks (`results/final`, generator 1.1.0, temperature 0, max_tokens 32000, reasoning effort high (`nemotron-3-nano-omni-30b-a3b-reasoning:free`: max_tokens 65536, reasoning off (effort none): its replies were cut off at the default settings, so every task was run again with these), run 2026-12-03 10:23 UTC) with 2 free vision models. Every table is in `results/final/summary.md`; every raw reply is in `results/final/raw/`.

1. **Free vision models cannot be trusted to read a gauge.** Correct answers: `nemotron-3.5-super-vl:free` 3/10 (95% CI 11%-60%), `nemotron-3-nano-omni-30b-a3b-reasoning:free` 3/10 (95% CI 11%-60%). The MAAPAK reader, which measures the needle angle against the printed scale, read 10/10 correctly and was confidently wrong 0 times (it said CHECK MANUALLY 0 times).
2. **They get near the needle, but not to the last small division.** 4 of the 13 wrong numeric answers were the printed number nearest the needle. Within one small division of the true reading: `nemotron-3.5-super-vl:free` 5/8, `nemotron-3-nano-omni-30b-a3b-reasoning:free` 3/8; within the tolerance (half a division): `nemotron-3.5-super-vl:free` 1/8, `nemotron-3-nano-omni-30b-a3b-reasoning:free` 2/8. A wrong reading missed by a median of `nemotron-3.5-super-vl:free` 1.0, `nemotron-3-nano-omni-30b-a3b-reasoning:free` 2.75 small divisions.
3. **Camera angle and glare are not the main problem; the dial is.** By level: level 2: `nemotron-3.5-super-vl:free` 2/5, `nemotron-3-nano-omni-30b-a3b-reasoning:free` 2/5; level 3: `nemotron-3.5-super-vl:free` 1/5, `nemotron-3-nano-omni-30b-a3b-reasoning:free` 1/5. In the pilot, straight-on gauges with no glare (level 1) were no easier: `nemotron-3.5-super-vl:free` 1/5.
4. **Comparing is easier than reading.** `nemotron-3.5-super-vl:free` found the boiler over its maximum in 2/2 panels (pilot, before the margin was tightened: 2/2) but read 1/8 numeric gauges correctly; `nemotron-3-nano-omni-30b-a3b-reasoning:free` found the boiler over its maximum in 1/2 panels but read 2/8 numeric gauges correctly. Deciding over or under a printed limit needs less precision than giving a value. A wrong panel answer is a missed alarm: the boiler really over its maximum gets an all-clear. Missed: `nemotron-3.5-super-vl:free` 0 of 2 panels, `nemotron-3-nano-omni-30b-a3b-reasoning:free` 1 of 2 panels; MAAPAK reader 0 of 2.
5. **The traps they fell into, besides the nearest number:** picked the needle turned furthest, ignoring each gauge's own range: 1.
6. 1 reply had no final `ANSWER:` line and was scored wrong (the full replies are in `results/final/raw/`).

10 tasks give wide confidence intervals (shown above): read these findings as how the models failed on these tasks, not as a leaderboard.

## Hand check

Every reported task is checked by a person (Tarun Mhanta) in the app's Hand check tab: the person compared the reference answer with the image and with zoomed views of the needle tip, the printed numbers on either side of it and, on panels, each boiler's plate, then marks the reference as matching the picture or not. Verdicts are saved with the time to `tasks/final/hand_check.json`. 10 of 10 references match the picture.

| Task | Reference | Hand check | Checked by | Note |
|---|---|---|---|---|
| `gauge-read_value-d2-classic-s01200` | 2.875 ± 0.25 kg/cm² | matches the picture | Tarun Mhanta, 2026-12-03 05:11 UTC |  |
| `gauge-read_value-d3-vintage-s01301` | 1.075 ± 0.05 bar | matches the picture | Tarun Mhanta, 2026-12-03 05:11 UTC |  |
| `gauge-dual_scale-d2-vintage-s11200` | 5.125 ± 0.25 kg/cm² | matches the picture | Tarun Mhanta, 2026-12-03 05:11 UTC |  |
| `gauge-dual_scale-d3-vintage-s11300` | 14.375 ± 0.25 bar | matches the picture | Tarun Mhanta, 2026-12-03 05:11 UTC |  |
| `gauge-peak_hold-d2-vintage-s21200` | 30.0 ± 2.5 psi | matches the picture | Tarun Mhanta, 2026-12-03 05:12 UTC |  |
| `gauge-peak_hold-d3-classic-s21300` | 4.625 ± 0.25 kg/cm² | matches the picture | Tarun Mhanta, 2026-12-03 05:12 UTC |  |
| `gauge-offset_scale-d2-modern-s31200` | 63.75 ± 2.5 °C | matches the picture | Tarun Mhanta, 2026-12-03 05:12 UTC |  |
| `gauge-offset_scale-d3-vintage-s31300` | 2.65 ± 0.1 bar | matches the picture | Tarun Mhanta, 2026-12-03 05:12 UTC |  |
| `gauge-safety_panel-d2-modern-s41200` | B-6 | matches the picture | Tarun Mhanta, 2026-12-03 05:12 UTC |  |
| `gauge-safety_panel-d3-modern-s41300` | B-5 | matches the picture | Tarun Mhanta, 2026-12-03 05:12 UTC |  |

## The MAAPAK app

A web app over everything above, in the design of `docs/DESIGN.md` (dark canvas, one yellow accent). It runs
locally with the commands under Run in Docker (`maapak app`, then open http://localhost:8090). It is also
published twice, so it opens without installing anything (the addresses are at the top of this README):

- **GitHub Pages**, always on: the static copy `site/` (written by `maapak site`) with the reported results,
  the reading MAAPAK made of every reported task, and the factory's tasks built ahead (`site/factory`, written
  by `maapak catalogue`: every question type × level for seeds 1 to 8, with the same 10 checks).
- **Render**, free plan (`render.yaml`): the same page served by the app in public mode (`maapak start`), which
  also reads an uploaded photo live. The free server has 512 MB and a tenth of a CPU and sleeps after 15
  minutes without visitors, so the first visit takes about a minute, and a reading about a minute for one dial
  and about four for a panel (measured under the same limits; it peaked at 266 MB). Building a task (about
  600 MB for a panel), asking a model (no key is stored on the server) and saving hand-check verdicts are off
  there; they work in the local app.

The page has four tabs:

- **Read a gauge**: pick a reported gauge or upload a photo, ask a question, set a limit. MAAPAK shows the
  reading ± its uncertainty, SAFE / UNSAFE / CHECK MANUALLY, the four stages of how it read it, and, for a
  reported task, the reference and what each free model answered. With a key, a free model can be asked too.
- **AI vs MAAPAK**: the reported results: scores, the findings, accuracy by question type, how close the
  numeric answers got (within ½, 1, 2, 4 small divisions), how the wrong answers went wrong, the pilot, and
  every task with every answer.
- **Task factory**: choose a question type, level, dial style and seed; the factory computes the answer, draws
  the photo, runs the 10 checks and lists the traps and what the MAAPAK reader read. Seeds that cannot give a
  fair task are skipped and shown. The online copies cannot run the factory, so they open the same choices
  from the tasks built ahead (seeds 1 to 8, dial style from the seed); any other seed builds in the local app.
  Below the builder are the 20 tasks of the evaluation (10 reported, 10 pilot).
- **Hand check**: each reported task with zoomed views of the needle tip, the printed numbers on either side
  and the plates, and how the reference is read; a person marks it as matching the picture or not.

The first tab opens with the summary and a live gauge; the other tabs open on their own content, and the
column of choices stays in view while the results scroll. Every page ends with the team. The server is the
Python standard library (`app/server.py`); the page is plain HTML, CSS and JavaScript with the fonts bundled,
so nothing is loaded from other sites.

## Run in Docker

Only Docker is needed. Commands are written for PowerShell or bash (`${PWD}` is the repository folder). The
OpenRouter key is read from the `OPENROUTER_API_KEY` environment variable and passed with `-e`; it is never
written to a file.

```bash
docker build -t maapak .

# 1. Rebuild the 10 reported tasks from their seeds, prove they are identical, then run the models on them
#    (and the MAAPAK reader, which needs no key). Choose the models with --models: any OpenRouter model IDs,
#    comma-separated. A model that needed its own reply budget or reasoning effort in the reported run gets it
#    again (from results/final/run_config.json). Results go to out/rebuild/results.
docker run --rm -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak reproduce --tasks tasks/final --models "nvidia/nemotron-3.5-super-vl:free,nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"

# 2. Build, check and evaluate one brand-new task. Choose the seed with --seed (any whole number), the question
#    type with --template (read_value, dual_scale, peak_hold, offset_scale, safety_panel), the level with
#    --difficulty (1, 2 or 3) and the models with --models. Output goes to out/fresh.
docker run --rm -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak fresh --seed 7 --template dual_scale --difficulty 3 --models "nvidia/nemotron-3.5-super-vl:free,nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
```

Other commands:

```bash
# which free OpenRouter models take an image today (no key needed), and how many free requests the key has left
docker run --rm maapak models
docker run --rm -e OPENROUTER_API_KEY maapak quota
# build a task set from a spec, re-check it, look at it, break it on purpose (every break must be caught)
docker run --rm -v "${PWD}:/app" maapak generate --spec configs/sample20.json --out tasks/sample20
docker run --rm -v "${PWD}:/app" maapak validate --tasks tasks/sample20
docker run --rm -v "${PWD}:/app" maapak gallery --tasks tasks/sample20
docker run --rm -v "${PWD}:/app" maapak mutate --tasks tasks/sample20
# run models (and the reader) on any task folder; a stopped run resumes where it stopped (replies are cached)
docker run --rm -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak eval --tasks tasks/pilot --out results/pilot --models "nvidia/nemotron-3.5-super-vl:free,nvidia/nemotron-3-nano-omni-30b-a3b-reasoning:free"
# the MAAPAK reader: score it on a task folder, or read any gauge photo (stage images go to out/read)
docker run --rm -v "${PWD}:/app" maapak reader-eval --tasks tasks/sample20
docker run --rm -v "${PWD}:/app" maapak read --image path/to/gauge.png --limit 8
# write the README's At a glance, Pilot results, Key findings and Hand check sections from the results
docker run --rm -v "${PWD}:/app" maapak readme
# the MAAPAK app on http://localhost:8090 (the key is only needed to ask a model live), and its static copy
docker run --rm -p 127.0.0.1:8090:8090 -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak app
# the factory's tasks for the online copies (5 question types x 3 levels x seeds 1-8, about 5 minutes), then the
# static copy around them
docker run --rm -v "${PWD}:/app" maapak catalogue --seeds 1-8 --workers 4
docker run --rm -v "${PWD}:/app" maapak site
# the public mode that Render runs: the static copy plus live reading of an uploaded photo (no key, nothing saved)
docker run --rm -p 127.0.0.1:8090:8090 -v "${PWD}:/app" maapak app --public
# after deploying, link the static copy and the README to the live app (kept in configs/deploy.json)
docker run --rm -v "${PWD}:/app" maapak site --live-url https://YOUR-SERVICE.onrender.com
```

Free OpenRouter models allow 20 requests a minute and 50 a day per account. The client starts requests at
least 3.2 s apart, stops at once when the daily limit is reached, and caches every complete reply, so running
the same command again sends only what is missing. A busy provider (HTTP 429 from the model's host) is retried
twice per request and again in up to two later passes; in our runs those 429s did not count toward the daily
limit. `--drop-incomplete` keeps in the results folder only the models that answered every task.

## Reused components

- The organisers' format checker (`tools/track2-format-check/`), unchanged.
- Open-source libraries: matplotlib (Agg renderer, DejaVu and STIX fonts it ships), NumPy, SciPy, Pillow,
  OpenCV, Tesseract with pytesseract, requests, pytest.
- From our own earlier Track 2 prototype (JAAL, on the `jaal-v1` branch): the seeded random number generator,
  the task builder and check runner, and the OpenRouter client, adapted for gauges.
- `docs/DESIGN.md`: the visual style guide used for the demo UI, from OpenDesignMD (MIT licence, © 2026 Fudge and
  VoltAgent). It describes the public look of clickhouse.com; MAAPAK is not affiliated with ClickHouse and uses
  none of its names, logos or fonts (Inter and JetBrains Mono are open-source).
- Fonts bundled with the app: Inter and JetBrains Mono, from Fontsource (SIL Open Font License 1.1; the
  licence texts are in `app/static/`).
- Development used an AI coding assistant (Claude); all design decisions and every output were reviewed by
  the team.

## Manual interventions

None in the generated tasks: every task is produced and checked by the pipeline, and no task, image or answer
was edited by hand. Rejected tasks are logged in `rejected.jsonl` with the reasons. The generator was changed
once because of the pilot (1.0.0 to 1.1.0, see Pilot results), before the reported set was built. The hand
check is a person comparing each reference answer with its picture; it records a verdict and changes nothing.

## Limitations

- Linear scales only (most pressure gauges); non-linear scales are out of scope.
- The images are synthetic. Neither the models nor the MAAPAK reader have been measured on real plant photos
  yet; `read` accepts any photo, but its accuracy on real photos is not claimed.
- Images are byte-identical only when rendered inside the Docker image (fonts and libraries are pinned there).
- Only free OpenRouter vision models were evaluated (we had no budget for paid frontier models). Free models
  allow 50 requests a day, and their providers are often busy, so a model that never answered is reported as
  such rather than scored. Paid frontier models may do better; the same commands run them with `--models`.
- 10 reported tasks (as the guide asks) give wide confidence intervals; the pilot and the per-trap analysis
  show how the models fail, not a precise ranking.

## Team contributions

**Team: Anonymous hackers** (Innodata AI Hackathon, Track 2: Visual Task Factory)

| Member | Role | Contribution |
|---|---|---|
| Tarun Mhanta (`TarunMhanta30`) | Team leader | Chose the domain and the problem, directed the design, reviewed the images, runs the evaluation and the hand check. Development used an AI coding assistant, as disclosed under Reused components. |
| Atharv Nimbargi | Frontend and testing | Responsible for the demo UI and visual design review (design.md), and for testing the pipeline and the reported tasks. |
| Shivprasad Dornal | Frontend and testing | Responsible for the demo UI and visual design review (design.md), and for testing the pipeline and the reported tasks. |

## Slides

- `docs/MAAPAK_slides.pdf` (and `.pptx`): 5 slides on the organisers' template (title and team, the idea, the
  process flow, the app, the deliverables and results). The Track 2 format allows at most 5 slides in the
  repository.
- The full 11-slide deck on the same template (adding the opportunity, features, architecture, technologies and
  cost) was uploaded as a PDF with the Hack2skill submission form.

## License

MIT (see `LICENSE`).
