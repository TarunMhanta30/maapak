# Build plan (6 steps, each checked before the next)

| Step | What | Check before moving on |
|---|---|---|
| 1 ✅ | Gauge factory: spec, render, camera effects, 5 question types, 9 checks, mutation testing | 20 sample gauges look right; `validate` 20/20; `mutate` catches every break; tests pass |
| 2 ✅ | MAAPAK reader: find dial, undo tilt, read the scale, measure the needle, safety answer | accuracy on generated gauges, held-out style reported separately; becomes the 10th check |
| 3 ✅ | Evaluation: pilot on free vision models, generator 1.1.0 from the pilot, the reported run | pilot and reported results in `results/` |
| 4 | Reported run completed (every reply complete), hand check in the app, findings in the README, the MAAPAK app and its static copy | format checker 0 FAIL; every tab of the app works |
| 5 | Deck on the organisers' template (PDF under 5 MB) and the demo video | deck and video reviewed by the team |
| 6 | Repository public, GitHub Pages on, final ZIP checked, submission form | submitted well before 6 Dec, 11:55 PM IST |
