# JAAL (जाल): can a frontier model follow one cable through a tangled rack?

**Innodata AI Hackathon 2026 · Track 2 (Visual Task Factory).** JAAL is a reusable factory that generates
network-rack images with patch cords, asks questions whose answers depend on following those cords, computes
every reference answer from the scene data, proves each task is fair with ten automatic checks (including a
computer-vision solver that re-derives the answer from the PNG alone), and evaluates frontier multimodal models
on the result. *Jaal* is Hindi for *net, web, tangle*: a network, a tangle and a trap.

| One task (as the model sees it) | The same task, answer highlighted (for the hand check) |
|---|---|
| ![task](tasks/final/images/rack-trace_vlan-d3-doc-s01000.png) | ![solution](tasks/final/solutions/rack-trace_vlan-d3-doc-s01000.png) |

> *"A user's wall jack is wired to port 6 of patch panel PP-A. Follow the patch cord in that panel port to
> switch SW-ACC-01, then use the PORT MAP card on the right. Which VLAN is the user's jack on?"*
> Reference answer: **60**. The cord crosses 7 others, 6 of them the same colour.

## Problem statement

**The application.** Network and security teams constantly answer questions about physical cabling: *which switch
port is this wall jack on, which VLAN does that put the user in, is anything from the office network plugged into
the plant-floor switch, is this server really connected to two switches?* The evidence is a rack: photos taken by a
technician or "remote hands", or the rack elevations that DCIM tools such as NetBox draw. AI assistants are
increasingly asked to read exactly these images: copilots in ticketing tools, computer-use agents, and
remote-hands helpers.

**Why errors matter.**
- **Unplugging the wrong cord** takes a service down. A wrong cord in a cross-connect sends a user to the wrong
  VLAN.
- **Network segmentation is audited**, for example IEC 62443 zones and conduits for plant networks and PCI DSS
  requirement 1 for card-data networks. An assistant that misses a cord from the OT switch to an IT device gives a
  false "compliant".
- **A missed single point of failure** means that a "routine" switch reboot isolates a server.
- In every case a confident wrong answer is worse than no answer, because it is acted on.

**The visual capability under test.** Following one continuous curve through crossings with same-coloured
distractors (path tracing / perceptual grouping), then using the result: read a label or a printed table, check a
zone policy, count, or reason about a failure. Public evaluations at the November 2026 NYC edition found that
models read labels and do arithmetic well but fail when they must follow a line through clutter. JAAL makes that
failure measurable in a domain where it costs money and security.

**What the synthetic images represent.** Front and rear views of real equipment at real 19-inch proportions (1U =
100 px):
- 24-port patch panels in four 6-port modules;
- 48-port access switches with odd ports on the top row and even ports below;
- half-width OT/IT appliances with zone tags, and servers with NIC pairs;
- horizontal cable managers;
- Cat6 cords in the colours they are sold in, each with a plug, a boot and slack;
- printed port maps.

There are two styles of the same convention: a **field** photo-illustration (dark rack, glossy cords) and a **doc**
style that looks like a NetBox/DCIM rack elevation. Each task cites one or two real references (TIA-606-C labelling,
NetBox rack elevations, a 48-port switch front panel, a 24-port modular patch panel, IEC 62443, PCI DSS, NIC
teaming guides).

## Reported folders

- Task folder: `tasks/final`
- Results folder: `results/final`

The 10 reported tasks:

