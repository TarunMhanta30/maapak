# MAAPAK (मापक) — Can AI read the dial?

**Innodata AI Hackathon 2026 · Track 2: Visual Problem & Model Evaluation · Team: Anonymous hackers**

MAAPAK is a task factory for industrial analog gauges. It draws realistic pressure gauges and thermometers,
photographed from an angle with glare on the glass, asks a question a plant operator would ask ("What does
PI-204 read?", "Which boiler is above its maximum?"), and proves the answer before a single pixel is drawn.
It then tests frontier vision models on those tasks, and (from Step 2) compares them with MAAPAK's own
geometry-based reader.

> Status: **Steps 1–2 of 5 are built: the gauge factory with its 10 checks, and the MAAPAK reader. Step 3,
> the model evaluation, is running** (free OpenRouter vision models are limited to 50 requests a day, so it
> takes two days). The demo UI and deck (Step 4) and the video (Step 5) follow. Sections that need those steps
> say so.

## Problem statement

Most gauges in industrial plants are still analog, and plants are adding cameras, inspection robots and AI
assistants to read them. A misread gauge is not a typo: an operator told "boiler B-2 is fine" when it is above
its maximum is a safety incident. Yet vision models are known to struggle with exactly this kind of reading:
on ClockBench (Safar, 2025) the best model read analog clocks correctly 13.3% of the time against 89.1% for
people. Nobody can measure this for gauges at scale with hand-made photos, because every photo needs a trusted
answer. MAAPAK generates unlimited gauge tasks whose answers are known exactly, with the traps real gauges
set: two scales, a red peak pointer, scales that do not start at zero, gauges with different ranges side by side.

## Reported folders

- Tasks: `tasks/final` (generated in Step 3 from `configs/final.json`)
- Results: `results/final` (written in Step 3)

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

Measured on the 10 reported tasks (`results/final`, generator 1.1.0, temperature 0, run 2026-12-02 11:45 UTC) with 1 free vision models. Every table is in `results/final/summary.md`; every raw reply is in `results/final/raw/`.

1. **Free vision models cannot be trusted to read a gauge.** Correct answers: `nemotron-3.5-super-vl:free` 3/10 (95% CI 11%-60%). The MAAPAK reader, which measures the needle angle and the printed scale, read 10/10 correctly and was confidently wrong 0 times (it said CHECK MANUALLY 0 times).
2. **They do not read between the printed numbers.** 4 of the 7 wrong numeric answers were the printed number nearest the needle. A wrong reading missed by a median of `nemotron-3.5-super-vl:free` 1.0 small divisions (the tolerance is half a division). Even with a tolerance four times looser, two divisions, the numeric answers within it would be: `nemotron-3.5-super-vl:free` 7/8.
3. **Camera angle and glare are not the main problem; the dial is.** By level: level 2: `nemotron-3.5-super-vl:free` 2/5; level 3: `nemotron-3.5-super-vl:free` 1/5. In the pilot, straight-on gauges with no glare (level 1) were no easier: `nemotron-3.5-super-vl:free` 1/5.
4. **On the safety panel, a wrong answer is a missed alarm.** Exactly one boiler is over its maximum; naming any other boiler gives the real one an all-clear. Missed: `nemotron-3.5-super-vl:free` 0 of 2 panels; MAAPAK reader 0 of 2.
6. 1 replies had no final `ANSWER:` line and were scored wrong (the full replies are kept in `results/final/raw/`).

10 tasks give wide confidence intervals (shown above): read these findings as how the models failed on these tasks, not as a leaderboard.

## Hand check

Every reported task was read by eye by a team member (Tarun Mhanta), from the image alone, before the reference answer was shown (`hand-check` command; the person types a reading, then sees the reference). The readings are kept in `tasks/final/hand_check.json`.

| Task | Read by eye | Reference | Result | Note |
|---|---|---|---|---|
| `gauge-read_value-d2-classic-s01200` | ya its correct | 2.875 ± 0.25 kg/cm² | **different** | PI-496 |
| `gauge-read_value-d3-vintage-s01301` | Almost 1.1 | 1.075 ± 0.05 bar | **different** | PI-386 |
| `gauge-dual_scale-d2-vintage-s11200` | Yeah the needle is A little bit above 70 kg/cm | 5.125 ± 0.25 kg/cm² | **different** | PI-395 |
| `gauge-dual_scale-d3-vintage-s11300` | PSI | 14.375 ± 0.25 bar | **different** | PI-248 |
| `gauge-peak_hold-d2-vintage-s21200` | 30 | 30.0 ± 2.5 psi | agrees |  |
| `gauge-peak_hold-d3-classic-s21300` | I think 4.60 | 4.625 ± 0.25 kg/cm² | **different** | PI-444 |
| `gauge-offset_scale-d2-modern-s31200` | 64 | 63.75 ± 2.5 °C | agrees |  |
| `gauge-offset_scale-d3-vintage-s31300` | 2.3 ABOVE LITTLE BIT | 2.65 ± 0.1 bar | **different** | PI-129 |
| `gauge-safety_panel-d2-modern-s41200` | I think B-4 | B-6 | **different** | Yeah you are correct. It is 8.6 in B-6 |
| `gauge-safety_panel-d3-modern-s41300` | B-6 | B-5 | **different** | B-5 |

## Run in Docker

Only Docker is needed. Commands are written for PowerShell or bash (`${PWD}` is the repository folder). The
OpenRouter key is read from the `OPENROUTER_API_KEY` environment variable and passed with `-e`; it is never
written to a file.

```bash
docker build -t maapak .

# 1. Rebuild the 10 reported tasks from their seeds, prove they are identical, then run the models on them
#    (and the MAAPAK reader, which needs no key). Choose the models with --models: any OpenRouter model IDs,
#    comma-separated. Results go to out/rebuild/results.
docker run --rm -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak reproduce --tasks tasks/final --models "nvidia/nemotron-3.5-super-vl:free,google/gemma-4-26b-a4b-it:free"

# 2. Build, check and evaluate one brand-new task. Choose the seed with --seed (any whole number), the question
#    type with --template (read_value, dual_scale, peak_hold, offset_scale, safety_panel), the level with
#    --difficulty (1, 2 or 3) and the models with --models. Output goes to out/fresh.
docker run --rm -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak fresh --seed 7 --template dual_scale --difficulty 3 --models "nvidia/nemotron-3.5-super-vl:free,google/gemma-4-26b-a4b-it:free"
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
docker run --rm -e OPENROUTER_API_KEY -v "${PWD}:/app" maapak eval --tasks tasks/pilot --out results/pilot --models "nvidia/nemotron-3.5-super-vl:free,google/gemma-4-26b-a4b-it:free"
# the MAAPAK reader: score it on a task folder, or read any gauge photo (stage images go to out/read)
docker run --rm -v "${PWD}:/app" maapak reader-eval --tasks tasks/sample20
docker run --rm -v "${PWD}:/app" maapak read --image path/to/gauge.png --limit 8
# hand check: a person reads every reported gauge by eye before seeing the answer (interactive, so docker run -it)
docker run --rm -v "${PWD}:/app" maapak hand-check --tasks tasks/final --sheet
docker run -it --rm -v "${PWD}:/app" maapak hand-check --tasks tasks/final --by "Your Name"
# write the README's Pilot results, Key findings and Hand check sections from the results folders
docker run --rm -v "${PWD}:/app" maapak readme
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
- Development used an AI coding assistant (Claude); all design decisions and every output were reviewed by
  the team.

## Manual interventions

None in the generated tasks: every task is produced and checked by the pipeline, and no task, image or answer
was edited by hand. Rejected tasks are logged in `rejected.jsonl` with the reasons. The generator was changed
once because of the pilot (1.0.0 to 1.1.0, see Pilot results), before the reported set was built. The hand
check is a person reading each image; it changes nothing.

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

The deck follows the organisers' submission template (Step 4).

## License

MIT (see `LICENSE`).
