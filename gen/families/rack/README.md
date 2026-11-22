# Image family: network rack cabling

| File | Role |
|---|---|
| `layout.py` | devices at 19-inch proportions: patch panels, 48-port switches, half-width switches, appliances, servers; ports, label boxes, cable exit directions |
| `router.py` | places one cord at a time as a cubic-Bézier path and accepts it only under the fairness rules |
| `scene.py` | recipes (`patch_field`, `ot_zone`, `dual_homed`) and the difficulty knobs (`Knobs`, `LEVELS`) |
| `templates.py` | the five question templates: reference answer, traps, statistics, references; `make_task_data()` |
| `render.py` | draws a scene from its data alone, in the `field` and `doc` styles; also the solution overlay |
| `vocab.py` | cord colours as sold, site names, VLANs, device names, the real-world references |

## Adding another family

The factory (`factory/`, `validate/checks.py`, `eval/`) depends on a family only through four things:
1. `make_task_data(template, seed, difficulty, style, knob_overrides)` returning a JSON-able dict with
   `scene`, `question` (`text`, `answer`, `answer_type`), `traps`, `stats` and `references`;
2. `render(scene, style)` returning PNG bytes;
3. an independent answer function in `validate/solvers.py`;
4. the family's own checks (here: the pixel tracer, the ID-map render check, geometry and OCR).

A new family (for example CCTV camera coverage on floor plans: occlusion by walls, field-of-view cones, blind spots)
adds a folder like this one plus its solver and checks. Building, hashing, the selection rules, evaluation, scoring
and reporting are reused unchanged.