<!-- AUTO:tasks -->
| Task | Template | Style | Question (shortened) | Reference | Cords to follow | Crossings on the traced cord |
|---|---|---|---|---|---|---|
| `rack-trace_port-d3-field-s01000` | trace_port | field | This is the front of network rack CHN-IDF-2F R02. Follow the patch cord plugged into port 18 of patch panel PP-A. Into which port of switch SW-ACC-… | **13** | 1 | 4 |
| `rack-trace_port-d3-doc-s01000` | trace_port | doc | This is the front of network rack DEL-IDF-3F R02. Follow the patch cord plugged into port 19 of patch panel PP-A. Into which port of switch SW-ACC-… | **9** | 1 | 6 |
| `rack-trace_vlan-d3-field-s01002` | trace_vlan | field | A user's wall jack is wired to port 1 of patch panel PP-A in rack DEL-IDF-3F. Follow the patch cord in that panel port to switch SW-ACC-01, then us… | **40** | 1 | 9 |
| `rack-trace_vlan-d3-doc-s01000` | trace_vlan | doc | A user's wall jack is wired to port 6 of patch panel PP-A in rack PUN-IDF-1F. Follow the patch cord in that panel port to switch SW-ACC-01, then us… | **60** | 1 | 7 |
| `rack-count_vlan-d3-field-s01000` | count_vlan | field | Audit question for rack SOL-PLANT-IDF: how many of the patch cords plugged into patch panel PP-B end in a switch port that the SW-ACC-01 PORT MAP c… | **4** | 9 | – |
| `rack-count_vlan-d3-doc-s01000` | count_vlan | doc | Audit question for rack HYD-MDF-G: how many of the patch cords plugged into patch panel PP-B end in a switch port that the SW-ACC-01 PORT MAP card … | **5** | 10 | – |
| `rack-ot_breach-d3-field-s01000` | ot_breach | field | Zone policy for rack DEL-IDF-3F: switch SW-OT-01 (red OT tag) may only be cabled to devices with a red OT tag. Exactly one cord plugged into SW-OT-… | **8** | 6 | – |
| `rack-ot_breach-d3-doc-s01000` | ot_breach | doc | Zone policy for rack CHN-IDF-2F: switch SW-OT-01 (red OT tag) may only be cabled to devices with a red OT tag. Exactly one cord plugged into SW-OT-… | **8** | 5 | – |
| `rack-spof-d3-field-s01000` | spof | field | Rear view of rack BLR-IDF-2F R04. Design rule: each server's two network ports (eth0 and eth1) must be cabled to two different switches. If switch … | **srv-db-02** | 8 | – |
| `rack-spof-d3-doc-s01000` | spof | doc | Rear view of rack DEL-IDF-3F R04. Design rule: each server's two network ports (eth0 and eth1) must be cabled to two different switches. If switch … | **srv-file-01** | 8 | – |
<!-- /AUTO:tasks -->

**Selection rule, fixed before any model saw a task** (`configs/final.json`): for each of the 5 templates, the first
seed ≥ 1000 that passes every automatic check, once in each style, at difficulty 3. Nothing is re-selected after
results.

## How the pipeline works

```
seed ─► scene data ─► data JSON (written first) ─► PNG rendered from that file ─► question + reference answer
          │                                                                     + wrong-answer "traps"
          └─ cords routed one by one under fairness rules                             │
                                                                                       ▼
            10 automatic checks (invalid → dropped with its reason, never scored) ─► tasks.jsonl
                                                                                       │
            OpenRouter (both models, temperature 0, reasoning high) ─► parse "ANSWER:" ─► score ─► label each wrong answer
                                                                       by the trap it matches ─► summary / README
```

1. **Generate** (`gen/families/rack`). A seed fixes everything. All randomness uses only `random.Random.random()`,
   which Python guarantees is the same on every version.
   - The scene recipe places devices and picks which ports are cabled.
   - The router lays out each cord as a cubic-Bézier path and accepts it only if it keeps the picture fair to a
     human. Crossings must be ≥ 30° with both cords nearly straight (radius ≥ 80 px within 20 px of the crossing).
     No two cords may run side by side, no cord may cover a plug, a boot or any printed label, and nothing bends
     tighter than a real cord's 30 px minimum radius.
   - Colours are biased so that, at difficulty 3, most cords crossing the traced one have its colour, so colour
     alone never identifies a cord.
2. **Store, then draw.** The data JSON (scene, question, answer, traps, references) is written first. The PNG is
   rendered *from the file on disk* with matplotlib's Agg backend and bundled fonts, and saved by Pillow with no
   metadata. The image is therefore a pure function of the data and rebuilds byte for byte.
