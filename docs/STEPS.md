# Build plan (each step checked before the next)

| Step | What | Check before moving on |
|---|---|---|
| 1 ✅ | Gauge factory: spec, render, camera effects, 5 question types, 9 checks, mutation testing | 20 sample gauges look right; `validate` 20/20; `mutate` catches every break; tests pass |
| 2 ✅ | MAAPAK reader: find dial, undo tilt, read the scale, measure the needle, safety answer | accuracy on generated gauges, held-out style reported separately; becomes the 10th check |
| 3 ✅ | Evaluation: pilot on free vision models, generator 1.1.0 from the pilot, the reported run | pilot and reported results in `results/` |
| 4 ✅ | Hand check in the app (click verdicts), findings in the README, the MAAPAK app and its static copy | format checker 0 FAIL; every tab of the app works |
| 5 ✅ | Mutation report, technical explanation, the app's motion and fixes, repository public as `maapak` | headless browser walkthrough without console errors |
| 6 ✅ | Deployment: GitHub Pages (static copy) and Render (public app, `render.yaml`); second model (Nemotron 3 Nano Omni, reasoning off); the app's factory online (tasks built ahead), full-width layout, the team on every page | both addresses open; README and site link them; format checker 0 FAIL |
| 7 | Submission: deck on the organisers' template (PDF under 5 MB), demo video, form texts, final ZIP checked | submitted well before 6 Dec, 11:55 PM IST |
