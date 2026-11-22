# What is done, what is left, and how to submit

**Deadline: submissions close on Hack2skill on 6 December 2026.** Finalists are announced between 7 and 14
December; the Grand Finale (Demo Day) is on 20 December in New Delhi. Confirm the times on the dashboard.

## Done (in this repository)

- The factory: generator, two visual styles, 5 reasoning templates, difficulty knobs.
- Ten automatic checks per task, including the pixel-only solver and OCR at model resolution.
- The 10 reported tasks in `tasks/final`, each with data JSON, image, solution overlay and check results. Every one
  rebuilds byte for byte from its seed.
- The Pilot 0 pool and audit: `tasks/pool`, `results/pilot0`.
- The evaluation harness (OpenRouter, retries, cache, failure-mode labels), tested against a fake server.
- Docker setup, 23 tests (`pytest`), the organisers' format checker, the README, 5 slides and the demo page.

## Left (needs you, in this order)

1. **Get the model key.** The evaluation must use the organisers' models through OpenRouter. Use the credits or key
   the hackathon provides (check the dashboard and the rules; the NYC edition did not allow personal paid accounts).
   Cost is small: one NYC team's final run of 20 replies cost about USD 0.05.
2. **Run everything** (Windows PowerShell, Docker Desktop running, in the repository folder):

   ```powershell
   $env:OPENROUTER_API_KEY = "<your key>"
   .\scripts\run_all.ps1
   ```

   This runs pilot 1, pilot 2, the reported evaluation, a blind baseline, then refreshes the README tables, the
   slides and the demo page, and runs the format checker. It ends with `0 FAIL` when everything is in place.
3. **Read the pilot results** (`results/pilots/pilot1/summary.md`). Use the keep rule written in the README: keep a
   template at a difficulty only if one model gets ≤ 50% and its misses are tracing errors.
   - If both models solve difficulty 3 easily, make it harder. Edit `LEVELS[3]` in
     `gen/families/rack/scene.py` (more cords, fewer colours, `same_color` near 1.0, more `via_prob`). Bump
     `GENERATOR_VERSION` in `templates.py`. Then rerun these, in order:

     ```powershell
     docker run --rm -v "${PWD}:/app" jaal generate --spec configs/final.json --out tasks/final
     docker run --rm -v "${PWD}:/app" jaal generate --spec configs/pool.json --out tasks/pool
     docker run --rm -v "${PWD}:/app" jaal audit --tasks tasks/pool --out results/pilot0
     .\scripts\run_all.ps1 -SkipPilots
     ```

     Delete `tasks/final` and `tasks/pool` first. Write what you changed and why under *Pilot results* in the README.
   - Report every result honestly. Never drop a task because a model got it right. Invalid tasks are dropped only by
     the checks.
4. **Hand check (required).** Open each `tasks/final/images/<id>.png` and its `tasks/final/solutions/<id>.png`.
   Follow the highlighted cord yourself, then confirm the answer is right and readable. In
   `docs/hand_check.json`, set `"confirmed_by": "Tarun"` and the date for each task, then run
   `docker run --rm -v "${PWD}:/app" jaal readme`.
5. **Demo video** (3–5 minutes, screen and voice only): follow `docs/DEMO_SCRIPT.md`.
6. **Slides.** `slides/JAAL_slides.pptx` has the 5 slides with the real numbers after step 2. If Hack2skill's
   Submission tab provides a mandatory template, paste the content into it and export it as `.pptx`.
7. **GitHub.** Keep the repository **private** until you submit, so other teams cannot copy it. On submission day,
   make it public. To create it (GitHub CLI):

   ```powershell
   gh repo create jaal --private --source . --remote origin --push
   ```

8. **Submit on Hack2skill:** track *Visual Task Factory*, the repository link, the video link (unlisted YouTube is
   fine), the slides, and any brief the form asks for. The event page asks for runnable source code with setup
   instructions, sample outputs judges can inspect, validation evidence (tests, benchmarks, metrics), and a technical
   explanation with a walkthrough demo. This repository covers each of those.
9. **If a ZIP is requested** (the NYC edition used `TeamName_Track2.zip`), run:

   ```powershell
   git archive -o Tarun_Track2.zip HEAD
   python tools/track2-format-check/check_submission.py Tarun_Track2.zip
   ```

   It must end with `0 FAIL`.

## Before you submit

- [ ] `results/final/responses.csv` has 20 rows. Every row is `status=ok`, `finish_reason=stop`, with an empty
      `error`.
- [ ] `python -m factory check` shows `0 FAIL`.
- [ ] Every row in the README's hand-check table says *Confirmed by Tarun*.
- [ ] The README's *Key findings* adds 2–3 sentences about what the models got wrong, taken from the results.
- [ ] No key anywhere: `git grep -n "sk-or-"` prints nothing.
- [ ] The video and the slides show the same numbers as `results/final/summary.md`.