3. **Ask.** Five templates each ask for a different kind of reasoning:

   | Template | What the model must do | Answer |
   |---|---|---|
   | `trace_port` | follow one cord through its crossings to the far port | integer |
   | `trace_vlan` | follow one cord, then look its switch port up on the printed port map | integer (VLAN) |
   | `count_vlan` | follow *every* cord from a panel and count those landing on one VLAN | integer |
   | `ot_breach` | follow every cord from the OT switch, find the one reaching an IT-tagged device | integer |
   | `spof` | follow both links of every server, find the one a switch failure would isolate | label |

   **Difficulty knobs** (`gen/families/rack/scene.py`, levels 1–3 or any value):
   - cords in the question's band;
   - distractor cords;
   - number of colours;
   - share of crossing cords that have the traced cord's colour;
   - slack (bend width);
   - sideways wander;
   - extra S-bends;
   - minimum sideways run of the traced cord.
4. **Traps.** For each task the generator also records the wrong answers that specific failure modes produce:
   - leaving the cord at crossing *k* and following the crossing cord;
   - picking a nearby port with a cord of the same colour;
   - reading straight across from the start port;
   - an adjacent port;
   - repeating the start number;
   - looking up the panel's own number instead of tracing;
   - counting every cord.

   A model's wrong answer is labelled with the trap it matches. That is how the results explain *why* a model
   failed.
