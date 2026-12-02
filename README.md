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
| `unique_answer` | exactly one pointer and one scale fit the question; on a panel exactly one boiler is over, all at least two ticks from their limits |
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
angles. Camera tilt, glare, blur and noise rise with the level. Which of these actually make the models fail
is measured in Step 3.

## Pilot results

To be filled in Step 3: the pilot set (`configs/pilot.json`, every question type at level 1 and level 3, seeds
that the reported set does not use) is run on free vision models before the reported set is evaluated. Its
scores, and any generator change made because of them, go here.

## Key findings

To be filled in Step 3.

## Hand check

To be filled in Step 3: every reported task is checked by a person against its image.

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
```

Free OpenRouter models allow 20 requests a minute and 50 a day per account (a failed attempt can count too).
The client keeps requests 3.2 s apart, stops at once when the daily limit is reached, retries a busy provider
at most twice, and caches every complete reply, so running the same command again sends only what is missing.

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

None in the generated tasks: every task is produced and checked by the pipeline. Rejected tasks are logged in
`rejected.jsonl` with the reasons.

## Limitations

- Linear scales only (most pressure gauges); non-linear scales are out of scope.
- The images are synthetic. Neither the models nor the MAAPAK reader have been measured on real plant photos
  yet; `read` accepts any photo, but its accuracy on real photos is not claimed.
- Images are byte-identical only when rendered inside the Docker image (fonts and libraries are pinned there).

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
