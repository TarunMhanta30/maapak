# Build plan (5 steps, each checked before the next)

| Step | What | Check before moving on |
|---|---|---|
| 1 ✅ | Gauge factory: spec, render, camera effects, 5 question types, 9 checks, mutation testing | 20 sample gauges look right; `validate` 20/20; `mutate` catches every break; tests pass |
| 2 ✅ | MAAPAK reader: find dial, undo tilt, mask glare, read the scale, measure the needle, safety answer | accuracy on generated gauges, held-out style reported separately; becomes the 10th check |
| 3 | Evaluation: models and the reader on the reported tasks; pilots; break-point curve; README results | format checker 0 FAIL |
| 4 | Demo UI (side by side: model vs reader), static results page, deck on the organisers' template | teammates' test checklist |
| 5 | Video, repository made public, submission form | submitted before the afternoon of 6 Dec |