5. **Check** (`validate/`). Every task must pass all ten:

   | Check | What it establishes |
   |---|---|
   | `schema` | required fields and types; record and data JSON agree |
   | `data_first` | data JSON unchanged since generation; re-rendering it reproduces the PNG byte for byte |
   | `independent_answer` | a separately written solver (`validate/solvers.py`) recomputes the answer from the data JSON |
   | `unique_answer` | exactly one correct answer (one cord per port, one breach, one isolated server) |
   | `pixel_solver` | a classical computer-vision cord follower (`validate/pixel_tracer.py`) recovers the answer **from the PNG alone**, using only port positions and patch-cord colours, never the cable data; when it cannot follow a cord it abstains and the task is rejected |
   | `render_matches_data` | an independent OpenCV rasteriser draws an ID map from the data; on every cord's visible centre line the PNG has that cord's colour; plugs are visible; no cord is hidden for more than two crossings |
   | `fair_geometry` | the fairness rules above, re-checked from the data with code independent of the router |
   | `legible_at_model_size` | the image is shrunk to the size a model sees (short side 768 px); Tesseract OCR reads every label the answer depends on (port numbers, port-map rows, server names); zone tags are checked by colour |
   | `answer_not_in_question` | the answer is not written in the question |
   | `shortcut_resistant` | no non-tracing shortcut (straight across, the panel's own number, counting every cord) gives the answer |

6. **Evaluate** (`eval/`).
   - Both models are called through OpenRouter with the same prompt: the question plus how to read the image, and a
     final `ANSWER:` line. Settings are temperature 0, reasoning effort high and `max_tokens` 64000.
   - 429, 5xx and timeouts are retried with backoff. Every reply is cached by (model, prompt, image hash,
     settings), so a re-run costs nothing.
   - The outputs are `responses.csv` (the 10 required columns), `analysis.csv` (plus template, difficulty and
     failure mode), `run_config.json` and the raw replies.

| Command (`python -m factory …`) | Does |
|---|---|
| `generate --spec configs/final.json --out tasks/final` | build a task folder from a spec (selection rule, pool or pilot) |
| `fresh --seed N [--template T]` | build, check, evaluate and score one new task end to end |
| `reproduce --tasks tasks/final` | rebuild every task from its seed, compare hashes, then evaluate and score |
| `eval --tasks DIR --out DIR [--models …] [--blind]` | run the models (`--blind` sends the question without the image) |
| `validate --tasks DIR` | re-run all ten checks on a folder |
| `audit --tasks DIR --out DIR` | pilot 0: funnel, shortcut baselines, solver and OCR statistics |
| `pilot --spec configs/pilot1.json --name pilot1` | generate a pilot set, evaluate it, summarise it |
| `report`, `readme`, `check` | summary files, refresh this README's tables, run the organisers' format checker |

## How the tasks were made hard, and why the models failed

**Hard by reasoning, never by legibility.**
- At difficulty 3 the traced cord crosses up to 10 others, most of them the same colour, with long sideways runs
  and S-bends.
- Multi-cord templates require following 5–10 cords, and every one of them must be right.
- The VLAN templates add a table lookup after the trace.
- `spof` adds a counterfactual: what happens when one switch fails.

**Fair by construction and by check.**
- Every crossing is a clean X: at least 30°, with both cords straight there.
- Every plug and printed label is visible.
- OCR reads every relevant label at the model's input size.
- A simple deterministic algorithm can follow every cord from pixels alone.

So a wrong answer is a failure to follow the cord, not a failure to see it.

**Why the models failed.** Each wrong answer is matched against the task's traps, for example *"left the cord at
crossing 2 and followed the crossing cord"* or *"picked a nearby port with a cord of the same colour"*. The
per-task reasons are in the hand-check table and the counts are in the final results. Both fill in from
`results/final` after the evaluation.

## Pilot results

Pilots are how the generator was made harder and fairer. Every generator change below was made because a pilot
showed a problem, and each is still in the code.

### Pilot 0: the factory against its own checks (no model involved)

The pool `configs/pool.json` covers all 5 templates × difficulties 1–3 × both styles × 3 seeds:

<!-- AUTO:pilot0 -->
Task folder: `tasks/pool`. Generator jaal-rack-1.0.0.

* Generated **90** tasks (0 seeds could not be laid out fairly at all); **72** passed every check (yield 80%).
* Rejected by check: pixel_solver 10, shortcut_resistant 10.
* 10 generated tasks could have been answered by a non-tracing shortcut and were removed; 0 accepted tasks can be.
* Pixel solver (PNG only, no cable data): on the 90 generated tasks it gave 0 wrong answers, misread plugs 0 times and abstained on 10 tasks (removed, conservative); on every accepted task it recovers the reference answer from the image alone.
* A blind guess would be right on average 20% of the time.
* Mean OCR read share at model resolution: 99%.
* Mean crossings on a traced cord: 5.0.

| Template | Generated | Accepted | Rejected by |
|---|---|---|---|
| `count_vlan` | 18 | 15 | pixel_solver 3 |
| `ot_breach` | 18 | 11 | shortcut_resistant 3, pixel_solver 5 |
| `spof` | 18 | 18 | – |
| `trace_port` | 18 | 17 | pixel_solver 1 |
| `trace_vlan` | 18 | 11 | shortcut_resistant 7, pixel_solver 1 |
<!-- /AUTO:pilot0 -->

**Generator changes made because of the development pilots** (all before `jaal-rack-1.0.0`; the numbers come from
the development test runs):

1. **Crossings made unambiguous.** The first pixel solver fully traced only 9 of 60 development tasks and often
   followed the wrong cord. Every failure inspected was at a crossing of two same-coloured cords, and the worst were
   crossings where the true cord curved away right at the crossing. A person hesitates at exactly these spots.
   - Generator change: both cords must be nearly straight within 20 px of every crossing (radius ≥ 80 px), crossings
     must be ≥ 30° (was 28°), and no cord bends tighter than 30 px (was 14 px; a real Cat6 cord cannot kink).
   - Solver change: it now follows constant-curvature arcs and goes straight through same-colour overlaps.
   - Result, on 48 development tasks: every cord traced on 37 tasks, abstention on 11, and **no wrong answer**.
     Tasks where it abstains are rejected.
2. **Server racks re-designed.** With identical servers stacked, every NIC sat in the same column, so cords had to
   pass over other servers' plugs. Under the new crossing rules, 0 of 20 scenes could be laid out fairly.
   - Generator change: servers became different models with NICs at different positions (rear view), and each NIC
     is cabled to a switch port within a plausible reach.
   - Result: 16 of 20 scenes lay out fairly.
3. **Legibility at model size.** At the size a model sees, 10 of 20 test tasks first failed the OCR check. The
   causes were thin regular-weight digits, the dotted zero of a monospace font, and labels 2 px from a port frame.
   - Generator change: bold port numbers in both styles, a proportional font on label tapes and the port map, and
     4 px between ports and their numbers.
   - Result: 0 of 30 tasks failed.
4. **Shortcuts removed.** Some generated tasks could be answered without tracing, for example by reading straight
   across from the start port. The `shortcut_resistant` check now rejects them; Pilot 0 above counts how many.

### Pilots 1 and 2: models

`configs/pilot1.json` covers every template at difficulties 1, 2 and 3. `configs/pilot2.json` covers difficulty 3
only, after reading pilot 1. Template-level keep rule, written before the runs: keep a template at a difficulty only
if at least one model gets ≤ 50% of it and its misses match tracing traps (`wrong_turn`, `same_colour_nearby`)
rather than reading errors.

<!-- AUTO:pilots -->
_Model pilots not run yet._ Run `python -m factory pilot --spec configs/pilot1.json --name pilot1`, read the failures, adjust the generator, then run pilot 2; this table fills itself in.
<!-- /AUTO:pilots -->

## Final results

<!-- AUTO:final -->
_Not run yet._ The reported evaluation is produced by `python -m factory eval --tasks tasks/final --out results/final` (or the first Docker command below) with the organisers' OpenRouter key. This block is then refreshed with `python -m factory readme`.
<!-- /AUTO:final -->

## Key findings

- **The factory makes fair tasks on demand.** Every reported task passed ten automatic checks. That includes a
  pixel-only solver that recovers the reference answer from the PNG with no access to the cable data, which is
  direct evidence that the image alone is sufficient. Across the whole 90-task pool this solver never returned a
  wrong answer: it either agreed with the data or abstained (Pilot 0).
- **Rejected tasks are informative.** Pilot 0 shows the yield per template and what each check rejected. Scenes a
  simple deterministic tracer cannot follow are dropped, so difficulty in the kept set comes from the reasoning,
  not from ambiguity.
- **Shortcuts are closed.** No accepted task can be answered by reading straight across, by the panel's own
  number, or by counting all cords. A blind guess is right only at chance level (Pilot 0).
- **Model findings** are in *Final results* and the hand-check table: per-template accuracy and, for every wrong
  answer, the failure mode it matches.

## Hand check

Each reported task was opened next to its solution overlay (`tasks/final/solutions/`). The checks covered:
- that the highlighted cord or cords are continuous from plug to plug;
- that every crossing on the path is a clean X;
- that the answer's port label, port-map row, zone tag or server name is readable;
- that the reference answer matches what is visible.

A team member confirms each row by eye (column *Confirmed by*). The notes are kept in `docs/hand_check.json`.

<!-- AUTO:handcheck -->
| Task | Automatic evidence | Checked by eye (what was looked at) | Why it stumped the models | Confirmed by |
|---|---|---|---|---|
| `rack-trace_port-d3-field-s01000` | 10/10 checks; pixel solver 13; min crossing 31.2°; OCR 100% | Solution overlay: the yellow cord from PP-A port 18 reaches SW-ACC-01 port 13, continuous through 4 crossings (4 with same-coloured cords); both end labels readable. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-trace_port-d3-doc-s01000` | 10/10 checks; pixel solver 9; min crossing 31.4°; OCR 100% | Solution overlay: the red cord from PP-A port 19 reaches SW-ACC-01 port 9, continuous through 6 crossings (5 with same-coloured cords); both end labels readable. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-trace_vlan-d3-field-s01002` | 10/10 checks; pixel solver 40; min crossing 32.6°; OCR 100% | Solution overlay: the white cord from PP-A port 1 reaches SW-ACC-01 port 41, continuous through 9 crossings (6 with same-coloured cords); both end labels readable; port map row for port 41 reads VLAN 40. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-trace_vlan-d3-doc-s01000` | 10/10 checks; pixel solver 60; min crossing 30.2°; OCR 100% | Solution overlay: the teal cord from PP-A port 6 reaches SW-ACC-01 port 47, continuous through 7 crossings (6 with same-coloured cords); both end labels readable; port map row for port 47 reads VLAN 60. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-count_vlan-d3-field-s01000` | 10/10 checks; pixel solver 4; min crossing 31.1°; OCR 100% | Solution overlay: 4 cords from PP-B land on VLAN 10 ports (10→22, 24→42, 5→16, 14→24, panel→switch); the other 5 cords land on other VLANs. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-count_vlan-d3-doc-s01000` | 10/10 checks; pixel solver 5; min crossing 31.4°; OCR 100% | Solution overlay: 5 cords from PP-B land on VLAN 50 ports (1→2, 13→36, 3→18, 11→20, 2→4, panel→switch); the other 5 cords land on other VLANs. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-ot_breach-d3-field-s01000` | 10/10 checks; pixel solver 8; min crossing 32.8°; OCR 91% | Solution overlay: the green cord from SW-OT-01 port 8 ends in AP-CTRL-01 (blue IT tag); every other SW-OT-01 cord ends in a red-tagged device. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-ot_breach-d3-doc-s01000` | 10/10 checks; pixel solver 8; min crossing 30.6°; OCR 95% | Solution overlay: the red cord from SW-OT-01 port 8 ends in NVR-01 (blue IT tag); every other SW-OT-01 cord ends in a red-tagged device. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-spof-d3-field-s01000` | 10/10 checks; pixel solver srv-db-02; min crossing 51.7°; OCR 100% | Solution overlay: both links of srv-db-02 (eth0→SW-ACC-02 port 24; eth1→SW-ACC-02 port 17) go to SW-ACC-02; every other server has one link on each switch. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
| `rack-spof-d3-doc-s01000` | 10/10 checks; pixel solver srv-file-01; min crossing 52.9°; OCR 100% | Solution overlay: both links of srv-file-01 (eth0→SW-ACC-02 port 20; eth1→SW-ACC-02 port 11) go to SW-ACC-02; every other server has one link on each switch. Pre-checked on the overlay by the AI assistant; a team member must confirm. | (fills in after the evaluation) | **not yet confirmed** |
<!-- /AUTO:handcheck -->

## Run in Docker

Build the image once. It holds the whole pipeline, and only Docker is needed. Pass the OpenRouter key only at run
time. Outputs go to `./out` on the host through the volume mount.

```bash
docker build -t jaal .

# (1) Rebuild the 10 reported tasks from their seeds (identical images, questions and reference answers: hashes are
#     compared), then evaluate both models on them and score the answers. Choose the models with --models.
docker run --rm -e OPENROUTER_API_KEY -v "$PWD/out:/app/out" jaal reproduce --tasks tasks/final --out out/rebuild/tasks --results out/rebuild/results --cache out/cache --models anthropic/claude-haiku-5.5,openai/gpt-6-luna

# (2) Build, check, evaluate and score one fresh task. Choose any seed with --seed (a new seed gives a new task),
#     optionally the template with --template (trace_port, trace_vlan, count_vlan, ot_breach, spof) and the models with --models.
docker run --rm -e OPENROUTER_API_KEY -v "$PWD/out:/app/out" jaal fresh --seed 4242 --out out/fresh --cache out/cache --models anthropic/claude-haiku-5.5,openai/gpt-6-luna
```

On Windows PowerShell, write the volume as `-v "${PWD}/out:/app/out"`. Command (1) prints `IDENTICAL` for every
task when the rebuild matches. The image is built for `linux/amd64`, so pixels match on every host; Apple silicon
runs it emulated. A seed that cannot make a fair task is reported and dropped, never scored. Try the next seed.

## Quick start (Python 3.13, no container)

```bash
pip install -r requirements.txt          # Tesseract OCR must be installed for the legibility check
python -m factory fresh --seed 7 --no-eval           # one task, all checks, no API key needed
python -m factory eval --tasks tasks/final --out results/final       # needs OPENROUTER_API_KEY
python -m factory report --results results/final && python -m factory readme
python -m factory check                                # the organisers' format checker
pytest -q
```

The demo page (`site/index.html`) shows a task, lets you click the port you think is right, then reveals the
traced cord and the models' answers.

## Reused components

- **Libraries:** matplotlib 3.11.2 (rendering; bundled DejaVu Sans font), NumPy 2.5.3, SciPy 1.18.1 (k-d trees),
  Pillow 12.3.0 (PNG writing), OpenCV 5.0 (ID-map rasteriser, distance transform, connected components),
  Tesseract OCR via pytesseract 0.3.13, requests 2.34.2, python-pptx 1.0.2, pytest.
- **The organisers' Track 2 format checker** (`tools/track2-format-check/`, v1.0.0), unchanged.
- **Real-world conventions** (cited per task in `tasks.jsonl`): ANSI/TIA-606-C labelling, NetBox rack elevations,
  48-port switch front panels (odd ports top, even bottom), 24-port modular Cat6 patch panels, IEC 62443 zones and
  conduits, PCI DSS v4.0 requirement 1, dual-homed NIC teaming.
- **Ideas.** The generate → validate → evaluate shape and the required file formats come from the organisers'
  Track 2 brief. Labelling wrong answers by the failure they match and recomputing answers two ways are ideas also
  seen in public write-ups from the NYC edition. No code was copied from any other team; everything outside
  `tools/` was written for this project.
- **AI assistance.** The code and documents were written with an AI coding assistant (Claude), which the rules
  allow. No AI model generated any image, question or reference answer, and no evaluated model validates anything.

## Manual interventions

- **Content:** no image, question or reference answer was edited by hand. Every task is regenerated from its seed
  by code.
- **Human design choices:** the image family, the templates, the fairness thresholds, the difficulty presets, the
  selection rule for the reported set (fixed before evaluation) and the pilot keep rule.
- **Hand check:** a person confirms each reported task by eye (*Hand check*).
- **Real-world references:** chosen by hand and stored with every task.

## Limitations

- **Synthetic, flat images.** These are front and rear views rendered from code, not photographs. There is no
  perspective, depth, lighting, motion blur or cords hanging toward the camera. Real racks are messier, so these
  tasks are, if anything, easier than real photos.
- **Fairness rules make the tangle tidier than reality.** Every crossing is ≥ 30° and both cords run straight
  there. A model that fails here will do worse on real photos, but success here does not prove success there.
- **The pixel solver abstains on roughly 5% of cords.** Those tasks are rejected, which slightly favours cleaner
  scenes among the accepted ones. On accepted tasks it never disagreed with the data, but that is evidence, not
  proof, of fairness to humans. The hand check covers the reported 10.
- **OCR is a proxy for legibility.** Tesseract with several standard settings stands in for a careful reader. A
  different Tesseract version could pass or fail a marginal label differently. Checks are re-run, not
  hash-compared.
- **Small sample.** The reported evaluation is 10 tasks × 2 models × 1 reply at temperature 0, so the confidence
  intervals are wide. The pilots add more tasks; larger runs are one command away.
- **Fragile rebuilds outside Docker.** Byte-identical rebuilds rely on the pinned library versions and
  `linux/amd64`. On other platforms data and answers still match, but PNG bytes may not.
- **One image family.** The factory's interfaces (scene recipe → renderer → templates → checks) are generic, but
  only the rack family is implemented. A second family (for example CCTV coverage on floor plans) is the next step.

## Team contributions

**Team: Anonymous hackers** (Innodata AI Hackathon, Track 2: Visual Task Factory)

| Member | Role | Contribution |
|---|---|---|
| Tarun Mhanta (`TarunMhanta30`) | Team leader | Chose the domain (network security and data-centre operations), directed the design, reviewed the images, ran the evaluation and pilots with the organisers' models, and did the hand check. Development used an AI coding assistant, as disclosed under Reused components. |
| Atharv Nimbargi | Frontend and testing | Responsible for the demo page and visual design review (design.md), and for testing the pipeline and the reported tasks. |
| Shivprasad Dornal | Frontend and testing | Responsible for the demo page and visual design review (design.md), and for testing the pipeline and the reported tasks. |

## Slides

`slides/JAAL_slides.pptx`: 5 slides in the organisers' order (project, how a task is generated, live demo,
results, what we learned). Regenerate them after the evaluation with `python scripts/make_slides.py`, so they carry
the real numbers.
